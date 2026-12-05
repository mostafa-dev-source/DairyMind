"""Evidence-limited scenario inference and paired planning for uploaded records."""
import math
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from sklearn.ensemble import RandomForestRegressor

from .domain import SEED
from .scenario_analysis import case, choose_reference, combine, demand_changes, interaction, percentile, select_policy

RISK_SIGNALS = (
    "outside_c", "room_c", "tank_c", "truck_c", "power_outage_hours", "refrigeration_failure",
    "truck_failure", "distribution_delay_hours", "supplier_quality_failure", "packaging_failure",
    "sanitation_failure", "handling_failure",
)
POLICIES = ("Demand-aligned planning", "Yield-adjusted planning", "Capacity-buffered planning")
MIN_RATE_ROWS = 45


def eligible_groups(dataset, prediction):
    grouped = defaultdict(list)
    for row in dataset.tables["daily"]:
        grouped[row["product_id"]].append(row)
    demand = prediction["targets"].get("demand_l", {}).get("products", {})
    groups = {}
    for product, rows in grouped.items():
        rate_rows = [row for row in rows if 0 < row.get("produced_l", 0) and 0 <= row.get("spoilage_l", -1) <= row["produced_l"]]
        last = rows[-30:]
        consecutive = len(last) == 30 and (date.fromisoformat(last[-1]["day"]) - date.fromisoformat(last[0]["day"])).days == 29
        if product in demand and len(rate_rows) >= MIN_RATE_ROWS and consecutive and all(
            "produced_l" in row and "demand_l" in row for row in last
        ):
            bounds = {}
            for field in RISK_SIGNALS:
                values = [row[field] for row in rate_rows if field in row]
                if value_range(values):
                    bounds[field] = (min(values), max(values))
            groups[product] = {"rows": rows, "rate_rows": rate_rows, "analogue": last,
                               "demand": demand[product]["daily"], "bounds": bounds}
    return grouped, groups


