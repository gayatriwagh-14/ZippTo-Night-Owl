-- Q1: Clean delivered order count for all 16 weeks.
SELECT COUNT(*) AS delivered_orders
FROM delivered_orders;

-- Q2: Net GMV by city since launch; refund amounts are already linked to their order.
SELECT city, ROUND(SUM(gmv + refund_gmv), 2) AS net_gmv_inr
FROM delivered_orders
WHERE order_date >= '2026-09-28'
GROUP BY city
ORDER BY net_gmv_inr DESC;

-- Q3: Night share; IST hours 00, 01, 02, and 03 are the night window.
SELECT
    ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 4)
        AS night_order_percentage
FROM delivered_orders
WHERE order_date >= '2026-09-28';

-- Q4: Average original order GMV by night/day since launch.
SELECT period, ROUND(AVG(gmv), 2) AS average_gmv_inr, COUNT(*) AS orders
FROM delivered_orders
WHERE order_date >= '2026-09-28'
GROUP BY period;

-- Q5: On-time percentage among rows with observed delivery duration.
SELECT period,
       ROUND(100.0 * SUM(CASE WHEN on_time = 1 THEN 1 ELSE 0 END) / COUNT(*), 4)
           AS on_time_percentage,
       COUNT(*) AS observed_delivery_times
FROM delivered_orders
WHERE order_date >= '2026-09-28' AND on_time_observed = 1
GROUP BY period;

-- Q6: Contribution/order. The calendar CTE charges every enabled store every night,
-- including zero-order store-nights. Local order_date avoids UTC date shifts in SQLite.
WITH RECURSIVE calendar(night_date) AS (
    SELECT '2026-09-28'
    UNION ALL
    SELECT date(night_date, '+1 day')
    FROM calendar
    WHERE night_date < (SELECT MAX(order_date) FROM delivered_orders)
),
all_store_night_cost AS (
    SELECT COUNT(*) * 2300.0 AS total_cost
    FROM stores CROSS JOIN calendar
    WHERE stores.night_enabled = 1
),
order_finance AS (
    SELECT period,
           0.22 * (gmv - discount + refund_gmv) + delivery_fee AS net_revenue,
           cr.rider_cost_per_order AS rider_cost,
           7.0 AS packaging_cost
    FROM delivered_orders d
    JOIN cost_rider_by_hour cr ON cr.hour = d.hour_ist
    WHERE order_date >= '2026-09-28'
)
SELECT period,
       COUNT(*) AS orders,
       ROUND(SUM(net_revenue), 2) AS net_revenue_inr,
       ROUND(SUM(rider_cost), 2) AS rider_cost_inr,
       ROUND(SUM(packaging_cost), 2) AS packaging_cost_inr,
       ROUND(CASE WHEN period = 'Night' THEN (SELECT total_cost FROM all_store_night_cost)
                  ELSE 0 END, 2) AS night_store_cost_inr,
       ROUND((SUM(net_revenue - rider_cost - packaging_cost)
              - CASE WHEN period = 'Night' THEN
                    (SELECT total_cost FROM all_store_night_cost)
                ELSE 0 END) / COUNT(*), 2) AS contribution_margin_per_order_inr
FROM order_finance
GROUP BY period
ORDER BY period;

-- Q7: City with the lowest margin/night order; includes zero-order store nights.
WITH RECURSIVE calendar(night_date) AS (
    SELECT '2026-09-28'
    UNION ALL
    SELECT date(night_date, '+1 day')
    FROM calendar
    WHERE night_date < (SELECT MAX(order_date) FROM delivered_orders)
),
city_cost AS (
    SELECT s.city, COUNT(*) * 2300.0 AS store_cost
    FROM stores s CROSS JOIN calendar
    WHERE s.night_enabled = 1
    GROUP BY s.city
),
night_finance AS (
    SELECT d.city, COUNT(*) AS night_orders,
           SUM(0.22 * (d.gmv - d.discount + d.refund_gmv) + d.delivery_fee
               - cr.rider_cost_per_order - 7.0) AS variable_contribution
    FROM delivered_orders d
    JOIN cost_rider_by_hour cr ON cr.hour = d.hour_ist
    WHERE d.order_date >= '2026-09-28' AND d.is_night = 1
    GROUP BY d.city
)
SELECT n.city, n.night_orders,
       ROUND(c.store_cost, 2) AS night_store_cost_inr,
       ROUND((n.variable_contribution - c.store_cost) / n.night_orders, 2)
           AS contribution_margin_per_night_order_inr
FROM night_finance n
JOIN city_cost c ON c.city = n.city
ORDER BY contribution_margin_per_night_order_inr ASC
LIMIT 1;

-- Q8: Customers with 2+ night orders divided by customers with 1+ night order.
WITH customer_nights AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM delivered_orders
    WHERE order_date >= '2026-09-28' AND is_night = 1
    GROUP BY customer_id
)
SELECT SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       COUNT(*) AS night_customers,
       ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4)
           AS night_repeat_rate
FROM customer_nights;

-- Q9: Refund GMV rate based on linked refund GMV and original delivered GMV by period.
SELECT period,
       ROUND(100.0 * -SUM(refund_gmv) / SUM(gmv), 4) AS refund_rate_percentage,
       ROUND(-SUM(refund_gmv), 2) AS refunded_gmv_inr
FROM delivered_orders
WHERE order_date >= '2026-09-28'
GROUP BY period;

-- Q10: Raw duplicate rows are extra rows sharing order_id, before filtering.
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM raw_orders;

-- Q11: Raw UTC timestamps carry the explicit Z marker.
SELECT COUNT(*) AS raw_utc_stamped_rows
FROM raw_orders
WHERE created_at LIKE '%Z';

-- Q12: Orders per assigned user includes assigned users with zero night orders.
WITH group_orders AS (
    SELECT a.experiment_group,
           COUNT(d.order_id) AS night_orders,
           COUNT(DISTINCT a.customer_id) AS assigned_users
    FROM experiment_assignment a
    LEFT JOIN delivered_orders d
      ON d.customer_id = a.customer_id
     AND d.order_date >= '2026-09-28'
     AND d.is_night = 1
    GROUP BY a.experiment_group
),
rates AS (
    SELECT experiment_group, night_orders, assigned_users,
           1.0 * night_orders / assigned_users AS orders_per_assigned_user
    FROM group_orders
)
SELECT experiment_group, night_orders, assigned_users,
       ROUND(orders_per_assigned_user, 6) AS orders_per_assigned_user,
       ROUND(100.0 * (
           (SELECT orders_per_assigned_user FROM rates WHERE experiment_group = 'free_delivery')
           / (SELECT orders_per_assigned_user FROM rates WHERE experiment_group = 'control')
           - 1
       ), 4) AS free_delivery_lift_percentage
FROM rates
ORDER BY experiment_group;
