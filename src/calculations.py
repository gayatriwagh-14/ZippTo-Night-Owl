"""Business KPI calculations shared by the report and dashboard."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd


LAUNCH_DATE = pd.Timestamp("2026-09-28")


def add_order_costs(
    orders: pd.DataFrame,
    stores: pd.DataFrame,
    rider_rates: pd.DataFrame,
    cost_sheet: dict,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Add order-level revenue and variable costs plus store-night cost totals."""
    result = orders.copy()
    night_orders = result.loc[result["is_night"]]
    enabled_stores = stores.loc[
        stores["night_enabled"].astype(str).str.casefold().eq("true"),
        ["store_id", "city"],
    ].rename(columns={"city": "store_city"})

    store_night_counts = (
        night_orders.groupby(["store_id", "order_date"], as_index=False)
        .size()
        .rename(columns={"size": "orders_in_store_night"})
    )
    store_night_counts = store_night_counts.merge(enabled_stores, on="store_id", how="inner")
    store_night_counts["allocated_cost"] = (
        float(cost_sheet["night_store_cost_per_store_per_night_inr"])
        / store_night_counts["orders_in_store_night"]
    )
    result = result.merge(
        store_night_counts[["store_id", "order_date", "allocated_cost"]],
        on=["store_id", "order_date"],
        how="left",
    )
    result["allocated_cost"] = result["allocated_cost"].fillna(0.0)
    result["allocated_cost"] = result["allocated_cost"].where(result["is_night"], 0.0)

    hourly_rates = rider_rates.set_index("hour")["rider_cost_per_order"].astype(float)
    missing_hours = sorted(set(result["hour_ist"]) - set(hourly_rates.index))
    if missing_hours:
        raise ValueError(f"No rider cost rate provided for hours: {missing_hours}")
    result["rider_cost"] = result["hour_ist"].map(hourly_rates)
    result["packaging_cost"] = float(cost_sheet["packaging_cost_per_order"])
    result["net_gmv"] = result["gmv"] + result["refund_gmv"]
    result["net_revenue"] = (
        float(cost_sheet["gross_margin_on_goods"])
        * (result["gmv"] - result["discount"] + result["refund_gmv"])
        + result["delivery_fee"]
    )
    result["order_contribution_margin"] = (
        result["net_revenue"]
        - result["rider_cost"]
        - result["packaging_cost"]
        - result["allocated_cost"]
    )

    first_date = LAUNCH_DATE.date()
    last_date = pd.to_datetime(result["order_date"]).max().date()
    calendar_dates = pd.date_range(first_date, last_date, freq="D").date
    store_calendar = enabled_stores.copy()
    store_calendar["_join"] = 1
    dates = pd.DataFrame(
        {"night_date": [night_date.isoformat() for night_date in calendar_dates], "_join": 1}
    )
    store_calendar = store_calendar.merge(dates, on="_join").drop(columns="_join")
    store_calendar["fixed_night_cost"] = float(
        cost_sheet["night_store_cost_per_store_per_night_inr"]
    )
    occupied = store_night_counts[["store_id", "order_date"]].copy()
    occupied["occupied"] = True
    store_calendar = store_calendar.merge(
        occupied,
        left_on=["store_id", "night_date"],
        right_on=["store_id", "order_date"],
        how="left",
    )
    store_calendar["occupied"] = store_calendar["occupied"].fillna(False)
    store_calendar["zero_order_cost"] = np.where(
        store_calendar["occupied"], 0.0, store_calendar["fixed_night_cost"]
    )
    store_nights = (
        store_calendar.groupby("store_city", as_index=False)
        .agg(
            fixed_cost=("fixed_night_cost", "sum"),
            zero_order_cost=("zero_order_cost", "sum"),
            store_nights=("fixed_night_cost", "size"),
            zero_order_store_nights=("occupied", lambda values: int((~values).sum())),
        )
        .rename(columns={"store_city": "city"})
    )
    return result, store_nights


