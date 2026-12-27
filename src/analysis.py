"""Run the full cleaning, analysis, SQL database, and chart pipeline."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from src.calculations import calculate_answers
from src.data_cleaning import clean_data, create_quality_report, load_inputs


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUTPUT_DIR = ROOT / "outputs"
CLEAN_DIR = OUTPUT_DIR / "cleaned_data"
CHART_DIR = OUTPUT_DIR / "charts"
REPORT_DIR = ROOT / "reports"


def _json_safe(value):
    """Convert NumPy/pandas scalar values into JSON-compatible values."""
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    raise TypeError(f"Value {value!r} cannot be serialized as JSON.")


def _make_charts(orders: pd.DataFrame, answers: pd.DataFrame, metrics: dict) -> None:
    """Create static charts used in the PDF report."""
    sns.set_theme(style="whitegrid", palette="deep")
    since_launch = orders.loc[
        orders["created_at_ist"].ge(pd.Timestamp("2026-09-28", tz="Asia/Kolkata"))
    ].copy()

    period_counts = since_launch["period"].value_counts().reindex(["Night", "Day"])
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.barplot(x=period_counts.index, y=period_counts.values, ax=ax)
    ax.set(title="Delivered Orders: Night vs Day", xlabel="", ylabel="Orders")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "night_day_orders.png", dpi=160)
    plt.close(fig)

    city_data = pd.DataFrame(metrics["city_net_gmv"])
    fig, ax = plt.subplots(figsize=(8, 4.5))
    sns.barplot(data=city_data, x="city", y="net_gmv", order=city_data["city"], ax=ax)
    ax.set(title="Net GMV by City Since Launch", xlabel="", ylabel="Net GMV (INR)")
    ax.tick_params(axis="x", rotation=18)
    fig.tight_layout()
    fig.savefig(CHART_DIR / "city_net_gmv.png", dpi=160)
    plt.close(fig)

    periods = metrics["contribution_components"]
    contribution_data = pd.DataFrame(
        [
            {"Period": name, "Margin per order (INR)": values["contribution_margin_per_order"]}
            for name, values in periods.items()
        ]
    )
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.barplot(
        data=contribution_data,
        x="Period",
        y="Margin per order (INR)",
        hue="Period",
        legend=False,
        ax=ax,
    )
    ax.axhline(0, color="black", linewidth=1)
    ax.set(title="Contribution Margin per Delivered Order", xlabel="", ylabel="INR / order")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "contribution_margin.png", dpi=160)
    plt.close(fig)

    on_time = metrics["on_time"]
    on_time_data = pd.DataFrame(
        [
            {"Period": name, "On-time delivery (%)": value["percentage"]}
            for name, value in on_time.items()
            if name in ("Night", "Day")
        ]
    )
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.barplot(
        data=on_time_data,
        x="Period",
        y="On-time delivery (%)",
        hue="Period",
        legend=False,
        ax=ax,
    )
    ax.set_ylim(0, 100)
    ax.set(title="On-time Delivery Rate", xlabel="", ylabel="On-time (%)")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "on_time_delivery.png", dpi=160)
    plt.close(fig)

    experiment = metrics["experiment"]
    experiment_data = pd.DataFrame(
        [
            {
                "Group": "free_delivery",
                "Night orders / assigned user": experiment["free_delivery_orders_per_user"],
            },
            {
                "Group": "control",
                "Night orders / assigned user": experiment["control_orders_per_user"],
            },
        ]
    )
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.barplot(
        data=experiment_data,
        x="Group",
        y="Night orders / assigned user",
        hue="Group",
        legend=False,
        ax=ax,
    )
    ax.set(title="Night Order Frequency by Experiment Group", xlabel="", ylabel="Orders / user")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "experiment_orders_per_user.png", dpi=160)
    plt.close(fig)


def _create_database(data: dict, delivered: pd.DataFrame, refunds: pd.DataFrame) -> Path:
    """Save cleaned analysis tables in a portable SQLite database."""
    db_path = CLEAN_DIR / "zippto_analysis.sqlite"
    if db_path.exists():
        db_path.unlink()
    with sqlite3.connect(db_path) as connection:
        orders_table = delivered.copy()
        orders_table["created_at_ist"] = orders_table["created_at_ist"].astype(str)
        orders_table.to_sql("delivered_orders", connection, index=False)
        refund_table = refunds.copy()
        refund_table.to_sql("refund_rows", connection, index=False)
        for name in ("customers", "stores", "riders", "experiment_assignment", "cost_rider_by_hour"):
            table = data[name].copy()
            if "night_enabled" in table:
                table["night_enabled"] = (
                    table["night_enabled"].astype(str).str.casefold().eq("true").astype(int)
                )
            table.to_sql(name, connection, index=False)
        with connection:
            data["orders"].to_sql("raw_orders", connection, index=False)
            connection.execute(
                "CREATE INDEX idx_orders_order_id ON delivered_orders(order_id)"
            )
            connection.execute(
                "CREATE INDEX idx_orders_created_at ON delivered_orders(created_at_ist)"
            )
            connection.execute(
                "CREATE INDEX idx_orders_customer ON delivered_orders(customer_id)"
            )
    return db_path


def run_analysis() -> dict:
    """Run the reproducible analysis pipeline and return its computed results."""
    for folder in (CLEAN_DIR, CHART_DIR, REPORT_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    data = load_inputs(RAW_DIR)
    input_quality = create_quality_report(data)
    delivered, refunds, quality = clean_data(data)

    delivered.to_csv(CLEAN_DIR / "cleaned_delivered_orders.csv", index=False)
    refunds.to_csv(CLEAN_DIR / "cleaned_refund_rows.csv", index=False)
    quality_report = {"input_profile": input_quality, "cleaning_results": quality}
    (CLEAN_DIR / "data_quality_report.json").write_text(
        json.dumps(quality_report, indent=2, default=_json_safe), encoding="utf-8"
    )

    answers, metrics = calculate_answers(
        delivered,
        refunds,
        data["stores"],
        data["experiment_assignment"],
        data["cost_rider_by_hour"],
        data["cost_sheet"],
        quality,
    )
    answers.to_csv(REPORT_DIR / "answers.csv", index=False)
    (CLEAN_DIR / "analysis_metrics.json").write_text(
        json.dumps(metrics, indent=2, default=_json_safe), encoding="utf-8"
    )
    _create_database(data, delivered, refunds)
    _make_charts(delivered, answers, metrics)
    return {"answers": answers, "metrics": metrics, "quality": quality}


if __name__ == "__main__":
    result = run_analysis()
    print(result["answers"].to_string(index=False))
