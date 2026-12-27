"""Interactive Streamlit dashboard for the ZippTo Night Owl challenge."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.calculations import LAUNCH_DATE, add_order_costs
from src.data_cleaning import clean_data, load_inputs, standardize_city


st.set_page_config(
    page_title="ZippTo Night Owl",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAVY = "#13233A"
TEAL = "#12A89D"
GOLD = "#F2B84B"
CORAL = "#E97868"


@st.cache_data(show_spinner="Loading and cleaning the original challenge data...")
def load_dashboard_data():
    data = load_inputs(ROOT / "data" / "raw")
    orders, refunds, quality = clean_data(data)
    customers = data["customers"].copy()
    customers["city"] = standardize_city(customers["city"])
    assignments = data["experiment_assignment"].merge(
        customers[["customer_id", "city"]], on="customer_id", how="left", validate="one_to_one"
    )
    orders = orders.merge(
        assignments[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    return data, orders, assignments, quality


def money(value):
    return "Not available" if value is None else f"INR {value:,.2f}"


def pct(value):
    return "Not available" if value is None else f"{value:.2f}%"


st.title("ZippTo Night Owl – Business Performance & Profitability Analysis")
st.caption(
    "Real challenge data • IST-normalized • cleaned delivered orders • "
    "night = 00:00–03:59 IST • since launch = 28 Sep 2026 onward"
)

try:
    data, all_orders, assignments, quality = load_dashboard_data()
except Exception as error:
    st.error(f"Could not load and clean the provided challenge data: {error}")
    st.stop()

launch_orders = all_orders.loc[
    all_orders["created_at_ist"].ge(LAUNCH_DATE.tz_localize("Asia/Kolkata"))
].copy()
available_cities = sorted(launch_orders["city"].dropna().unique())
minimum_date = pd.to_datetime(launch_orders["order_date"]).min().date()
maximum_date = pd.to_datetime(launch_orders["order_date"]).max().date()

with st.sidebar:
    st.header("Filters")
    selected_cities = st.multiselect("City", available_cities, default=available_cities)
    date_range = st.date_input(
        "Order date range",
        value=(minimum_date, maximum_date),
        min_value=minimum_date,
        max_value=maximum_date,
    )
    period_selection = st.multiselect(
        "Night/day period", ["Night", "Day"], default=["Night", "Day"]
    )
    experiment_selection = st.multiselect(
        "Experiment group (experiment panel only)",
        ["free_delivery", "control"],
        default=["free_delivery", "control"],
    )
    st.caption(
        "The experiment-group filter applies only to the experiment panel. "
        "Overall economics remain based on all assigned users."
    )

if not selected_cities or not period_selection:
    st.info("Choose at least one city and one time period to display results.")
    st.stop()
if isinstance(date_range, tuple):
    if len(date_range) != 2:
        st.info("Choose both a start and end date.")
        st.stop()
    start_date, end_date = date_range
else:
    start_date = end_date = date_range

date_filtered = launch_orders.loc[
    launch_orders["city"].isin(selected_cities)
    & pd.to_datetime(launch_orders["order_date"]).between(
        pd.Timestamp(start_date), pd.Timestamp(end_date)
    )
].copy()
selected = date_filtered.loc[date_filtered["period"].isin(period_selection)].copy()

if selected.empty:
    st.warning("No delivered orders match the selected filters.")
    st.stop()

selected, _ = add_order_costs(
    selected,
    data["stores"],
    data["cost_rider_by_hour"],
    data["cost_sheet"],
)

night_orders = selected.loc[selected["is_night"]]
day_orders = selected.loc[~selected["is_night"]]
enabled_stores = data["stores"].loc[
    data["stores"]["night_enabled"].astype(str).str.casefold().eq("true")
    & data["stores"]["city"].isin(selected_cities)
]
night_dates = pd.date_range(start_date, end_date, freq="D")
night_store_cost = (
    len(enabled_stores)
    * len(night_dates)
    * float(data["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    if "Night" in period_selection
    else 0.0
)
allocated_store_cost = float(selected["allocated_cost"].sum())
unoccupied_store_cost = max(0.0, night_store_cost - allocated_store_cost)
contribution_margin = float(
    selected["order_contribution_margin"].sum() - unoccupied_store_cost
)
on_time_orders = selected.loc[selected["on_time_observed"]]
on_time_percentage = (
    float(on_time_orders["on_time"].mean() * 100) if not on_time_orders.empty else None
)
night_refund_rate = (
    float(-night_orders["refund_gmv"].sum() / night_orders["gmv"].sum() * 100)
    if not night_orders.empty and night_orders["gmv"].sum()
    else None
)
day_refund_rate = (
    float(-day_orders["refund_gmv"].sum() / day_orders["gmv"].sum() * 100)
    if not day_orders.empty and day_orders["gmv"].sum()
    else None
)
night_customers = night_orders.groupby("customer_id").size()
repeat_customers = int((night_customers >= 2).sum())
night_repeat_rate = (
    repeat_customers / len(night_customers) * 100 if len(night_customers) else None
)
night_margin = (
    float(
        (
            night_orders["order_contribution_margin"].sum()
            - unoccupied_store_cost
        )
        / len(night_orders)
    )
    if len(night_orders)
    else None
)
day_margin = (
    float(day_orders["order_contribution_margin"].mean()) if len(day_orders) else None
)

st.subheader("A. Executive Overview")
kpis = st.columns(6)
kpis[0].metric("Delivered orders", f"{len(selected):,}")
kpis[1].metric("Total GMV", money(float(selected["gmv"].sum())))
kpis[2].metric("Net revenue", money(float(selected["net_revenue"].sum())))
kpis[3].metric("Contribution margin", money(contribution_margin))
kpis[4].metric(
    "Night order share",
    pct(len(night_orders) / len(selected) * 100),
)
kpis[5].metric("On-time delivery", pct(on_time_percentage))
st.caption(
    f"Store-night cost in selected city/date window: {money(night_store_cost)} "
    f"(zero-order portion: {money(unoccupied_store_cost)})."
)

st.divider()
st.subheader("B. Night vs Day Analysis")
left, right = st.columns(2)
with left:
    order_compare = pd.DataFrame(
        {
            "Period": ["Night", "Day"],
            "Orders": [len(night_orders), len(day_orders)],
            "Net revenue": [night_orders["net_revenue"].sum(), day_orders["net_revenue"].sum()],
        }
    )
    fig = px.bar(
        order_compare,
        x="Period",
        y="Orders",
        color="Period",
        color_discrete_map={"Night": NAVY, "Day": TEAL},
        title="Delivered order volume",
    )
    st.plotly_chart(fig, width="stretch")
with right:
    revenue_compare = order_compare.melt(
        id_vars="Period", value_vars="Net revenue", var_name="Measure", value_name="INR"
    )
    fig = px.bar(
        revenue_compare,
        x="Period",
        y="INR",
        color="Period",
        color_discrete_map={"Night": NAVY, "Day": TEAL},
        title="Net revenue after discounts and linked refunds",
    )
    st.plotly_chart(fig, width="stretch")

period_rows = []
for label, frame in (("Night", night_orders), ("Day", day_orders)):
    period_rows.append(
        {
            "Period": label,
            "Orders": len(frame),
            "Average order GMV": frame["gmv"].mean() if len(frame) else None,
            "On-time delivery (%)": (
                frame.loc[frame["on_time_observed"], "on_time"].mean() * 100
                if frame["on_time_observed"].any()
                else None
            ),
            "Refund rate (%)": (
                -frame["refund_gmv"].sum() / frame["gmv"].sum() * 100
                if len(frame) and frame["gmv"].sum()
                else None
            ),
            "Contribution margin/order": night_margin if label == "Night" else day_margin,
        }
    )
st.dataframe(pd.DataFrame(period_rows).style.format(precision=2), width="stretch")

st.divider()
st.subheader("C. City Performance")
city_rows = []
for city in selected_cities:
    city_data = selected.loc[selected["city"].eq(city)]
    city_night = city_data.loc[city_data["is_night"]]
    city_stores = enabled_stores.loc[enabled_stores["city"].eq(city)]
    city_fixed_cost = (
        len(city_stores)
        * len(night_dates)
        * float(data["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
        if "Night" in period_selection
        else 0.0
    )
    city_unoccupied = max(0.0, city_fixed_cost - float(city_night["allocated_cost"].sum()))
    city_rows.append(
        {
            "City": city,
            "Net GMV": float(city_data["net_gmv"].sum()),
            "Contribution margin": float(
                city_data["order_contribution_margin"].sum() - city_unoccupied
            ),
            "Night orders": len(city_night),
            "Night contribution/order": (
                float(
                    (
                        city_night["order_contribution_margin"].sum()
                        - city_unoccupied
                    )
                    / len(city_night)
                )
                if len(city_night)
                else None
            ),
        }
    )
city_table = pd.DataFrame(city_rows).sort_values("Net GMV", ascending=False)
left, right = st.columns(2)
with left:
    fig = px.bar(
        city_table,
        x="City",
        y="Net GMV",
        color="City",
        title="City-wise net GMV (INR)",
    )
    st.plotly_chart(fig, width="stretch")
with right:
    fig = px.bar(
        city_table,
        x="City",
        y="Contribution margin",
        color="City",
        title="Contribution margin by city (INR)",
    )
    fig.add_hline(y=0, line_dash="dash", line_color=CORAL)
    st.plotly_chart(fig, width="stretch")
st.dataframe(city_table.style.format(precision=2), width="stretch")

st.divider()
st.subheader("D. Customer Behaviour")
customer_cols = st.columns(3)
customer_cols[0].metric("Night repeat rate", pct(night_repeat_rate))
customer_cols[1].metric("Repeat night customers", f"{repeat_customers:,}")
customer_cols[2].metric("Customers with a night order", f"{len(night_customers):,}")

daily = (
    selected.assign(order_date=pd.to_datetime(selected["order_date"]))
    .groupby("order_date", as_index=False)
    .agg(orders=("order_id", "size"), night_orders=("is_night", "sum"))
)
fig = px.line(daily, x="order_date", y=["orders", "night_orders"], markers=True,
              title="Customer ordering activity")
fig.update_layout(legend_title_text="Order type")
st.plotly_chart(fig, width="stretch")

experiment_orders = date_filtered.loc[date_filtered["is_night"]].copy()
if experiment_selection:
    experiment_orders = experiment_orders.loc[
        experiment_orders["experiment_group"].isin(experiment_selection)
    ]
eligible_assignments = assignments.loc[
    assignments["city"].isin(selected_cities)
    & assignments["experiment_group"].isin(experiment_selection)
]
assigned_counts = eligible_assignments.groupby("experiment_group")["customer_id"].nunique()
experiment_counts = experiment_orders.groupby("experiment_group")["order_id"].count()
experiment_table = pd.DataFrame(
    {
        "Assigned group": ["free_delivery", "control"],
        "Assigned users": [
            int(assigned_counts.get("free_delivery", 0)),
            int(assigned_counts.get("control", 0)),
        ],
        "Night orders": [
            int(experiment_counts.get("free_delivery", 0)),
            int(experiment_counts.get("control", 0)),
        ],
    }
)
experiment_table["Night orders / assigned user"] = (
    experiment_table["Night orders"] / experiment_table["Assigned users"].replace(0, pd.NA)
)
if {"free_delivery", "control"}.issubset(set(experiment_selection)):
    rates = experiment_table.set_index("Assigned group")[
        "Night orders / assigned user"
    ]
    free_rate = rates.get("free_delivery")
    control_rate = rates.get("control")
    lift = (
        (free_rate / control_rate - 1) * 100
        if pd.notna(free_rate) and pd.notna(control_rate) and control_rate > 0
        else None
    )
else:
    lift = None
fig = px.bar(
    experiment_table,
    x="Assigned group",
    y="Night orders / assigned user",
    color="Assigned group",
    title="Free delivery versus control: night orders per assigned user",
    color_discrete_map={"free_delivery": GOLD, "control": NAVY},
)
st.plotly_chart(fig, width="stretch")
st.dataframe(experiment_table.style.format(precision=4), width="stretch")
st.caption(
    f"Experiment lift among the displayed groups: {pct(lift)}. "
    "Assigned-user denominators include people with no night orders."
)

st.divider()
st.subheader("E. Profitability Analysis")
cost_rows = []
for label, frame in (("Night", night_orders), ("Day", day_orders)):
    is_night_period = label == "Night"
    fixed_cost = night_store_cost if is_night_period else 0.0
    total_cm = (
        frame["order_contribution_margin"].sum() - unoccupied_store_cost
        if is_night_period
        else frame["order_contribution_margin"].sum()
    )
    cost_rows.append(
        {
            "Period": label,
            "Orders": len(frame),
            "Net revenue": float(frame["net_revenue"].sum()),
            "Rider costs": float(frame["rider_cost"].sum()),
            "Packaging costs": float(frame["packaging_cost"].sum()),
            "Night store costs": fixed_cost,
            "Contribution margin": float(total_cm),
            "Contribution margin/order": (
                float(total_cm / len(frame)) if len(frame) else None
            ),
        }
    )
st.dataframe(pd.DataFrame(cost_rows).style.format(precision=2), width="stretch")

hourly = (
    selected.groupby("hour_ist", as_index=False)
    .agg(orders=("order_id", "size"), contribution=("order_contribution_margin", "sum"))
)
fig = px.bar(hourly, x="hour_ist", y="orders", title="Orders by IST hour")
fig.update_xaxes(dtick=1, title="IST hour")
st.plotly_chart(fig, width="stretch")

st.divider()
st.subheader("F. Business Recommendations")
if night_margin is not None and night_margin < 0:
    worst_city = (
        city_table.dropna(subset=["Night contribution/order"])
        .sort_values("Night contribution/order")
        .iloc[0]
    )
    st.warning(
        f"Night contribution is negative at INR {night_margin:,.2f} per order for this selection. "
        f"Prioritize a store-hour review in {worst_city['City']}, the weakest displayed city "
        f"at INR {worst_city['Night contribution/order']:,.2f} per night order."
    )
else:
    st.success(
        "Night contribution is non-negative for this selection. Preserve the current operating "
        "model while monitoring city-level cost and service differences."
    )
st.write(
    f"Experiment comparison is an observed frequency check: {pct(lift)} lift in night orders "
    "per assigned user for the selected cities/date window. It does not by itself establish "
    "statistical significance or prove long-term habit formation."
)
st.caption(
    f"Data quality: {quality['delivered_missing_delivery_minutes']:,} delivered orders have "
    "no recorded delivery duration; they are excluded from on-time denominators."
)