def calculate_dashboard_metrics(
    orders: pd.DataFrame,
    stores: pd.DataFrame,
    rider_rates: pd.DataFrame,
    cost_sheet: dict,
    start_date: date | pd.Timestamp,
    end_date: date | pd.Timestamp,
) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Calculate KPIs for a filtered date range from cleaned delivered orders."""
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    selected = orders.loc[
        orders["created_at_ist"].dt.normalize().between(start, end)
    ].copy()
    if selected.empty:
        return {}, selected, pd.DataFrame()
    selected, _ = add_order_costs(selected, stores, rider_rates, cost_sheet)
    night_store_dates = pd.date_range(
        max(start, LAUNCH_DATE), end, freq="D"
    )
    enabled_store_counts = int(
        stores["night_enabled"].astype(str).str.casefold().eq("true").sum()
    )
    store_night_total = (
        enabled_store_counts
        * len(night_store_dates)
        * float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    )
    night = selected.loc[selected["is_night"]]
    day = selected.loc[~selected["is_night"]]
    metrics = {
        "delivered_orders": int(len(selected)),
        "gmv": float(selected["gmv"].sum()),
        "net_gmv": float(selected["net_gmv"].sum()),
        "net_revenue": float(selected["net_revenue"].sum()),
        "contribution_margin": float(
            selected["order_contribution_margin"].sum()
            - max(0, store_night_total - selected["allocated_cost"].sum())
        ),
        "night_order_percentage": float(selected["is_night"].mean() * 100),
        "on_time_percentage": float(
            selected.loc[selected["on_time_observed"], "on_time"].mean() * 100
        )
        if selected["on_time_observed"].any()
        else None,
        "night_orders": int(len(night)),
        "day_orders": int(len(day)),
        "night_store_cost": float(store_night_total),
        "night_aov": float(night["gmv"].mean()) if not night.empty else None,
        "day_aov": float(day["gmv"].mean()) if not day.empty else None,
        "night_on_time_percentage": float(
            night.loc[night["on_time_observed"], "on_time"].mean() * 100
        )
        if night["on_time_observed"].any()
        else None,
        "day_on_time_percentage": float(
            day.loc[day["on_time_observed"], "on_time"].mean() * 100
        )
        if day["on_time_observed"].any()
        else None,
        "night_refund_rate": float(-night["refund_gmv"].sum() / night["gmv"].sum() * 100)
        if night["gmv"].sum()
        else 0.0,
        "day_refund_rate": float(-day["refund_gmv"].sum() / day["gmv"].sum() * 100)
        if day["gmv"].sum()
        else 0.0,
    }
    return metrics, selected, pd.DataFrame()


def calculate_answers(
    orders: pd.DataFrame,
    refunds: pd.DataFrame,
    stores: pd.DataFrame,
    assignments: pd.DataFrame,
    rider_rates: pd.DataFrame,
    cost_sheet: dict,
    quality: dict,
) -> tuple[pd.DataFrame, dict]:
    """Calculate the challenge's 12 answers and supporting chart/table data."""
    all_orders = orders.copy()
    since_launch = all_orders.loc[
        all_orders["created_at_ist"].ge(LAUNCH_DATE.tz_localize("Asia/Kolkata"))
    ].copy()
    if since_launch.empty:
        raise ValueError("No delivered orders exist since the official launch date.")
    since_launch, store_nights = add_order_costs(
        since_launch, stores, rider_rates, cost_sheet
    )
    night = since_launch.loc[since_launch["is_night"]].copy()
    day = since_launch.loc[~since_launch["is_night"]].copy()

    net_gmv_city = (
        since_launch.groupby("city", as_index=False)["net_gmv"]
        .sum()
        .sort_values("net_gmv", ascending=False)
        .reset_index(drop=True)
    )
    net_gmv_city["rank"] = range(1, len(net_gmv_city) + 1)

    on_time_rows = since_launch.loc[since_launch["on_time_observed"]]
    on_time = (
        on_time_rows.groupby("period")
        .agg(on_time_orders=("on_time", "sum"), observed=("on_time", "size"))
    )
    on_time["percentage"] = on_time["on_time_orders"] / on_time["observed"] * 100

    group_costs = (
        store_nights.set_index("city")
        .reindex(sorted(since_launch["city"].unique()))
        .fillna(0)
    )
    city_margin_rows = []
    for city, city_orders in night.groupby("city"):
        fixed_night_cost = float(group_costs.loc[city, "fixed_cost"])
        variable_contribution = float(city_orders["order_contribution_margin"].sum())
        city_margin_rows.append(
            {
                "city": city,
                "night_orders": int(len(city_orders)),
                "night_store_cost": fixed_night_cost,
                "zero_order_store_nights": int(
                    group_costs.loc[city, "zero_order_store_nights"]
                ),
                "contribution_margin": variable_contribution
                - float(group_costs.loc[city, "zero_order_cost"]),
                "contribution_margin_per_order": (
                    variable_contribution - float(group_costs.loc[city, "zero_order_cost"])
                )
                / len(city_orders),
            }
        )
    city_night_margin = pd.DataFrame(city_margin_rows).sort_values(
        "contribution_margin_per_order"
    )

    night_customers = night.groupby("customer_id").size()
    repeat_customers = int((night_customers >= 2).sum())
    refund_amount_night = -float(night["refund_gmv"].sum())
    refund_amount_day = -float(day["refund_gmv"].sum())
    refund_rate_night = (
        refund_amount_night / float(night["gmv"].sum()) * 100
        if night["gmv"].sum()
        else 0.0
    )
    refund_rate_day = (
        refund_amount_day / float(day["gmv"].sum()) * 100
        if day["gmv"].sum()
        else 0.0
    )

    assignment = assignments[["customer_id", "experiment_group"]].drop_duplicates(
        "customer_id"
    )
    experiment_orders = night.merge(
        assignment, on="customer_id", how="left", validate="many_to_one"
    )
    if experiment_orders["experiment_group"].isna().any():
        raise ValueError("Some night orders have no experiment assignment.")
    assigned_users = assignment.groupby("experiment_group")["customer_id"].nunique()
    group_night_orders = experiment_orders.groupby("experiment_group").size()
    free_users = int(assigned_users.get("free_delivery", 0))
    control_users = int(assigned_users.get("control", 0))
    free_per_user = float(group_night_orders.get("free_delivery", 0) / free_users)
    control_per_user = float(group_night_orders.get("control", 0) / control_users)
    experiment_lift = (
        (free_per_user / control_per_user - 1) * 100 if control_per_user else None
    )

    contribution_components = {}
    for label, frame in (("Night", night), ("Day", day)):
        fixed_cost = float(group_costs["fixed_cost"].sum()) if label == "Night" else 0.0
        zero_cost = float(group_costs["zero_order_cost"].sum()) if label == "Night" else 0.0
        contribution_components[label] = {
            "orders": int(len(frame)),
            "net_revenue": float(frame["net_revenue"].sum()),
            "rider_cost": float(frame["rider_cost"].sum()),
            "packaging_cost": float(frame["packaging_cost"].sum()),
            "night_store_cost": fixed_cost,
            "zero_order_store_night_cost": zero_cost,
            "contribution_margin": float(
                frame["order_contribution_margin"].sum() - zero_cost
            ),
            "contribution_margin_per_order": float(
                (frame["order_contribution_margin"].sum() - zero_cost) / len(frame)
            )
            if len(frame)
            else None,
        }

    q_answers = [
        {
            "question_number": 1,
            "business_question": "How many delivered orders remain after cleaning across all 16 weeks?",
            "calculation_or_sql": "COUNT(*) from deduplicated, non-test rows where status = 'DELIVERED'.",
            "actual_answer": f"{len(all_orders):,} delivered orders.",
            "interpretation": "This is the cleaned delivered-order population used for the operating analysis.",
        },
        {
            "question_number": 2,
            "business_question": "What is net GMV by city since launch? Rank the cities.",
            "calculation_or_sql": "For each city since 2026-09-28 IST: SUM(delivered GMV + linked negative refund GMV), descending.",
            "actual_answer": "; ".join(
                f"{int(row.rank)}. {row.city}: INR {row.net_gmv:,.2f}"
                for row in net_gmv_city.itertuples()
            ),
            "interpretation": f"{net_gmv_city.iloc[0]['city']} leads net GMV; the ranking includes refund rows linked to original delivered orders.",
        },
        {
            "question_number": 3,
            "business_question": "What percentage of orders since launch are night orders?",
            "calculation_or_sql": "Night delivered orders (IST hour 00-03) / all delivered orders since launch * 100.",
            "actual_answer": f"{len(night) / len(since_launch) * 100:.2f}% ({len(night):,} of {len(since_launch):,}).",
            "interpretation": "Night is strictly 00:00-03:59 IST; 04:00 and later count as day.",
        },
        {
            "question_number": 4,
            "business_question": "What is average order value (GMV) for night and day orders since launch?",
            "calculation_or_sql": "AVG(GMV) across delivered orders in each IST period; refunds are reported separately and do not rewrite order GMV.",
            "actual_answer": f"Night INR {night['gmv'].mean():,.2f}; day INR {day['gmv'].mean():,.2f}.",
            "interpretation": "AOV uses the delivered order's original GMV, before refunds and discounts.",
        },
        {
            "question_number": 5,
            "business_question": "What is on-time delivery percentage for night and day orders since launch?",
            "calculation_or_sql": "COUNT(delivered_minutes <= promised_minutes) / orders with both times present * 100.",
            "actual_answer": f"Night {on_time.loc['Night', 'percentage']:.2f}% ({int(on_time.loc['Night', 'observed']):,} observed); day {on_time.loc['Day', 'percentage']:.2f}% ({int(on_time.loc['Day', 'observed']):,} observed).",
            "interpretation": f"Orders missing delivery duration are excluded from this KPI, not assumed late or on time ({int((~since_launch['on_time_observed']).sum()):,} missing since launch).",
        },
        {
            "question_number": 6,
            "business_question": "What is contribution margin per night and day order since launch?",
            "calculation_or_sql": "Net revenue = 22% * (GMV - discount + linked negative refund GMV) + delivery fee; subtract hourly rider cost and INR 7 packaging. For night, subtract INR 2,300 for every night-enabled store-night since launch, including zero-order store-nights. Divide total contribution by delivered orders in that period.",
            "actual_answer": (
                f"Night: net revenue INR {contribution_components['Night']['net_revenue']:,.2f}; "
                f"rider cost INR {contribution_components['Night']['rider_cost']:,.2f}; "
                f"packaging INR {contribution_components['Night']['packaging_cost']:,.2f}; "
                f"store-night cost INR {contribution_components['Night']['night_store_cost']:,.2f} "
                f"(zero-order portion INR {contribution_components['Night']['zero_order_store_night_cost']:,.2f} "
                f"across {int(group_costs['zero_order_store_nights'].sum()):,} zero-order store-nights); "
                f"contribution INR {contribution_components['Night']['contribution_margin']:,.2f}, "
                f"or INR {contribution_components['Night']['contribution_margin_per_order']:,.2f}/order. "
                f"Day: net revenue INR {contribution_components['Day']['net_revenue']:,.2f}; "
                f"rider cost INR {contribution_components['Day']['rider_cost']:,.2f}; "
                f"packaging INR {contribution_components['Day']['packaging_cost']:,.2f}; "
                f"contribution INR {contribution_components['Day']['contribution_margin']:,.2f}, "
                f"or INR {contribution_components['Day']['contribution_margin_per_order']:,.2f}/order."
            ),
            "interpretation": "Night store costs are fixed costs for all enabled stores in the calendar window, not only stores that received an order.",
        },
        {
            "question_number": 7,
            "business_question": "Which city has the most negative contribution margin per night order?",
            "calculation_or_sql": "For each city: (night net revenue - rider - packaging - all city night store costs) / city night delivered orders; sort ascending.",
            "actual_answer": f"{city_night_margin.iloc[0]['city']}: INR {city_night_margin.iloc[0]['contribution_margin_per_order']:,.2f} per night order.",
            "interpretation": "This city ranks worst after allocating costs for all enabled-store nights, including nights with no orders.",
        },
        {
            "question_number": 8,
            "business_question": "What is the night repeat rate?",
            "calculation_or_sql": "Customers with 2+ night delivered orders since launch / customers with 1+ night delivered order * 100.",
            "actual_answer": f"{repeat_customers / len(night_customers) * 100:.2f}% ({repeat_customers:,} repeat customers of {len(night_customers):,} night customers).",
            "interpretation": "Repeat means at least two night orders during the since-launch window.",
        },
        {
            "question_number": 9,
            "business_question": "What is refund rate for night and day orders?",
            "calculation_or_sql": "Absolute linked refund GMV / original delivered GMV * 100, grouped by the original order's IST night/day period.",
            "actual_answer": f"Night {refund_rate_night:.2f}% (INR {refund_amount_night:,.2f}); day {refund_rate_day:.2f}% (INR {refund_amount_day:,.2f}).",
            "interpretation": "Refund timing is not used to classify the refund; it inherits the linked order's date, city, and period.",
        },
        {
            "question_number": 10,
            "business_question": "How many duplicate order rows were removed?",
            "calculation_or_sql": "Raw rows minus distinct order_id count, before status and test filters.",
            "actual_answer": f"{quality['duplicate_order_rows_removed']:,} duplicate rows removed.",
            "interpretation": "Repeated rows were deduplicated by order_id before delivered/test filtering.",
        },
        {
            "question_number": 11,
            "business_question": "How many raw rows have timestamps stamped in UTC?",
            "calculation_or_sql": "COUNT raw created_at values ending in 'Z' (UTC marker), checked against source_system.",
            "actual_answer": f"{quality['raw_utc_stamped_rows']:,} raw rows.",
            "interpretation": "UTC-stamped rows come from legacy_pos and are converted to IST once; app timestamps are treated as already-IST.",
        },
        {
            "question_number": 12,
            "business_question": "How many night orders per assigned user were placed in free_delivery and control, and what was the lift?",
            "calculation_or_sql": "Night delivered orders since launch in each group / all users assigned to that group; lift = (free_delivery rate / control rate - 1) * 100.",
            "actual_answer": f"free_delivery {free_per_user:.4f} orders/assigned user ({int(group_night_orders.get('free_delivery', 0)):,} orders / {free_users:,} users); control {control_per_user:.4f} ({int(group_night_orders.get('control', 0)):,} / {control_users:,}); lift {experiment_lift:+.2f}%.",
            "interpretation": "The denominator includes every assigned user, including users who placed no night orders.",
        },
    ]
    answers = pd.DataFrame(q_answers)
    supporting = {
        "launch_date_ist": "2026-09-28 00:00:00+05:30",
        "analysis_end_date": str(since_launch["order_date"].max()),
        "all_clean_delivered_orders": int(len(all_orders)),
        "since_launch_delivered_orders": int(len(since_launch)),
        "night_orders": int(len(night)),
        "day_orders": int(len(day)),
        "night_order_percentage": float(len(night) / len(since_launch) * 100),
        "city_net_gmv": net_gmv_city.to_dict(orient="records"),
        "city_night_margin": city_night_margin.to_dict(orient="records"),
        "contribution_components": contribution_components,
        "repeat_customers": repeat_customers,
        "night_customers": int(len(night_customers)),
        "night_repeat_rate": float(repeat_customers / len(night_customers) * 100),
        "refund_rates": {
            "Night": float(refund_rate_night),
            "Day": float(refund_rate_day),
        },
        "experiment": {
            "free_delivery_orders": int(group_night_orders.get("free_delivery", 0)),
            "free_delivery_assigned_users": free_users,
            "free_delivery_orders_per_user": free_per_user,
            "control_orders": int(group_night_orders.get("control", 0)),
            "control_assigned_users": control_users,
            "control_orders_per_user": control_per_user,
            "lift_percentage": experiment_lift,
        },
        "on_time": {
            "Night": {
                "percentage": float(on_time.loc["Night", "percentage"]),
                "observed": int(on_time.loc["Night", "observed"]),
            },
            "Day": {
                "percentage": float(on_time.loc["Day", "percentage"]),
                "observed": int(on_time.loc["Day", "observed"]),
            },
            "missing_observations": int((~since_launch["on_time_observed"]).sum()),
        },
        "night_store_costs_by_city": store_nights.to_dict(orient="records"),
        "order_gmv_aov": {
            "Night": float(night["gmv"].mean()),
            "Day": float(day["gmv"].mean()),
        },
        "quality": quality,
    }
    return answers, supporting
