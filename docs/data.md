
# Data and forecast model

## Scope

The seed is **247**. The history spans **1 January 2025 to 30 June 2026** inclusive, with five fictional companies in Doha, Al Rayyan, Al Wakrah, Al Khor and Dukhan. The deterministic simulation fixture opens at **06:00 AST on 1 July 2026**. It uses the same company, supplier, product, and factory-zone definitions as the historical data. Its opening inventory is a documented reset fixture with a deliberately shared 10,000 L Safa raw-milk batch.

The simulator and data generator use invented costs and operational parameters. Historical weather is generated from Qatar-like seasonal variation. An optional Open-Meteo archive uses public reanalysis and is shown alongside its provenance in Climate Intelligence. It is independent of the reproducible synthetic training data. [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)

| Table | Grain and fields |
| --- | --- |
| company | Fictional company ID, region, packaged production capacity and daily raw supply |
| supplier | Supplier ID, route, share of raw receipts and modeled reliability |
| product | Material ID, typical shelf days and raw-milk input units per output unit |
| weather | Daily temperature extrema with synthetic provenance |
| activity | Company-day deliveries, primary affected supplier, delay hours, disruption, closing raw stock and energy |
| sales | Company-product-day demand, sales, price, promotion, scenario calendar event, opening stock, production, surplus and unusable stock |
| historical_batch | Linked production lot, expiration, output, final remaining units, simulated temperature peak and loss quantity |
| telemetry | Company-zone-day temperature, effective cooling efficiency, failure flag and electricity |
| historical_trade | Settled raw-milk redistribution between linked fictional companies, quantity and simulated value |

The generator uses higher temperatures and lower device efficiency to drive temperature and electricity effects. Sales consume released stock in expiration order. Supply disruptions reduce receipts and increase delays. Historical quality events correlate with elevated temperatures or expiration. Ramadan flags are fixed modeling assumptions for the two historical years. The dataset export includes 546 weather rows, 8,190 company-product-day records and 16,380 zone-day records.

## Thermal and inventory model

Over each one-hour tick, each zone's temperature changes by net heat divided by an effective thermal mass. Heat gain includes an outdoor-to-indoor conductance term, working load and door openings. Removal is rated cooling capacity times commanded duty times effective efficiency. Mass rises with product volume in the tanks and cold storage. Electrical use is compressor draw at modeled coefficient of performance plus standby overhead. Capacity declines with operating duty and simulated degradation. Processing electricity is accounted separately.

The virtual sensor measures the resulting temperature of its zone. A simulated fault records a missing value and triggers an independent safety fallback. A batch accumulates positive degree-hours above its product threshold. Reaching 2 degree-hours triggers a simulated QA hold. Expiration or a recorded simulated QA failure marks stock unsafe. A hold is managed by an explicit QA action, subject to measured conditions, documented simulated QA release, expiration and known exposure. The zone and product thresholds are distinct fictional plant assumptions defined in the source.

## Forecast training and use

Demand and sales each have a separate forecasting pipeline. Model inputs include prior recorded sales, weekday, annual phase, estimated temperature, event flags, company/region, product, promotion, price and opening inventory. Lagged sales always precede the forecast date; the generator stores opening inventory before the day's production or sales. The current scenario adjusts expected demand and feeds the forecast temperature path. Local models recursively roll lag inputs for the 30-day horizon. Beyond the public forecast window, planning uses synthetic seasonal temperatures.

- Fit on the earliest segment, select the lowest validation WAPE in the next 50 days, then score the frozen candidates on the final 50 days.
- Compare weekly seasonal naive, linear regression, random forest, histogram boosting, XGBoost and an autoregressive ridge model.
- Evaluate with MAE, RMSE, WAPE and signed bias using historical one-day-ahead values. Future 7-day and 30-day planning forecasts recursively use model output where observations are unavailable.
- Calibration uses the 90th percentile absolute validation error with a widening planning envelope. Aggregation sums daily bounds; the weekly and monthly ranges have no formal coverage guarantee.
- Company/region data is visible within that company workspace. Model scorecards are pooled over the fictional training dataset.

