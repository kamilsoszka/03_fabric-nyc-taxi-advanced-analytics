# Solution Architecture — NYC Taxi Advanced Analytics

## 1. End-to-End Flow

The solution implements a Fabric Warehouse–centric analytics architecture designed for pure **Direct Lake** performance and **Report-as-Code** reproducibility:

1. **Warehouse Source Layer (`WWIAnalyticsWarehouse`)**
   - Preserves the raw Wide World Importers NYC Taxi sample tables untouched:
     - Fact source: `dbo.Trip` (10,000 rows)
     - Dimensions: `dbo.Date` (365 rows, `2024-01-01` – `2024-12-30`), `dbo.Time` (500 rows), `dbo.Geography` (50 rows across 5 NYC counties), `dbo.Medallion` (50 rows), `dbo.HackneyLicense` (25 rows), `dbo.Weather` (365 rows)
2. **Materialized Analytical Layer (`dbo.fact_TripAnalytics` + `dbo.usp_BuildTripAnalytics`)**
   - Enriches `dbo.Trip` with financial reconciliation (`CalculatedTotalAmount`, `ReconciliationDifference`, `IsFinanciallyReconciled`), operational KPIs (`AverageSpeedMph`, `RevenuePerMile`, `TipRate`), and load lineage (`_warehouse_loaded_at_utc`).
   - Materializes the output into a physical Delta-backed Warehouse table (`dbo.fact_TripAnalytics`) via `TRUNCATE TABLE` + `INSERT INTO` inside `dbo.usp_BuildTripAnalytics`, eliminating the silent DirectQuery fallback caused by SQL views (`dbo.vw_TripAnalytics`).
3. **Orchestration (`NYC Taxi Refresh Pipeline`)**
   - Executes `[dbo].[usp_BuildTripAnalytics]` in `WWIAnalyticsWarehouse` and chains a Semantic Model refresh of `NYC Taxi Analytics` on success.
4. **Semantic Layer (`NYC Taxi Analytics`)**
   - Pure Direct Lake Star Schema across `fact_TripAnalytics` + 6 dimensions (`Row Count: 10,000` verified in TOM), plus a calculated `_Measures` table holding 40 explicit DAX measures across 8 display folders.
   - Modeling hygiene: hidden foreign/technical keys, explicit `summarizeBy: none` on coordinates/flags/ratios, `TipRate` formatted as `0.00%`, `Date` marked with `dataCategory: Time` and `isKey`, and Auto Date/Time disabled (`__PBI_TimeIntelligenceEnabled = 0`).
   - Relationship design:
     - Active `m:1`: `DateID`, `MedallionID`, `HackneyLicenseID`, `PickupTimeID`, `PickupGeographyID`, and `Weather[DateID] -> Date[DateID]`
     - Inactive `m:1`: `DropoffTimeID -> Time[TimeID]`, `DropoffGeographyID -> Geography[GeographyID]` (activated via `CROSSFILTER(..., NONE)` + `USERELATIONSHIP`)
5. **Presentation & Connected BI (`NYC Taxi Advanced Analytics` & Excel)**
   - **Power BI Report (PBIR `2.15.0`)**: 6-page `1280×720` executive report built programmatically via Fabric REST API (`NYC Taxi Report Builder` notebook) with a unified `pageNavigator`, `ClearAllSlicers` action button, and synced dropdown slicers.
   - **Excel Live Connection**: PivotTables connected live to `NYC Taxi Analytics`, reusing governed DAX measures.
