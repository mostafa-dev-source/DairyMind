
# DairyMind Industrial Dataset 360 integration

The original ZIP was extracted into [data/industrial360](../data/industrial360). The CSVs, metadata and source README retain their original bytes. The holdout file lives in the [evaluation subdirectory](../data/industrial360/evaluation). The source describes a synthetic Qatar benchmark with fictional buyers and illustrative finances. [Source README](../data/industrial360/README.md)

## Archive audit

All 16 archive entries were inspected. The historical loader validates the schemas, counts and primary keys against the manifest, reconciles batch and inventory quantities, and checks linked dates, assets and suppliers. It includes only the historical entries named explicitly in its allowlist. Hashes of those entries appear in the intake and downloadable report.

| File | Rows or type | Role and audit result |
| --- | ---: | --- |
| README.md | Text | Accounting semantics, sample frequency, quality caveats and holdout policy |
| manifest.json | JSON | Synthetic seed 42, units and source counts |
| scenarios.json | 3 scenarios | Compound crisis, demand drop and power failure inputs. Routine and additional evidence-driven cases run in the same analysis |
| products.csv | 3 | Product cost, selling price, liters of raw milk per kg, shelf life and assumed storage limit |
| assets.csv | 7 | Cold rooms, tank, production room, two trucks and outside air. Production room and outside air have no supplied asset temperature limit |
| suppliers.csv | 3 | Supplier capacity and indicative prices and lead times. Delivery capacity is reconciled through daily supply |
| customers.csv | 4 | Fictional material classes, fees and daily capacity. Every listed customer requires qualification |
| operations.csv | 2,190 | 730 consecutive days × 3 product cohorts. Production equals sold plus surplus plus spoiled |
| batches.csv | 2,190 | Each cohort joins one batch, product, supplier, room and truck. All batches are held or require review |
| quality.csv | 2,190 | Same-day synthetic quality records, cause labels and room/truck maxima. An observation is not a physical release |
| batch_movements.csv | 8,760 | Four dated movements per cohort. Tank, production room, assigned cold room and assigned truck |
| temperatures.csv | 40,880 | Eight three-hour samples per day per asset. Sensor status carries fault and power flags |
| equipment_events.csv | 91 | Refrigeration, truck cooling, sanitation and site power events. F01 identifies the whole site for power events |
| daily_supply.csv | 2,190 | Three supplier observations per day. Delivered liters are within availability and catalog capacity |
| daily_costs.csv | 730 | Electricity draw and tariff, routine maintenance, transport and disposal rate |
| evaluation/holdout_future_30_days.csv | 90 | 2025-12-31 through 2026-01-29, scored only after forecast and replay generation |

Finished product quantities are kg. Raw milk is L. Financial values are QAR. The historical observation range is 2024-01-01 through 2025-12-30. Every day is a production cohort; the closing surplus is a candidate for disposition rather than next-day opening stock.

## Forecast and holdout boundary

A 30-day recursive forecast is generated independently for total loss, surplus, spoiled volume and demand, per product. Weekly seasonal naive, autoregressive ridge and random forest are compared by pre-test validation MAE. Calendar and lagged historical observations supply the model inputs. Exogenous features are held at the last known observation at each origin. Realized outcomes from the same day are targets or retrospective evidence only. Validation residuals give daily planning envelopes; the interface shows empirical coverage and explicitly labels summed envelopes. The component forecasts are independent estimates; the replay cohort ledger enforces the accounting identity.

Internal fit, model selection and historical testing use chronological windows. A selected model is refit on the available historical observations for final inference. Once the 30-day outputs and all paired replay policies exist, a separate evaluation module opens the future CSV, validates the date and product keys, aligns predictions, and computes MAE, RMSE, WAPE, signed bias and empirical interval coverage. It also scores a seasonal-naive forecast constructed from the final seven historical values. Holdout outcomes are not inputs to the plan, recovery allocation, financial ledger or historical fingerprint.

## Triage, investigation and thermal evidence

The cutoff-day batch records join to plant, truck, product, supplier, movements and quality. The workflow shows recorded surplus, recorded spoilage and the portion of recorded surplus awaiting QA clearance. A documented QA decision is required before held surplus can enter recovery matching. The investigation reports both recorded cause counts and descriptive differences in observed production, demand, outside heat, asset excursions, power and quality signals. Associated quantities can overlap. There is no cross-day inventory aging or measured causal effect.

The 3D scene is schematic and draws each recorded asset. The initial date is selected by the largest number of sampled asset-limit excursions; users can inspect any historical day. The replay colors rooms, tanks and trucks from an actual timestamp and displays outside air and the production room without an invented threshold. The measurements do not establish a continuous time above threshold.

## Demand, prevention and equivalent replay

The app selects the most recent 30 historical days as an analogue path. Both policies receive the same product demand, raw deliveries, archived daily costs and original events for each case. All supported cases run automatically. The regime uses historical inputs and is separate from the future accuracy score.