def detect(dataset, grouped, groups):
    rows = dataset.tables["daily"]
    cutoff = dataset.as_of.isoformat() if dataset.as_of else ""
    products = {row["product_id"]: row for row in dataset.tables["products"]}
    cases = {}

    def add(entry):
        cases[entry["id"]] = entry

    def numeric(key, label, assumption, inputs, observed, evidence, sources=("daily",)):
        add(case(key, label, assumption, inputs if groups else None, observed=observed, evidence=evidence, sources=sources))

    add(case("routine", "Routine operations", (
        "Use the last 30 product-days. Each forecast cohort closes independently; archived closing stock is excluded "
        "from projected cohort balances."
    ) if groups else (
        "A 30-day replay requires a qualifying demand forecast, 30 complete recent days of production and demand, "
        "and at least 45 coherent produced/spoiled observations per product."
    ), {} if groups else None, observed=len(rows), evidence="Validated daily product records.", sources=("daily",)))

    drops = [v for items in grouped.values() for v in demand_changes(
        [item for item in items if "demand_l" in item], "demand_l") if v < 0]
    drop = percentile(drops, .1) if drops else None
    numeric("demand_drop", "Demand drop",
            f"Apply {drop:.1f}% to forecast and analogue demand each day, the 10th percentile of historical negative changes."
            if drops else "Requires recorded demand declines against preceding 28 observed product-days.",
            {"demand_change_pct": drop} if drops else None, len(drops), "Product-days below their prior observed median demand.")

    over = [100 * (row["produced_l"] / row["demand_l"] - 1) for row in rows
            if 0 < row.get("demand_l", 0) < row.get("produced_l", 0)]
    typical_over = median(over) if over else None
    numeric("overproduction", "Overproduction",
            f"Raise conventional orders by {typical_over:.1f}%, the median positive historical overrun, within the same production limits."
            if over else "Requires records with production and positive demand and an observed overrun.",
            {"production_increase_pct": typical_over} if over else None, len(over), "Product-days with production above demand.")

    def signal(field, key, label, *, heat=False, events=0, sources=("daily",)):
        observations = [row[field] for row in rows if field in row]
        threshold = percentile(observations, .95) if heat and observations else 0.
        if heat:
            affected = sum(value >= threshold for value in observations) if value_range(observations) else 0
        else:
            affected = sum(value > 0 for value in observations)
        values = [row[field] for data in groups.values() for row in data["rate_rows"]
                  if field in row and field in data["bounds"]]
        trained_stress = [value for value in values if (value >= threshold if heat else value > 0)]
        value = median(trained_stress) if trained_stress else None
        numeric(key, label,
                f"Apply {field} = {value:.2f} each replay day, the median of relevant observed stressed values linked to spoilage training rows."
                if value is not None else f"Requires contrasting {field} measurements linked to coherent spoilage observations for quantitative replay.",
                {field: value} if value is not None else None, affected if observations else events,
                f"Matching daily observations or linked incidents. {events} linked incident records." if events else "Matching daily observations.",
                sources)

    signal("outside_c", "outside_heat", "Extreme outside temperatures", heat=True)
    power_events = sum(row["day"] <= cutoff and row["duration_hours"] > 0 for row in dataset.tables["power_events"])
    signal("power_outage_hours", "power_failure", "Power failure", events=power_events, sources=("daily", "power_events"))
    signal("refrigeration_failure", "refrigeration_failure", "Refrigeration failure")
    if cases["refrigeration_failure"]["inputs"] is None and any("room_c" in data["bounds"] for data in groups.values()):
        signal("room_c", "room_temperature", "Cold-room temperature problem", heat=True)
    batches = {row["batch_id"]: row for row in dataset.tables["batches"]}
    truck_excursions = 0
    for shipment in dataset.tables["shipments"]:
        product = products.get(batches[shipment["batch_id"]]["product_id"], {})
        if shipment["day"] <= cutoff and "peak_c" in shipment and "max_storage_c" in product:
            truck_excursions += shipment["peak_c"] > product["max_storage_c"]
    signal("truck_failure", "truck_temperature", "Truck temperature problem")
    if cases["truck_temperature"]["inputs"] is None and any("truck_c" in data["bounds"] for data in groups.values()):
        signal("truck_c", "truck_temperature", "Truck temperature problem", heat=True)
    cases["truck_temperature"]["evidence"] += f" {truck_excursions} linked shipments exceeded a supplied product temperature limit."
    cases["truck_temperature"]["sources"].append("shipments")

    usable_raw = bool(groups) and all(products.get(product, {}).get("raw_milk_l_per_l", 0) > 0 and all(
        "raw_milk_allocated_l" in row for row in data["analogue"]) for product, data in groups.items())
    raw_quantities = [sum(row["raw_milk_allocated_l"] for row in daily)
                      for daily in zip(*(data["analogue"] for data in groups.values()), strict=True)] if usable_raw else []
    raw_lower = percentile(raw_quantities, .1) if raw_quantities else None
    raw_median = median(raw_quantities) if raw_quantities else 0.
    reduction = 100 * (1 - raw_lower / raw_median) if raw_median else 0.
    recorded_shortages = sum(row["produced_l"] * products[row["product_id"]]["raw_milk_l_per_l"] > row["raw_milk_allocated_l"]
                             for row in rows if "produced_l" in row and "raw_milk_allocated_l" in row
                             and products.get(row["product_id"], {}).get("raw_milk_l_per_l", 0) > 0)
    numeric("raw_milk_shortage", "Raw milk shortage",
            f"Reduce allocated raw milk each day by {reduction:.1f}%, the historical median-to-tenth-percentile gap."
            if usable_raw and reduction > 0 else "Requires varied product-specific raw milk allocations and a supplied raw milk conversion.",
            {"raw_reduction_pct": reduction} if usable_raw and reduction > 0 else None,
            recorded_shortages, "Product-days where calculated raw use exceeds recorded allocation.", ("daily", "products"))
    delays = sum(row["day"] <= cutoff and row.get("delay_hours", 0) > 0 for row in dataset.tables["shipments"])
    signal("distribution_delay_hours", "supply_disruption", "Supply chain disruption", events=delays, sources=("daily", "shipments"))
    if cases["supply_disruption"]["inputs"] is None and any(row.get("supplier_quality_failure", 0) for row in rows):
        signal("supplier_quality_failure", "supply_disruption", "Supply chain disruption", events=delays, sources=("daily", "shipments"))
    delivery_drops = sum(value < 0 for items in grouped.values() for value in demand_changes(
        [row for row in items if "supplier_receipts_l" in row], "supplier_receipts_l"
    ))
    cases["supply_disruption"]["evidence"] += f" {delivery_drops} receipt observations fell below the preceding 28-observation median."
    for field, label in (("packaging_failure", "Packaging failure"), ("sanitation_failure", "Sanitation failure"),
                         ("supplier_quality_failure", "Supplier quality failure"), ("handling_failure", "Handling failure")):
        if any(row.get(field, 0) for row in rows) and field not in (cases["supply_disruption"]["inputs"] or {}):
            signal(field, field, label)
    if any("tank_c" in row for row in rows):
        signal("tank_c", "tank_temperature", "Tank temperature problem", heat=True)

    expiry = sum(row.get("remaining_l", 0) > 0 and row.get("expires_on", "9999-12-31") <= row.get("observed_on", "")
                 and row["observed_on"] <= cutoff for row in dataset.tables["batches"])
    numeric("inventory_expiration", "Inventory expiration",
            "Flag projected closing surplus that would reach its supplied shelf life by day 30 if unresolved. This is a subset of surplus."
            if groups and all(products.get(product, {}).get("shelf_days", 0) > 0 for product in groups)
            else "Requires a declared shelf life per replayed product to quantify prospective expiry exposure.",
            {"expiry_review": True} if groups and all(products.get(product, {}).get("shelf_days", 0) > 0 for product in groups) else None,
            expiry, "Dated snapshots with positive stock already past the supplied expiry date.", ("batches", "products"))
    cooling = "room_temperature" if "room_temperature" in cases else "refrigeration_failure"
    add(combine("compound_crisis", "Compound crisis", cases,
                ("outside_heat", cooling, "truck_temperature", "raw_milk_shortage")))
    add(combine("combined_thermal_power", "Combined thermal and power risks", cases,
                ("outside_heat", cooling, "power_failure")))
    add(combine("combined_demand_inventory", "Combined demand, production and expiration risks", cases,
                ("demand_drop", "overproduction", "inventory_expiration")))
    add(combine("combined_demand_delivery", "Combined demand and delivery risks", cases,
                ("demand_drop", "supply_disruption")))
    return list(cases.values())


