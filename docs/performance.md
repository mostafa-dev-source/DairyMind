
# Simulated performance evaluation

The figures below come from deterministic 48-hour replays for Hayat Dairy. The two strategies within each replay share the same starting stock, factory, simulated weather, external demand draws, supplier availability, route delays, expiry rules and safety checks.

The optimized branch couples forecast-based cooling with a demand model and a linear allocation of released raw milk. It may complete one simulated trade under the explicit assumption that both fictional counterparties approve. The conventional branch uses reactive thermostats and a seasonal-naive first reorder followed by previous-day demand. Both use the same FEFO stock rules. The report does not assume discretionary recovery approvals.

## Combined industrial crisis

| Measure | Conventional | DairyMind AI | AI − conventional |
| --- | ---: | ---: | ---: |
| Unfulfilled demand | 18,036 units | 12,050 units | −5,986 units |
| Order fulfillment | 52.67% | 68.38% | +15.71 percentage points |
| Chilled temperature target RMSE | 0.58°C | 0.24°C | −0.34°C |
| Cooling electricity | 4,765.41 kWh | 4,682.55 kWh | −82.86 kWh |
| Processing electricity | 1,345.31 kWh | 2,189.17 kWh | +843.86 kWh |
| Total electricity | 6,110.72 kWh | 6,871.72 kWh | +761.00 kWh |
| Production cost | QAR 31,594.65 | QAR 48,720.55 | +QAR 17,125.90 |
| Recorded waste | 0 L-eq | 0 L-eq | 0 L-eq |
| Estimated operating contribution | QAR 91,218.28 | QAR 106,224.74 | +QAR 15,006.46 |

The optimized branch consumed **12.45% more total electricity**. Cooling used 82.86 kWh less, while the extra output and product mix used 843.86 kWh more processing electricity. Both controllers stayed within the zone risk limits during this replay. Chilled temperatures tracked their targets more closely under predictive cooling.

## Refrigeration failure

| Measure | Conventional | DairyMind AI | AI − conventional |
| --- | ---: | ---: | ---: |
| Time above zone risk limits | 79 zone-hours | 61 zone-hours | −18 zone-hours |
| Product temperature-risk exposure | 996,333 unit-hours | 900,244 unit-hours | −96,089 unit-hours |
| Unfulfilled demand | 19,261 units | 24,983 units | +5,722 units |
| Order fulfillment | 30.67% | 10.07% | −20.60 percentage points |
| Estimated operating contribution | QAR 41,097.34 | QAR 9,638.98 | −QAR 31,458.37 |

The predictive branch withheld new production when the refrigeration outage was projected to exceed chilled limits. Its estimated contribution fell **76.55%** and fulfillment declined. The reactive branch consumed 889.96 kWh of processing electricity before or between its point-in-time thermal holds. The predictive branch consumed zero processing electricity. The reduced exposure and lower fulfillment are the measured consequences of the hold policy in this scenario.

## Calculations

- **Electricity and financial contribution.** The replay measures hourly cooling draw and production energy. Contribution includes sales, net recovery and trade revenue, less acquisition cost, electricity and modeled production expense. It excludes fixed overhead, capital costs, taxes and labor.
- **Shortage and fulfillment.** Shortage is simulated demand units minus sold units. Fulfillment divides sold units by demand. The closing raw gap uses the next production allocation at the final state.
- **Thermal risk.** An excursion is one zone-hour over its threshold. Degree-hours accumulate the temperature difference above the limit. Product exposure weights hours above material-specific limits or with missing sensor data by batch quantity. Chilled target RMSE covers cold storage and raw tanks. Response time measures elapsed hours to the first cooling command of at least 80% duty.
- **Waste and surplus.** Waste is expired or QA-failed volume, adjusted by product input factors. Released closing stock above the forecast daily requirement contributes to surplus. A held batch is a temperature-risk finding until expiration or a simulated QA disposition records waste.
- **Forecast accuracy.** The pooled demand scorecard recorded 12.85% held-out WAPE for seasonal naive and 5.91% for the selected model. This score comes from the chronological synthetic historical test window, independent of the 48-hour operational replay.
- **Difference.** Absolute changes use AI minus conventional. Percent change uses the absolute conventional value as denominator when it is nonzero. Calculations use unrounded values, so displayed totals can differ by the last digit.

## Reproduce

Use the initialized virtual environment interpreter from the project root.

~~~text
python -m dairymind.cli evaluate --scenario combined --hours 48
python -m dairymind.cli evaluate --scenario failure --hours 48 --out runtime/refrigeration-failure.json
~~~

The JSON reports contain all metrics, exact display values, assumptions and both hourly traces. Results are repeatable synthetic estimates for the supplied fixtures. They do not establish verified plant performance or shelf life.
