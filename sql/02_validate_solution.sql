-- =============================================================================
-- End-to-End SQL Validation: Source View (vw_TripAnalytics) vs Materialized Fact
-- =============================================================================

WITH FactSummary AS (
    SELECT
        COUNT(*) AS total_trips,
        SUM(RecordedTotalAmount) AS recorded_revenue,
        SUM(CalculatedTotalAmount) AS calculated_revenue,
        SUM(ReconciliationDifference) AS reconciliation_difference,
        SUM(CAST(IsFinanciallyReconciled AS BIGINT)) AS reconciled_trips
    FROM dbo.fact_TripAnalytics
),
ViewSummary AS (
    SELECT
        COUNT(*) AS total_trips,
        CAST(SUM(RecordedTotalAmount) AS DECIMAL(18, 2)) AS recorded_revenue,
        SUM(CalculatedTotalAmount) AS calculated_revenue,
        SUM(ReconciliationDifference) AS reconciliation_difference,
        SUM(CAST(IsFinanciallyReconciled AS BIGINT)) AS reconciled_trips
    FROM dbo.vw_TripAnalytics
)
SELECT
    f.total_trips AS fact_trips,
    v.total_trips AS view_trips,
    f.recorded_revenue AS fact_recorded_revenue,
    f.calculated_revenue AS fact_calculated_revenue,
    f.reconciliation_difference AS fact_reconciliation_difference,
    f.reconciled_trips AS fact_reconciled_trips,
    CASE
        WHEN f.total_trips = v.total_trips
         AND f.total_trips = 10000
         AND f.recorded_revenue = v.recorded_revenue
         AND f.calculated_revenue = v.calculated_revenue
         AND f.reconciliation_difference = v.reconciliation_difference
         AND f.reconciled_trips = v.reconciled_trips
        THEN 'PASS'
        ELSE 'FAIL'
    END AS Final_SQL_Validation_Status
FROM FactSummary f
CROSS JOIN ViewSummary v;