- The conventional schedule uses median production for the corresponding weekday across the prior 56 historical days.
- AI-assisted planning allocates output against the demand forecast, estimated yield, raw milk and capacity constraints. Historical maxima proxy per-product and aggregate manufacturing capacity because the archive does not supply rated production-line capacity. The plan discloses required production before constraints, the planned order and realized simulated output. Both policies proportionally reduce schedules if common raw supply or total capacity binds.
- A Random Forest estimates historical spoilage rates using ambient conditions and linked equipment and site events. It never uses the holdout or realized quality outcomes as inputs. Applying a service suppresses the added simulated fault for its asset. Original analogue incidents remain in place. Power interruption enters as a flag; the supplied outage hours describe scenario severity and are not converted into continuous thermal exposure or an unsupported efficacy curve.
- Each costed service uses the median matching recorded repair cost as a one-off implementation proxy. Policies enable a service only where the scenario adds its fault and a matching price is recorded. The selected policy minimizes the worst contribution shortfall relative to each case's best eligible policy. The mean shortfall across evaluated cases breaks ties, followed by fewer enabled services. Case rankings carry no probability weights. QA actions, planning labor, capital work and software expense remain unpriced.

### Automatic detection and combination

Recorded observations and future sensitivities appear separately. The catalogue uses the entire historical archive for counts of linked failures and sampled temperature excursions, observed demand declines against a preceding 28-day median, overproduction and supply gaps. It uses the documented stress assumptions from the scenario file and historical quantiles or median gaps for additional cases. Raw shortage applies the supplied site delivery cut from the compound crisis independently. Supply-chain disruption only reduces the supplier with the most reported delivery gaps by the 90th percentile of its positive gaps. This is a sensitivity to unfulfilled supplier availability. Historical records do not establish the reason for each gap.

The compound test applies the documented heat, room, truck and site delivery stress together. Additional cases combine heat and cooling with power, demand with overproduction and expiry, and demand with a supplier delivery disruption. The interaction residual is the combined case's modeled loss minus routine loss and the sum of single-driver changes from routine. Each underlying joint replay calculates production, sales, spoilage and surplus once. Expiry sensitivity flags closing surplus with a catalog expiry inside the horizon if unresolved. It stays within surplus and adds zero inventory or provision. The archive has no measured carryover loss.

## Recovery and financial reconciliation

Projected spoiled cohorts may be conditionally matched only to fictional nonfood biogas or licensed treatment customers that accept the spoiled class. The allocator applies each customer's documented daily capacity, price, processing and transport cost. It ranks routes by incremental contribution against that day's disposition tariff. The absence of quality releases blocks allocation of projected surplus. Modeled assigned quantities reduce the remaining spoilage only for the approved conditional scenario. Supervisor approval creates an audit event and report. Real QA release, qualifying an actual customer, shipments and payments are outside this demonstration.

The report uses the combined case with the highest conventional modeled milk loss for headline figures. Those figures use that case's baseline, the selected policy, and any approved conditional recovery for that same case. Each alternative case retains its own paired results and conditional match counts to inspect. The downloadable report includes the case matrix, scenario input evidence, financial calculation inputs, reference-case cohort ledgers, source dates, approved conditional recovery lines, the separate holdout scorecard, and input fingerprints.

| Report line | Calculation and source |
| --- | --- |
| Normal sales | Modeled sold kg × catalog sale price. products.csv |
| Production | Modeled produced kg × production cost. products.csv. Assumed inclusive of raw milk, so the supplier price is not charged a second time |
| Electricity and routine operating costs | Recorded analogue kWh × tariff, plus recorded transport and maintenance. daily_costs.csv. Common to both policies |
| Disposition provision | Remaining surplus and spoiled kg × analogue disposal tariff. daily_costs.csv. A planning provision for each independent cohort |
| Additional implementation | One matching historical median per chosen service. equipment_events.csv. Original analogue maintenance stays in its own line |
| Conditional recovery | Matched kg × customer price, transport and processing terms. customers.csv. Matched volume is removed from the residual disposition provision |
| Cost savings | Conventional total cost minus the selected AI scenario cost. Forecast exposure is excluded from this ledger |
| Contribution change | AI revenue less cost minus conventional contribution, which can differ from cost savings if sales change |

These estimates can be negative. The workflow displays both savings and contribution change, compares the model against the baseline on the holdout, and identifies actual transactions and verified savings as unavailable.

## Independent forecast scorecard

| Future holdout target | Selected-model WAPE | Seasonal-naive WAPE |
| --- | ---: | ---: |
| Demand | 3.87% | 4.67% |
| Total loss | 66.97% | 88.02% |
| Surplus | 94.59% | 115.63% |
| Spoilage | 96.45% | 92.48% |

The future spoilage result favors the baseline on WAPE. The benchmark is useful for discussing uncertainty, particularly rare fault-driven losses. Model selection precedes the future holdout to preserve independent scoring.