Selected models are cached under the database's sibling `models` folder and fit on training plus validation for serving. Cache files are local trusted artifacts. Regenerate them with a fresh runtime directory when changing training data or formulas.

## Waste workflow dataset

The Waste Intelligence home screen has a dedicated linked dataset for each fictional company. Its generator uses 365 days of simulated Qatar weather, the existing product and company catalog, and seed 247. It creates product-day production, demand, sales, raw-equivalent stock, loss, opportunity and cost records. Its lot history tracks FEFO shipments, inspections, refrigeration and dispatch interruptions, and rejected or expired volume. The case includes a last-day packaging incident and an intentionally missing release record. A delayed dispatch allocation can expire into the historical surplus write-off series. Every generated record is synthetic. Use **Download source dataset** after loading the case to obtain the exact JSON format.

### Import formats

- **JSON:** An object with `metadata`, `daily`, and any listed linked tables. A flat array of records is also accepted.
- **CSV and JSONL:** Rows default to `daily`. Use `record_type` for linked tables and a `metadata` row for currency or a cutoff. CSV requires UTF-8 and headers.
- **Excel:** Use `.xlsx` with a sheet for each table. Put field names in its first row. The optional `metadata` sheet uses headers and one data row. Formula cells contribute cached values if present.

| Table | Key and useful fields |
| --- | --- |
| metadata | Optional `as_of` and three-letter `currency` such as `QAR` |
| daily | `day`, `product_id` key. `waste_l`, `surplus_l`, `spoilage_l`, `surplus_loss_l`, `unit_cost`, `sale_price_per_l`, `disposal_cost_per_l`, `produced_l`, `sales_l`, `demand_l`, `inventory_l`, `supplier_receipts_l`, `raw_milk_allocated_l`, `capacity_l`, `outside_c`, `room_c`, `tank_c`, `truck_c`, `energy_kwh`, incident flags, `distribution_delay_hours` and `recorded_cause` |
| products | `product_id`, `name`, `max_storage_c` from the dataset's policy, `shelf_days`, `raw_milk_l_per_l` |
| batches | `batch_id`, `product_id`, `remaining_l`, `surplus_l`, `produced_on`, `observed_on`, `expires_on`, `room_id`, `equipment_id`, `supplier_id`, `unit_cost` |
| rooms, equipment, suppliers, trucks | `room_id`, `equipment_id`, `supplier_id` or `truck_id`, and `name`. Equipment can reference `room_id`. |
| quality | `inspection_id`, `batch_id`, `day`, `status` such as `released` or `rejected`, release `documentation`, optional `test_result` such as `pass` or `fail` |
| telemetry | `reading_id`, `day`, `max_c`, linked `batch_id`, room, equipment or truck |
| shipments | `shipment_id`, `day`, `batch_id`, `truck_id`, `quantity_l`, `peak_c`, `delay_hours`, `fefo_violation` |
| maintenance | `maintenance_id`, `equipment_id`, `day`, `status` such as `fault`, and `documentation` |
| power_events | `event_id`, `room_id`, `day`, `duration_hours` |
| packaging, sanitation | `event_id`, `day`, `batch_id` for packaging or `room_id` for sanitation, `status`, `documentation` |
| recovery_routes | `route_id`, `product_id`, `name`, `channel` (`human`, `animal`, `industrial`, `disposal`), `capacity_l`, `lead_days`, `revenue_per_l`, `cost_per_l`, `documentation`. Spoiled-stock industrial routes require `accepted_class=spoiled` and `nonfood_only=1` |

