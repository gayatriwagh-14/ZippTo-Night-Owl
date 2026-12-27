"""Load, inspect, and clean the ZippTo challenge data."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def load_inputs(data_dir: Path) -> dict[str, pd.DataFrame | dict]:
    """Read the provided raw files without modifying them."""
    data = {
        name: pd.read_csv(data_dir / f"{name}.csv")
        for name in (
            "orders",
            "customers",
            "stores",
            "riders",
            "experiment_assignment",
            "cost_rider_by_hour",
        )
    }
    with (data_dir / "cost_sheet.json").open(encoding="utf-8") as file:
        data["cost_sheet"] = json.load(file)
    return data


def create_quality_report(data: dict) -> dict:
    """Summarize input schemas, missing values, and duplicate rows."""
    report = {}
    for name, frame in data.items():
        if not isinstance(frame, pd.DataFrame):
            continue
        report[name] = {
            "row_count": int(len(frame)),
            "columns": {column: str(dtype) for column, dtype in frame.dtypes.items()},
            "missing_values": {
                column: int(count)
                for column, count in frame.isna().sum().items()
            },
            "exact_duplicate_rows": int(frame.duplicated().sum()),
        }
    orders = data["orders"]
    report["orders"]["status_counts"] = {
        str(key): int(value) for key, value in orders["status"].value_counts().items()
    }
    report["orders"]["source_system_counts"] = {
        str(key): int(value)
        for key, value in orders["source_system"].value_counts().items()
    }
    report["orders"]["duplicate_order_rows_removed"] = int(
        orders["order_id"].duplicated().sum()
    )
    report["orders"]["utc_stamped_raw_rows"] = int(
        orders["created_at"].astype(str).str.endswith("Z").sum()
    )
    report["orders"]["city_spellings"] = {
        str(key): int(value) for key, value in orders["city"].value_counts().items()
    }
    report["orders"]["timestamp_suffix_counts"] = {
        str(key): int(value)
        for key, value in orders["created_at"]
        .astype(str)
        .str.endswith("Z")
        .value_counts()
        .items()
    }
    store_links = orders[["store_id", "city"]].merge(
        data["stores"][["store_id", "city"]].rename(columns={"city": "store_city"}),
        on="store_id",
        how="left",
    )
    store_city_mismatch = standardize_city(store_links["city"]).ne(
        store_links["store_city"]
    )
    relationships = {
        "orders_without_customer": int(
            (~orders["customer_id"].isin(data["customers"]["customer_id"])).sum()
        ),
        "orders_without_store": int(
            (~orders["store_id"].isin(data["stores"]["store_id"])).sum()
        ),
        "orders_without_rider": int(
            (~orders["rider_id"].isin(data["riders"]["rider_id"])).sum()
        ),
        "assignments_without_customer": int(
            (
                ~data["experiment_assignment"]["customer_id"].isin(
                    data["customers"]["customer_id"]
                )
            ).sum()
        ),
        "customers_without_assignment": int(
            (
                ~data["customers"]["customer_id"].isin(
                    data["experiment_assignment"]["customer_id"]
                )
            ).sum()
        ),
        "orders_city_differs_from_store_city": int(store_city_mismatch.sum()),
    }
    report["relationships"] = relationships
    return report


def standardize_city(values: pd.Series) -> pd.Series:
    """Map known city spellings and casing variants to the official names."""
    normalized = values.astype(str).str.strip().str.casefold()
    standardized = normalized.map(CITY_ALIASES)
    if standardized.isna().any():
        unknown = sorted(normalized[standardized.isna()].unique().tolist())
        raise ValueError(f"Unrecognized city names in source data: {unknown}")
    return standardized


def normalize_timestamps(orders: pd.DataFrame) -> pd.Series:
    """Convert UTC legacy rows and local-naive app rows to IST exactly once."""
    timestamps = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, Asia/Kolkata]")

    utc_rows = orders["source_system"].eq("legacy_pos")
    ist_rows = orders["source_system"].eq("app")
    unknown_sources = sorted(
        orders.loc[~(utc_rows | ist_rows), "source_system"].astype(str).unique()
    )
    if unknown_sources:
        raise ValueError(f"Unknown source_system values: {unknown_sources}")

    # Legacy timestamps carry a Z marker and represent UTC.
    legacy = pd.to_datetime(orders.loc[utc_rows, "created_at"], utc=True, errors="coerce")
    timestamps.loc[utc_rows] = legacy.dt.tz_convert("Asia/Kolkata")

    # App timestamps have no offset and are already wall-clock IST.
    app = pd.to_datetime(orders.loc[ist_rows, "created_at"], errors="coerce")
    if app.dt.tz is not None:
        timestamps.loc[ist_rows] = app.dt.tz_convert("Asia/Kolkata")
    else:
        timestamps.loc[ist_rows] = app.dt.tz_localize(
            "Asia/Kolkata", ambiguous="raise", nonexistent="raise"
        )

    if timestamps.isna().any():
        bad_rows = orders.loc[timestamps.isna(), ["order_id", "created_at", "source_system"]]
        raise ValueError(f"Unparseable created_at values:\n{bad_rows.head(10)}")
    return timestamps


def clean_data(data: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return unique delivered orders, unique refunds, and quality counters."""
    raw_orders = data["orders"].copy()
    duplicate_order_rows_removed = int(raw_orders["order_id"].duplicated().sum())
    unique_rows = raw_orders.drop_duplicates(subset="order_id", keep="first").copy()
    unique_rows["city"] = standardize_city(unique_rows["city"])
    unique_rows["created_at_ist"] = normalize_timestamps(unique_rows)

    numeric_columns = (
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "delivered_minutes",
    )
    for column in numeric_columns:
        unique_rows[column] = pd.to_numeric(unique_rows[column], errors="coerce")
    unique_rows["is_test"] = (
        unique_rows["is_test"].astype(str).str.strip().str.casefold().map(
            {"true": True, "false": False}
        )
    )
    if unique_rows["is_test"].isna().any():
        raise ValueError("is_test contains values other than true or false.")

    test_rows_removed = int(unique_rows["is_test"].sum())
    eligible = unique_rows.loc[~unique_rows["is_test"]].copy()
    delivered = eligible.loc[eligible["status"].eq("DELIVERED")].copy()
    delivered["order_date"] = delivered["created_at_ist"].dt.date.astype(str)
    delivered["hour_ist"] = delivered["created_at_ist"].dt.hour
    delivered["is_night"] = delivered["hour_ist"].between(0, 3)
    delivered["period"] = delivered["is_night"].map({True: "Night", False: "Day"})
    delivered["on_time"] = (
        delivered["delivered_minutes"].notna()
        & delivered["promised_minutes"].notna()
        & delivered["delivered_minutes"].le(delivered["promised_minutes"])
    )
    delivered["on_time_observed"] = (
        delivered["delivered_minutes"].notna()
        & delivered["promised_minutes"].notna()
    )

    # Refund rows have distinct IDs ending in -R; their base ID identifies the order.
    refunds = eligible.loc[eligible["status"].eq("REFUNDED")].copy()
    refunds["parent_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    matched_ids = set(delivered["order_id"])
    unmatched_refunds = refunds.loc[~refunds["parent_order_id"].isin(matched_ids)]
    if not unmatched_refunds.empty:
        raise ValueError(
            f"{len(unmatched_refunds)} refund rows do not link to a cleaned delivered order."
        )
    refund_amounts = refunds.groupby("parent_order_id", as_index=False)["gmv"].sum()
    refund_amounts = refund_amounts.rename(columns={"gmv": "refund_gmv"})
    delivered = delivered.merge(
        refund_amounts, how="left", left_on="order_id", right_on="parent_order_id"
    )
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered = delivered.drop(columns=["parent_order_id"])
    quality = {
        "raw_order_rows": int(len(raw_orders)),
        "unique_order_ids": int(len(unique_rows)),
        "duplicate_order_rows_removed": duplicate_order_rows_removed,
        "test_rows_removed": test_rows_removed,
        "delivered_orders_after_cleaning": int(len(delivered)),
        "refund_rows_after_deduplication": int(len(refunds)),
        "raw_utc_stamped_rows": int(
            raw_orders["created_at"].astype(str).str.endswith("Z").sum()
        ),
        "delivered_missing_delivery_minutes": int(
            delivered["delivered_minutes"].isna().sum()
        ),
        "delivered_without_observed_ontime_measure": int(
            (~delivered["on_time_observed"]).sum()
        ),
        "unmatched_refund_rows": int(len(unmatched_refunds)),
    }
    return delivered, refunds, quality