def value_range(values):
    return values and min(values) < max(values)


def features(row):
    return [row.get(field, 0.) for field in RISK_SIGNALS] + [int(field in row) for field in RISK_SIGNALS]


def fitted_rate(rows):
    model = RandomForestRegressor(n_estimators=48, max_depth=6, min_samples_leaf=3, random_state=SEED, n_jobs=1)
    x = [features(row) for row in rows]
    y = [row["spoilage_l"] / row["produced_l"] for row in rows]
    test = len(rows) - max(10, len(rows) // 5)
    model.fit(x[:test], y[:test])
    errors = [abs(actual - estimate) for actual, estimate in zip(y[test:], model.predict(x[test:]), strict=True)]
    score = {"median_absolute_error_percentage_points": round(100 * median(errors), 3),
             "test_rows": len(errors), "test_start": rows[test]["day"]}
    model.fit(x, y)
    return model, score


def setup(dataset, groups):
    products = {row["product_id"]: row for row in dataset.tables["products"]}
    for product, data in groups.items():
        recent = data["analogue"]
        data["capacity"] = max(row.get("produced_l", 0) for row in data["rows"])
        data["weekday"] = {day: median(row["produced_l"] for row in recent
                                       if date.fromisoformat(row["day"]).weekday() == day) for day in range(7)}
        data["typical"] = {field: median(values) for field in RISK_SIGNALS
                           if (values := [row[field] for row in recent if field in row])}
        data["terms"] = {
            term: next((row[term] for row in reversed(recent) if term in row), None)
            for term in ("unit_cost", "sale_price_per_l", "disposal_cost_per_l")
        }
        data["profile"] = products.get(product, {})
        data["model"], data["validation"] = fitted_rate(data["rate_rows"])


def prepare(groups, inputs):
    factor = 1 + inputs.get("demand_change_pct", 0) / 100
    for product, data in groups.items():
        signals = {key: min(max(value, data["bounds"][key][0]), data["bounds"][key][1])
                   for key, value in inputs.items() if key in data["bounds"]}
        rows = data["analogue"]
        rates = data["model"].predict([features(data["typical"] | signals)] + [features(row | signals) for row in rows])
        planned_yield = max(.01, 1 - rates[0])
        new = []
        for row, forecast, rate in zip(rows, data["demand"], rates[1:], strict=True):
            day = forecast["day"]
            demand = forecast["estimate"] * factor
            capacity = row.get("capacity_l", data["capacity"])
            ratio = data["profile"].get("raw_milk_l_per_l", 0)
            if ratio and "raw_milk_allocated_l" in row:
                capacity = min(capacity, row["raw_milk_allocated_l"] * (1 - inputs.get("raw_reduction_pct", 0) / 100) / ratio)
            new.append({"day": day, "analogue": row["day"], "product_id": product, "forecast_demand": demand,
                        "required": demand / planned_yield, "forecast_high": forecast["high"] * factor,
                        "rate": float(rate), "capacity": capacity, "demand": row["demand_l"] * factor,
                        "conventional": data["weekday"][date.fromisoformat(day).weekday()] * (1 + inputs.get("production_increase_pct", 0) / 100),
                        "expires_in_window": bool(inputs.get("expiry_review")) and (
                            date.fromisoformat(day) + timedelta(days=data["profile"]["shelf_days"]) <= date.fromisoformat(data["demand"][-1]["day"])
                        ), **data["terms"]})
        yield from new


def replay(rows, policy, currency):
    balances = defaultdict(float)
    costs = defaultdict(float)
    products = defaultdict(lambda: defaultdict(float))
    plans = defaultdict(lambda: defaultdict(float))
    complete = {term: bool(currency) and all(row[term] is not None for row in rows)
                for term in ("unit_cost", "sale_price_per_l", "disposal_cost_per_l")}
    ledger = []
    for row in rows:
        order = {
            "Conventional schedule": row["conventional"],
            POLICIES[0]: row["forecast_demand"],
            POLICIES[1]: row["required"],
            POLICIES[2]: min(row["required"], row["forecast_high"]),
        }[policy]
        made = min(order, row["capacity"])
        spoiled = made * row["rate"]
        sold = min(row["demand"], made - spoiled)
        surplus = made - spoiled - sold
        quantities = {"demand": row["demand"], "produced": made, "sold": sold, "surplus": surplus,
                      "spoiled": spoiled, "unmet": row["demand"] - sold, "expiry_exposure": surplus if row["expires_in_window"] else 0.}
        for key, quantity in quantities.items():
            balances[key] += quantity
            products[row["product_id"]][key] += quantity
        line = {"day": row["day"], "analogue": row["analogue"], "product_id": row["product_id"], **quantities}
        for term, name, qty in (("unit_cost", "production", made), ("sale_price_per_l", "sales", sold),
                                ("disposal_cost_per_l", "disposal", surplus + spoiled)):
            line[term] = row[term]
            products[row["product_id"]][term] = row[term]
            line[name] = qty * row[term] if complete[term] else None
            if complete[term]:
                costs[name] += line[name]
        if complete["unit_cost"]:
            costs["exposure"] += (surplus + spoiled) * row["unit_cost"]
        plans[row["day"]]["demand"] += row["forecast_demand"]
        plans[row["day"]]["required"] += row["required"]
        plans[row["day"]]["planned"] += made
        ledger.append(line)
    financial = {key: round(costs[key], 2) if key in costs else None
                 for key in ("sales", "production", "disposal")}
    financial["implementation"] = None
    financial["total_cost"] = None
    financial["contribution"] = None
    financial["priced_operating_cost"] = round(costs["production"] + costs["disposal"], 2) if all(
        complete[key] for key in ("unit_cost", "disposal_cost_per_l")
    ) else None
    financial["priced_contribution"] = round(costs["sales"] - costs["production"] - costs["disposal"], 2) if all(complete.values()) else None
    return {"balance": {key: round(value, 3) for key, value in balances.items()}, "financial": financial, "ledger": ledger,
            "loss": round(balances["surplus"] + balances["spoiled"], 3),
            "exposure": round(costs["exposure"], 2) if complete["unit_cost"] else None, "financial_inputs": dict(products),
            "daily_plan": [{"day": day, **{key: round(qty, 3) for key, qty in amounts.items()}} for day, amounts in sorted(plans.items())]}


def evaluate(dataset, prediction):
    grouped, groups = eligible_groups(dataset, prediction)
    cases = detect(dataset, grouped, groups)
    portfolio = {
        "cases": cases, "unit": "L-eq", "currency": dataset.currency, "reference": None,
        "selected_policy": None, "policy_ranking": [], "products": list(groups),
        "excluded_products": sorted(set(grouped) - set(groups)),
        "reference_basis": "Headline figures use the combined case with the highest conventional modeled loss, or routine when combined cases lack support. Alternatives have no probability weights.",
        "method": [
            "Each paired replay uses the same last 30 days of analogue demand and the same product capacity and recorded raw allocation. When capacity is missing, the historical maximum observed output is a proxy. Missing raw allocation or conversion leaves that constraint unpriced and unmodeled.",
            "Spoilage rates use a random forest fitted to archived produced/spoiled pairs and observed operational conditions. Test scores use a chronological split before refit. Stress is clipped to each product's observed span when the signal varies. Product models without contrasting evidence retain their archived inputs.",
            "The priced subtotal uses the last supplied terms within the 30-day analogue. Sales = sold × sale_price_per_l. Production = produced × unit_cost. Disposition = (surplus + spoilage) × disposal_cost_per_l.",
            "Complete costs and verified savings are unavailable. Implementation costs and unprovided costs are unknown. Current dated stock recovery uses a separate ledger from projected cohorts.",
        ],
    }
    if not groups:
        return portfolio
    setup(dataset, groups)
    portfolio["rate_validation"] = {product: data["validation"] for product, data in groups.items()}
    base, alternatives = {}, {}
    for entry in cases:
        if entry["inputs"] is not None:
            key = entry["id"]
            rows = list(prepare(groups, entry["inputs"]))
            base[key] = replay(rows, "Conventional schedule", dataset.currency)
            alternatives[key] = {policy: replay(rows, policy, dataset.currency) for policy in POLICIES}
    priced = all(row["financial"]["priced_contribution"] is not None for rows in alternatives.values() for row in rows.values())
    portfolio["objective"] = ("Minimize maximum regret on priced contribution across supported cases." if priced else
                              "Minimize maximum regret on the sum of projected milk loss and unmet demand across supported cases.")
    portfolio["regret_unit"] = dataset.currency if priced else "L-eq"
    scores = {policy: {key: (row[policy]["financial"]["priced_contribution"] if priced else
                             -row[policy]["loss"] - row[policy]["balance"]["unmet"]) for key, row in alternatives.items()}
              for policy in POLICIES}
    selected, ranking = select_policy(scores)
    losses = {key: row["loss"] for key, row in base.items()}
    selected_losses = {key: row[selected]["loss"] for key, row in alternatives.items()}
    reference = choose_reference(cases, losses)

    for entry in cases:
        key = entry["id"]
        if key not in base:
            continue
        old, new = base[key], alternatives[key][selected]
        old_cost, new_cost = (row["financial"]["priced_operating_cost"] for row in (old, new))
        old_margin, new_margin = (row["financial"]["priced_contribution"] for row in (old, new))
        entry.update({
            "baseline": {field: old[field] for field in ("balance", "financial", "loss", "exposure", "financial_inputs")},
            "assisted": {field: new[field] for field in ("balance", "financial", "loss", "exposure", "financial_inputs")},
            "cost_savings": None if old_cost is None or new_cost is None else round(old_cost - new_cost, 2),
            "contribution_change": None if old_margin is None or new_margin is None else round(new_margin - old_margin, 2),
            "interaction": {"baseline": interaction(entry, losses), "assisted": interaction(entry, selected_losses)},
            "daily_plan": new["daily_plan"],
            "policy_outcomes": [{"policy": policy, "loss": trial["loss"], "unmet": trial["balance"]["unmet"],
                                 "implementation": None, "cost": trial["financial"]["priced_operating_cost"],
                                 "contribution": trial["financial"]["priced_contribution"]}
                                for policy, trial in alternatives[key].items()],
        })
    portfolio.update(reference=reference, selected_policy=selected, policy_ranking=ranking,
                     ledger={"conventional": base[reference]["ledger"], "assisted": alternatives[reference][selected]["ledger"]})
    return portfolio
