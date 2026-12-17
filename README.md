# NYC Taxi Advanced Analytics in Microsoft Fabric

[![CI](https://github.com/kamilsoszka/03_fabric-nyc-taxi-advanced-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/kamilsoszka/03_fabric-nyc-taxi-advanced-analytics/actions/workflows/ci.yml)

An end-to-end analytics portfolio project built with **Microsoft Fabric Data Warehouse**, **Fabric Data Pipeline**, **Direct Lake Semantic Model**, **Programmatic PBIR Power BI Report (`NYC Taxi Report Builder`)**, **Live Excel PivotTables**, **T-SQL**, **DAX**, **TMDL**, and **native GitHub integration**.

The solution transforms the Wide World Importers NYC Taxi sample dataset into a materialized, Direct Lake–ready Star Schema with financial reconciliation controls, operational KPIs, weather impact analysis (`CROSSFILTER`), pickup vs. drop-off analysis (`USERELATIONSHIP`), six interactive Power BI report pages, and live Excel validation.

![Executive Overview](images/01-nyc-taxi-executive-overview.png)

---

## Architecture overview

```mermaid
flowchart LR
    A[WWI NYC Taxi Sample<br/>dbo.Trip & 6 Dimensions] --> B[WWIAnalyticsWarehouse<br/>dbo.usp_BuildTripAnalytics]
    B --> C[Materialized Fact Table<br/>dbo.fact_TripAnalytics<br/>10,000 rows]
    D[NYC Taxi Refresh Pipeline<br/>Stored Procedure → SM Refresh] -. orchestrates .-> B
    C --> E[NYC Taxi Analytics<br/>Direct Lake Semantic Model<br/>40 DAX Measures]
    F[NYC Taxi Report Builder<br/>Python + Fabric REST API] -. deploys PBIR .-> G[NYC Taxi Advanced Analytics<br/>6-Page PBIR Report]
    E --> G
    E --> H[Excel Live Connection<br/>Governed PivotTable Validation]
    B & D & E & F & G <--> I[GitHub Native Integration<br/>main branch]
```

### Key architectural upgrade: eliminating DirectQuery fallback

Originally, the semantic model queried the SQL view `dbo.vw_TripAnalytics`, which triggered a **silent DirectQuery fallback** in Direct Lake on SQL analytics endpoint (`Row Count: 0` in TOM). Materializing the analytical layer into **`dbo.fact_TripAnalytics`** via **`dbo.usp_BuildTripAnalytics`** and orchestrating refreshes with **`NYC Taxi Refresh Pipeline`** enables **100% pure Direct Lake mode** (`Row Count: 10,000` verified in TOM) while keeping source tables untouched.

---

## Fabric workspace items

| Fabric item | Type | Purpose |
|---|---|---|
| `WWIAnalyticsWarehouse` | Warehouse | Source tables, `dbo.fact_TripAnalytics`, `dbo.usp_BuildTripAnalytics`, and SQL views |
| `NYC Taxi Refresh Pipeline` | Data Pipeline | Runs `[dbo].[usp_BuildTripAnalytics]` followed by Semantic Model refresh |
| `NYC Taxi Analytics` | Semantic Model | Direct Lake Star Schema, relationships, calendar sorting, and 40 DAX measures |
| `NYC Taxi Report Builder` | Notebook | Programmatically deploys the 6-page PBIR report and `RANKX` guards via Fabric REST API |
| `NYC Taxi Advanced Analytics` | Report (PBIR) | 6-page executive & operational Power BI report |

---

## Data model & Warehouse layer

The Star Schema centers on **`fact_TripAnalytics`** (10,000 rows) connected to 6 dimensions plus a dedicated **`_Measures`** table:

- **`Date`** (365 rows, `2024-01-01` – `2024-12-30`, `dataCategory: Time`, key `Date`)
- **`Time`** (500 rows) — active on `PickupTimeID`, inactive on `DropoffTimeID`
- **`Geography`** (50 rows across 5 NYC counties) — active on `PickupGeographyID`, inactive on `DropoffGeographyID`
- **`Medallion`** (50 rows)
- **`HackneyLicense`** (25 rows)
- **`Weather`** (365 rows: 104 rainy days, 261 dry days) — linked to `Date[DateID]`

All foreign keys, technical columns (`_warehouse_loaded_at_utc`), and raw coordinates are properly hidden or configured with `summarizeBy: none`, and `TipRate` is formatted as `0.00%`.

![Semantic Model](images/07-nyc-taxi-semantic-model.png)

![Fabric Warehouse](images/08-nyc-taxi-fabric-warehouse.png)

---

## DAX measure framework (40 measures)

Organized in `_Measures` across 8 display folders:

1. **`01_Core_Metrics`**: `Total Trips`, `Recorded Revenue`, `Calculated Revenue`, `Fare Revenue`, `Tip Revenue`
2. **`02_Operational_Metrics`**: `Average Trip Amount`, `Total Distance Miles`, `Average Distance Miles`, `Average Duration Minutes`, `Average Speed MPH`, `Revenue per Mile`, `Total Passengers`, `Average Passengers per Trip`
3. **`03_Financial_Metrics`**: `Tip Rate`, `Surcharge Revenue`, `Tax Revenue`, `Tolls Revenue`
4. **`04_Data_Quality`**: `Reconciliation Difference`, `Reconciled Trips`, `Exception Trips`, `Reconciliation Rate`, `Exception Rate`
5. **`05_Time_Intelligence`**: `Trips MTD`, `Trips YTD`, `Revenue MTD`, `Revenue YTD`, `Revenue Previous Month`, `Revenue MoM Change`, `Revenue MoM Change %`, `Revenue Previous Year`, `Revenue YoY Change %`
6. **`06_Weather`**: `Average Temperature (F)`, `Average Precipitation (in)`, `Rainy Day Trips` & `Dry Day Trips` (`CROSSFILTER(Weather[DateID], 'Date'[DateID], BOTH)`)
7. **`07_Alternative_Relationships`**: `Trips by Dropoff Geography`, `Revenue by Dropoff Geography`, `Trips by Dropoff Time` (`CROSSFILTER(..., NONE)` + `USERELATIONSHIP(...)`)
8. **`08_Rankings`**: `Payment Type Rank by Revenue`, `Pickup County Rank by Revenue` (`HASONEVALUE` + `RANKX(ALLSELECTED(...))`)

---

## Report pages (`NYC Taxi Advanced Analytics`)

All 6 pages (`1280×720`, PBIR `2.15.0`, `SoftDark` + `Fluent2`) are generated programmatically via `NYC Taxi Report Builder` and include a unified `pageNavigator`, a **`Clear Filters`** (`ClearAllSlicers`) action button, and synchronized dropdown slicers:

1. **Executive Overview** — 5 KPI cards, monthly recorded revenue trend, payment-type revenue & trip share, and pickup county revenue.
   ![Executive Overview](images/01-nyc-taxi-executive-overview.png)
2. **Operational Analysis** — Distance, duration, and speed KPIs alongside monthly volume, time-of-day, day-of-week, and county duration charts.
   ![Operational Analysis](images/02-nyc-taxi-operational-analysis.png)
3. **Financial & Data Quality** — Recorded vs. calculated revenue comparison, reconciliation exceptions by payment type, and monthly exception rate.
   ![Financial and Data Quality](images/03-nyc-taxi-financial-data-quality.png)
4. **Weather Impact** — Rainy vs. dry day trip split (`2,847` vs. `7,153`), monthly trips vs. average temperature, monthly revenue vs. precipitation, and county breakdown.
   ![Weather Impact](images/04-nyc-taxi-weather-impact.png)
5. **Geographic Analysis** — Pickup vs. Drop-off revenue comparison by county (`USERELATIONSHIP`), average trip value, trip duration, and county revenue ranking table.
   ![Geographic Analysis](images/05-nyc-taxi-geographic-analysis.png)
6. **Detailed Analysis** — Interactive 3-slicer exploration (`MonthYear`, `County`, `PaymentType`) over daily trip and reconciliation details.
   ![Detailed Analysis](images/06-nyc-taxi-detailed-analysis.png)

---

## Excel live connection & validation

Excel connects directly to `NYC Taxi Analytics` (`Insert → PivotTable → From Power BI`), reusing governed DAX measures without exporting or duplicating data.

![Excel Integration - Live Analysis](images/09-nyc-taxi-excel-live-analysis.png)

---

## Validated results

| Metric | Validated value | Source |
|---|---:|---|
| Materialized fact rows (`fact_TripAnalytics`) | 10,000 | SQL & TOM Direct Lake |
| Active calendar dates | 365 (`2024-01-01` – `2024-12-30`) | SQL & TOM |
| Recorded revenue | $285,930.00 | SQL & DAX |
| Calculated revenue | $286,080.00 | SQL & DAX |
| Reconciliation difference | -$150.00 | SQL & DAX |
| Reconciled trips | 5,930 (`59.30%`) | SQL & DAX |
| Exception trips | 4,070 (`40.70%`) | SQL & DAX |
| Tip rate | 12.49% | DAX |
| Average speed | 20.57 mph | DAX |
| Revenue per mile | $3.58 | DAX |
| Rainy day trips (`Precipitation > 0`, 104 days) | 2,847 | DAX (`CROSSFILTER`) |
| Dry day trips (`Precipitation = 0`, 261 days) | 7,153 | DAX (`CROSSFILTER`) |
| Final SQL validation | `PASS` | `sql/02_validate_solution.sql` |

---

## Repository structure

```text
.
├── NYC Taxi Advanced Analytics.Report/
├── NYC Taxi Analytics.SemanticModel/
├── NYC Taxi Refresh Pipeline.DataPipeline/
├── NYC Taxi Report Builder.Notebook/
├── WWIAnalyticsWarehouse.Warehouse/
├── docs/
│   ├── architecture.md
│   └── validation.md
├── images/
│   ├── 01-nyc-taxi-executive-overview.png
│   ├── 02-nyc-taxi-operational-analysis.png
│   ├── 03-nyc-taxi-financial-data-quality.png
│   ├── 04-nyc-taxi-weather-impact.png
│   ├── 05-nyc-taxi-geographic-analysis.png
│   ├── 06-nyc-taxi-detailed-analysis.png
│   ├── 07-nyc-taxi-semantic-model.png
│   ├── 08-nyc-taxi-fabric-warehouse.png
│   └── 09-nyc-taxi-excel-live-analysis.png
├── sql/
│   ├── 01_create_vw_TripAnalytics.sql
│   ├── 02_validate_solution.sql
│   └── 03_create_fact_TripAnalytics_and_sp.sql
├── LICENSE
└── README.md
```

---

## Reproduce the project

1. Load the Wide World Importers NYC Taxi sample into `WWIAnalyticsWarehouse` in Microsoft Fabric.
2. Run `sql/01_create_vw_TripAnalytics.sql` and `sql/03_create_fact_TripAnalytics_and_sp.sql` in `WWIAnalyticsWarehouse`.
3. Connect the Fabric workspace to this repository (`main` branch) and sync all items.
4. Run `NYC Taxi Refresh Pipeline` to execute `dbo.usp_BuildTripAnalytics` and refresh `NYC Taxi Analytics`.
5. Run `sql/02_validate_solution.sql` and confirm `Final_SQL_Validation_Status = PASS`.
6. Optionally run `NYC Taxi Report Builder` to regenerate or customize the 6-page PBIR report programmatically.
7. In Excel, open `Insert → PivotTable → From Power BI` → `NYC Taxi Analytics` and refresh the live connection.

---

### Local validation

```bash
python -m pip install -e .[dev]
ruff check src tests && ruff format --check src tests
python src/pm_analytics/tmdl_validator.py
python src/pm_analytics/pbir_validator.py
python src/pm_analytics/sql_validator.py
python src/pm_analytics/notebook_validator.py
pytest -q
```

## Limitations

- The underlying dataset is synthetic with uniform count distributions across counties and payment types (`2,000` trips per county).
- The active dataset covers 2024 (`365` days: `2024-01-01` – `2024-12-30`), so Year-over-Year (`YoY`) measures return `BLANK` until prior-year data is added.
- Source monetary fields in `dbo.Trip` are whole-dollar decimals (`decimal(18, 0)`), preserved as `DECIMAL(18, 2)` in `dbo.fact_TripAnalytics`.

## License

This project is licensed under the [MIT License](LICENSE).
