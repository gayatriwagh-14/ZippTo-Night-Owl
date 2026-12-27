"""Execute the question queries in SQLite and reconcile them with Python."""

from __future__ import annotations

import math
import re
import sqlite3
from pathlib import Path

from src.analysis import CLEAN_DIR, ROOT, run_analysis


def _queries_from_file(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8")
    pieces = re.split(r"(?m)^-- Q(\d+):[^\n]*\n", text)
    queries = []
    for index in range(1, len(pieces), 2):
        question_number = int(pieces[index])
        body = pieces[index + 1]
        sql_lines = [
            line for line in body.splitlines() if not line.strip().startswith("--")
        ]
        statement = "\n".join(sql_lines).split(";", 1)[0].strip()
        if not statement:
            raise ValueError(f"No SQL statement found for question {question_number}.")
        queries.append((question_number, statement))
    if len(queries) != 12:
        raise ValueError(f"Expected 12 SQL queries, found {len(queries)}.")
    return queries


def _close(actual: float, expected: float, label: str, tolerance: float = 0.02) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=0, abs_tol=tolerance):
        raise AssertionError(f"{label} differs: SQL={actual}, Python={expected}")


def validate_sql() -> list[str]:
    result = run_analysis()
    metrics = result["metrics"]
    connection = sqlite3.connect(CLEAN_DIR / "zippto_analysis.sqlite")
    messages = []
    try:
        for question_number, query in _queries_from_file(ROOT / "sql" / "analysis_queries.sql"):
            rows = connection.execute(query).fetchall()
            if question_number == 1:
                _close(rows[0][0], metrics["all_clean_delivered_orders"], "Q1")
            elif question_number == 2:
                expected = {
                    row["city"]: row["net_gmv"]
                    for row in metrics["city_net_gmv"]
                }
                if [row[0] for row in rows] != [
                    row["city"] for row in metrics["city_net_gmv"]
                ]:
                    raise AssertionError("Q2 city ranking differs between SQL and Python.")
                for city, net_gmv in rows:
                    _close(net_gmv, expected[city], f"Q2 {city}")
            elif question_number == 3:
                _close(rows[0][0], metrics["night_order_percentage"], "Q3")
            elif question_number == 4:
                for period, average, _count in rows:
                    _close(average, metrics["order_gmv_aov"][period], f"Q4 {period}")
            elif question_number == 5:
                for period, percentage, observed in rows:
                    expected = metrics["on_time"][period]
                    _close(percentage, expected["percentage"], f"Q5 {period}")
                    if observed != expected["observed"]:
                        raise AssertionError(f"Q5 observed row count differs for {period}.")
            elif question_number == 6:
                for period, _count, _revenue, _rider, _packaging, _store, margin in rows:
                    expected = metrics["contribution_components"][period][
                        "contribution_margin_per_order"
                    ]
                    _close(margin, expected, f"Q6 {period}")
            elif question_number == 7:
                city, _count, _cost, margin = rows[0]
                expected = metrics["city_night_margin"][0]
                if city != expected["city"]:
                    raise AssertionError("Q7 worst city differs between SQL and Python.")
                _close(margin, expected["contribution_margin_per_order"], "Q7 margin")
            elif question_number == 8:
                _close(rows[0][2], metrics["night_repeat_rate"], "Q8")
                if rows[0][0] != metrics["repeat_customers"]:
                    raise AssertionError("Q8 repeat customer count differs.")
            elif question_number == 9:
                expected = metrics["refund_rates"]
                for period, rate, _refunded_gmv in rows:
                    _close(rate, expected[period], f"Q9 {period}")
            elif question_number == 10:
                _close(
                    rows[0][0],
                    metrics["quality"]["duplicate_order_rows_removed"],
                    "Q10",
                    tolerance=0,
                )
            elif question_number == 11:
                _close(
                    rows[0][0],
                    metrics["quality"]["raw_utc_stamped_rows"],
                    "Q11",
                    tolerance=0,
                )
            elif question_number == 12:
                experiment = metrics["experiment"]
                expected = {
                    "free_delivery": experiment["free_delivery_orders_per_user"],
                    "control": experiment["control_orders_per_user"],
                }
                for group, _count, _users, rate, lift in rows:
                    _close(rate, expected[group], f"Q12 {group}", tolerance=0.00001)
                    _close(lift, experiment["lift_percentage"], "Q12 lift")
            messages.append(f"Q{question_number}: SQL agrees with Python.")
    finally:
        connection.close()
    return messages


if __name__ == "__main__":
    for message in validate_sql():
        print(message)
