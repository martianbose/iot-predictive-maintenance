-- Query 1 (Window Functions): 
-- Calculate the running 24-hour moving average of vibration_hz per machine using SQL windowing frames.
SELECT 
    timestamp,
    machine_id,
    vibration_hz,
    AVG(vibration_hz) OVER (
        PARTITION BY machine_id 
        ORDER BY timestamp 
        ROWS BETWEEN 23 PRECEDING AND CURRENT ROW
    ) AS running_24h_avg_vibration
FROM sensor_logs
ORDER BY machine_id, timestamp;


-- Query 2 (Aggregations & Percentiles): 
-- Find time windows where thermal_stress_index exceeded the 90th percentile threshold for each machine.
WITH PercentileCTE AS (
    SELECT 
        machine_id,
        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY thermal_stress_index) OVER (PARTITION BY machine_id) AS p90_thermal_stress
    FROM sensor_logs
),
FilteredThresholds AS (
    SELECT DISTINCT machine_id, p90_thermal_stress FROM PercentileCTE
)
SELECT 
    s.log_id,
    s.timestamp,
    s.machine_id,
    s.thermal_stress_index,
    t.p90_thermal_stress
FROM sensor_logs s
JOIN FilteredThresholds t ON s.machine_id = t.machine_id
WHERE s.thermal_stress_index > t.p90_thermal_stress
ORDER BY s.machine_id, s.timestamp;


-- Query 3 (CTEs & Ranking): 
-- Construct a Common Table Expression (CTE) to rank machines by their cumulative count of predicted failures.
WITH FailurePredictions AS (
    SELECT 
        machine_id,
        SUM(CASE WHEN predicted_failure_prob >= 0.5 THEN 1 ELSE 0 END) AS total_predicted_failures
    FROM sensor_logs
    GROUP BY machine_id
)
SELECT 
    machine_id,
    total_predicted_failures,
    DENSE_RANK() OVER (ORDER BY total_predicted_failures DESC) AS failure_risk_rank
FROM FailurePredictions;