Dates use YYYY-MM-DD. Quantities are liters of raw milk equivalent. Daily surplus is closing stock. Historical total waste can be supplied directly or derived by adding observed spoilage and surplus write-offs when both components exist. Daily product keys and entity IDs are unique. The dataset cutoff defaults to its latest dated daily or batch snapshot record. Batch-level triage uses positive stock observed exactly at that cutoff. Blank or invalid inputs remain missing. The importer flags unsupported columns or analyses through observed-field coverage and rejects conflicting duplicate keys. The upload limit is 8 MB and 30,000 records.

For a simple forecast-only upload use `day,product_id,waste_l`. Include at least 70 consecutive days through the cutoff for one product. To calculate loss exposure in QAR add `unit_cost_qar_l`, or use `unit_cost` with a metadata currency. Batch and recovery nodes will explain which linked inputs are still missing.

### Forecasts, investigation and impact

- Each supported product and target uses up to 730 consecutive daily observations. An uploaded product with 150 consecutive observations supports a 30-day forecast, including demand when recorded. Seven-day loss forecasts remain available from 70 consecutive days when no product qualifies for that target's 30-day horizon. Seasonal naive, autoregressive ridge and random forest compete on validation MAE. Historical test windows follow model selection. Forecasts use observations available at each origin and hold exogenous features at their last observed values. The workflow trains up to 24 eligible product series per target. [scikit-learn lagged-feature and time split guidance](https://scikit-learn.org/stable/auto_examples/applications/plot_time_series_lagged_features.html)
- The nominal 90% daily interval uses absolute validation residuals. Actual held-out coverage is displayed. Summed intervals are planning envelopes. The surplus forecast is closing stock at the end of the horizon.
- Batch screening uses the supplied product temperature limit, dated quality disposition, linked batch and shipment observations, and remaining shelf life. All original records remain reported claims. Confirmed physical food safety, unresolved tests and QA release remain the responsibility of quality staff.
- Cause signals and operational comparisons suggest hypotheses. The reduced-demand screen uses a 15% decline against the recent median and the outside-heat screen uses a 40°C analysis threshold. These are model assumptions. Evidence can identify multiple contributing signals and does not prove causation.
- Recovery uses linear optimization across current batch volumes and route capacities. Material on QA hold receives no allocation. Rejected or expired material can go to documented disposal or an explicitly compatible nonfood industrial route subject to qualification. Usable surplus requires reported release and temperature evidence, an eligible route, and a lead time shorter than remaining shelf life. It uses up to 250 candidate batches and 200 documented routes. Physical eligibility remains subject to the responsible company’s controls.
- Forecast exposure multiplies predicted losses by each modeled product's latest supplied cost in the preceding 30 days. Route estimates use the dated current stock snapshot. Approval records the proposed allocation and keeps physical stock balances unchanged.

### Automatic scenario replay for uploads

In addition to a 30-day demand forecast, quantitative scenario replay requires 30 recent days of demand and production and at least 45 historical rows with positive production and a coherent spoilage amount. The replay uses those records and a per-product random forest spoilage model. The case catalogue shows observations and missing inputs even when a replay is unavailable. Rates use stress intensities drawn from the upload and clipped to the observed product-specific span. Products without contrasting observations retain their recorded conditions.

`capacity_l` defines product-day production capacity. Missing values use the highest observed production as a planning proxy. `raw_milk_allocated_l` is a product-specific allocation in raw milk liters, and `raw_milk_l_per_l` is the observed conversion to the product's reported L-eq. Never repeat a site receipt as a separate allocation for each product. The replay uses daily independent cohorts. Uploaded closing stock stays in the historical evidence and current snapshot, outside the projection's production balance.

For a priced comparison, provide `unit_cost` inclusive of production inputs, `sale_price_per_l` and `disposal_cost_per_l` with a metadata currency. The most recent terms within the analogue price the product's policy results. Cost and contribution differences are subtotals of supplied financial lines. The upload supports no implementation-cost formula for these planning changes. When prices lack coverage, policy selection compares physical loss and unmet demand. The consolidated report uses the paired combined case with the highest conventional modeled loss, or routine if no combination is supported. Current-stock routing and prospective production are distinct ledger scopes.
