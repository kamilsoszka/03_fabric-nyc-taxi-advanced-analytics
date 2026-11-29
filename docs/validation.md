# Solution Validation — SQL, TOM & DAX Controls

## 1. Warehouse & Materialization Validation (`sql/02_validate_solution.sql`)

Executed against `WWIAnalyticsWarehouse` to confirm full parity between the analytical view (`dbo.vw_TripAnalytics`) and the materialized Direct Lake fact table (`dbo.fact_TripAnalytics`):

| Check | `dbo.fact_TripAnalytics` | `dbo.vw_TripAnalytics` | Status |
|---|---:|---:|---|
| Row count (`total_trips`) | 10,000 | 10,000 | PASS |
| Recorded revenue | $285,930.00 | $285,930.00 | PASS |
| Calculated revenue | $286,080.00 | $286,080.00 | PASS |
| Reconciliation difference | -$150.00 | -$150.00 | PASS |
| Reconciled trips | 5,930 | 5,930 | PASS |

## 2. Direct Lake Verification (TOM via `sempy.fabric.list_tables`)

Verified after Semantic Model refresh to confirm zero DirectQuery fallback:

| Table | Type | TOM Row Count |
|---|---|---:|
| `fact_TripAnalytics` | Table (Direct Lake) | 10,000 |
| `Date` | Table (Direct Lake) | 365 |
| `Weather` | Table (Direct Lake) | 365 |
| `Time` | Table (Direct Lake) | 500 |
| `Geography` | Table (Direct Lake) | 50 |
| `Medallion` | Table (Direct Lake) | 50 |
| `HackneyLicense` | Table (Direct Lake) | 25 |
| `_Measures` | Calculated Table | 1 |

## 3. DAX Measure Verification (`sempy.fabric.evaluate_dax`)

| Measure | Verified Result | Notes |
|---|---:|---|
| `[Total Trips]` | 10,000 | Matches `dbo.fact_TripAnalytics` |
| `[Recorded Revenue]` | $285,930.00 | Matches SQL control total |
| `[Calculated Revenue]` | $286,080.00 | Matches SQL control total |
| `[Reconciliation Difference]` | -$150.00 | 4,070 exception trips (`40.70%`) |
| `[Reconciliation Rate]` | 59.30% | `5,930 / 10,000` |
| `[Tip Rate]` | 12.49% | `DIVIDE([Tip Revenue], [Fare Revenue])` |
| `[Average Speed MPH]` | 20.57 | Verified via DAX |
| `[Revenue per Mile]` | $3.58 | Verified via DAX |
| `[Rainy Day Trips]` | 2,847 | 104 rainy days (`CROSSFILTER` bidirectional) |
| `[Dry Day Trips]` | 7,153 | 261 dry days (`2,847 + 7,153 = 10,000`) |

## 4. Pickup vs. Drop-off Relationship Verification (`USERELATIONSHIP`)

| County | Pickup Trips | Pickup Revenue | Drop-off Trips | Drop-off Revenue |
|---|---:|---:|---:|---:|
| Richmond County | 2,000 | $57,970.00 | 2,000 | $56,640.00 |
| Kings County | 2,000 | $57,910.00 | 2,000 | $57,200.00 |
| Queens County | 2,000 | $57,050.00 | 2,000 | $57,290.00 |
| Bronx County | 2,000 | $56,930.00 | 2,000 | $57,690.00 |
| Manhattan County | 2,000 | $56,070.00 | 2,000 | $57,110.00 |
