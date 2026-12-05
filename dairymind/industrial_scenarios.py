"""Detect archived signals, replay the supported alternatives and select one response policy."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median

from .industrial_plan import INTERVENTIONS, PLANNING, recovery_matches, replay_inputs, simulate
from .scenario_analysis import case, choose_reference, combine, demand_changes, interaction, percentile, select_policy


def detect(dataset):
    operations = dataset.tables["operations"]
    deliveries = dataset.tables["daily_supply"]
    events = dataset.tables["equipment_events"]
    temperatures = dataset.tables["temperatures"]
    declared = dataset.scenarios
    daily = [{"demand": sum(row["demand_kg"] for row in dataset.operations[day])} for day in dataset.days]
    drops = [value for value in demand_changes(daily, "demand") if value < 0]
    ambient_peaks = [max(row["temperature_c"] for row in dataset.temperatures[day] if row["asset_id"] == "OUTSIDE")
                     for day in dataset.days]
    upper_heat = percentile(ambient_peaks, .95)
    positive_surplus = [row for row in operations if row["surplus_kg"] > 0]
    overrun = [100 * (row["produced_kg"] / row["demand_kg"] - 1) for row in operations
               if 0 < row["demand_kg"] < row["produced_kg"]]
    site_raw = [sum(row["delivered_raw_milk_l"] for row in dataset.supply[day]) for day in dataset.days]
    actual_short = sum(sum(row["raw_milk_used_l"] for row in dataset.operations[day]) > volume
                       for day, volume in zip(dataset.days, site_raw, strict=True))
    supplier_shortfalls = Counter(row["supplier_id"] for row in deliveries
                                  if row["available_raw_milk_l"] > row["delivered_raw_milk_l"])
    supplier = min(dataset.suppliers, key=lambda key: (-supplier_shortfalls[key], key))
    gaps = [100 * (1 - row["delivered_raw_milk_l"] / row["available_raw_milk_l"])
            for row in deliveries if row["supplier_id"] == supplier and row["available_raw_milk_l"] > row["delivered_raw_milk_l"]]
    shorts = percentile(gaps, .9) if gaps else 0.
    increase = percentile(overrun, .5) if overrun else 0.
    result = {}

    def add(entry):
        result[entry["id"]] = entry

    add(case("routine", "Routine operations", "Replay the last 30 archived driver days with no added shocks.", {},
             observed=len(dataset.days), evidence="Validated operating days.", sources=("operations.csv", "daily_supply.csv", "daily_costs.csv")))
    demand_shock = declared["demand_drop"]["demand_change_pct"]
    add(case("demand_drop", "Demand drop",
             f"Apply the documented {demand_shock:+g}% change to forecast and analogue demand on every replay day.",
             {"demand_change_pct": demand_shock}, observed=len(drops),
             evidence="Days with demand below their preceding 28-day median.", sources=("operations.csv", "scenarios.json")))
    outage = declared["power_failure"]["power_outage_hours"]
    add(case("power_failure", "Power failure",
             f"Apply the documented {outage:g}-hour interruption on every replay day. The loss model uses a daily outage flag and cannot isolate the effect per hour.",
             {"power_outage_hours": outage},
             observed=sum(row["event_type"] == "power_interruption" for row in events),
             evidence="Recorded site interruptions.", sources=("equipment_events.csv", "scenarios.json")))

    compound_inputs = declared["compound_crisis"]
    for key, label, setting, kind, asset_type in (
        ("refrigeration_failure", "Refrigeration failure", "failed_asset", "refrigeration_failure", "cold_room"),
        ("truck_temperature", "Truck temperature problem", "truck_failure", "truck_cooling_failure", "truck"),
    ):
        asset = compound_inputs[setting]
        count = sum(row["event_type"] == kind and row["asset_id"] == asset for row in events)
        excursions = sum(row["temperature_c"] > limit for row in temperatures
                         if dataset.assets[row["asset_id"]]["asset_type"] == asset_type
                         and (limit := dataset.assets[row["asset_id"]]["temperature_limit_c"]) is not None)
        add(case(key, label, f"Stress batches assigned to {asset} on every replay day using the recorded fault indicator.",
                 {setting: asset}, observed=count, evidence=f"Recorded faults on {asset}. {excursions:,} samples of this asset type exceeded supplied limits.",
                 sources=("temperatures.csv", "equipment_events.csv", "scenarios.json")))

    heat = compound_inputs["outside_c"]
    add(case("outside_heat", "Extreme outside temperatures",
             f"Use the documented {heat:g} °C outside daily peak throughout the replay.",
             {"outside_c": heat}, observed=sum(value >= upper_heat for value in ambient_peaks),
             evidence=f"Days at or above the historical 95th percentile of {upper_heat:.1f} °C.",
             sources=("temperatures.csv", "scenarios.json")))
    severe_supply = compound_inputs["supplier_capacity_reduction_pct"]
    add(case("raw_milk_shortage", "Raw milk shortage",
             f"Replay the documented {severe_supply:g}% cut to site raw milk deliveries as an independent stress.",
             {"supplier_capacity_reduction_pct": severe_supply},
             observed=actual_short, evidence="Days with recorded production use greater than delivered volume.",
             sources=("scenarios.json", "daily_supply.csv", "operations.csv")))
    add(case("overproduction", "Overproduction",
             f"Raise conventional planned orders by {increase:.1f}%, the median positive historical production overrun relative to demand. Both policies share the same resource limits.",
             {"production_increase_pct": increase} if overrun else None, observed=len(overrun),
             evidence=f"Product-days where production exceeded demand. {len(positive_surplus):,} product-days recorded closing surplus.",
             sources=("operations.csv",)))
    expired = sum(row["closing_surplus_kg"] > 0 and row["expiry_date"] <= row["production_date"]
                  for row in dataset.batches.values())
    add(case("inventory_expiration", "Inventory expiration",
             "Flag end-of-day surplus whose catalog expiry would fall inside the replay horizon if still unresolved. This subset remains part of closing surplus and has no additional loss charge.",
             {"expiry_review": True}, observed=expired,
             evidence="Positive closing cohorts already expired on their production date. The archive cannot observe later expiry.",
             sources=("products.csv", "batches.csv", "README.md")))
    add(case("supply_disruption", "Supply chain disruption",
             f"Reduce only {supplier} deliveries by {shorts:.1f}%, the 90th percentile of its positive availability-to-delivery gaps.",
             {"supplier_id": supplier, "supplier_disruption_pct": shorts} if gaps else None, observed=supplier_shortfalls[supplier],
             evidence=f"Days where {supplier} delivered below recorded availability. The reason for the gap is unrecorded.",
             sources=("daily_supply.csv", "suppliers.csv")))

    add(combine("compound_crisis", "Compound crisis", result,
                ("outside_heat", "refrigeration_failure", "truck_temperature", "raw_milk_shortage")))
    add(combine("combined_thermal_power", "Combined heat, refrigeration and power risks", result,
                ("outside_heat", "refrigeration_failure", "power_failure")))
    add(combine("combined_demand_inventory", "Combined demand, production and expiration risks", result,
                ("demand_drop", "overproduction", "inventory_expiration")))
    add(combine("combined_demand_delivery", "Combined demand and delivery risks", result,
                ("demand_drop", "supply_disruption")))
    return list(result.values())


def summarize(trial):
    financial = trial["financial"]
    product_totals = defaultdict(lambda: defaultdict(float))
    for row in trial["batches"]:
        product = product_totals[row["product_id"]]
        for field in ("produced_kg", "sold_kg", "surplus_kg", "spoiled_kg"):
            product[field] += row[field]
        product.update(sale_price=row["sale_price"], cost_per_kg=row["cost_per_kg"])
    return {"balance": trial["balance"], "financial": financial,
            "financial_inputs": {"products": dict(product_totals), "disposition": [
                {"analogue": day["analogue"], "surplus_kg": day["surplus_kg"], "spoiled_kg": day["spoiled_kg"],
                 "tariff": day["disposal_tariff"]} for day in trial["daily"]
            ]},
            "loss": milk_loss(trial),
            "exposure": round(sum((row["surplus_kg"] + row["spoiled_kg"]) * row["cost_per_kg"]
                                  for row in trial["batches"]), 2)}


def evaluate(dataset, forecast, cases):
    inputs = replay_inputs(dataset, forecast)
    replays = {entry["id"]: simulate(dataset, forecast, entry["inputs"], inputs=inputs, trials=True)
               for entry in cases if entry["inputs"] is not None}
    available = tuple(kind for kind in INTERVENTIONS if any(
        any(option["key"] == kind and option["cost_qar"] is not None for option in replay["implementation"])
        for replay in replays.values()
    ))
    policies = [frozenset(combination) for count in range(len(available) + 1)
                for combination in combinations(available, count)]
    names = {policy: PLANNING + "".join(" + " + INTERVENTIONS[kind][2] for kind in available if kind in policy)
             for policy in policies}

    def applies(case_id, policy):
        priced = {option["key"] for option in replays[case_id]["implementation"] if option["cost_qar"] is not None}
        return replays[case_id]["trials"][policy & priced]

    chosen, ranking = select_policy({names[policy]: {
        key: applies(key, policy)["financial"]["contribution"] for key in replays
    } for policy in policies})
    policy = next(policy for policy, name in names.items() if name == chosen)
    baseline_loss, assisted_loss = {}, {}
    for key, replay in replays.items():
        baseline_loss[key] = milk_loss(replay["baseline"])
        assisted_loss[key] = milk_loss(applies(key, policy))
    reference = choose_reference(cases, baseline_loss)
    projections = []
    reference_recovery = None
    for entry in cases:
        key = entry["id"]
        if key not in replays:
            projections.append(entry)
            continue
        replay, assisted = replays[key], applies(key, policy)
        base, new = summarize(replay["baseline"]), summarize(assisted)
        recovery = recovery_matches(dataset, assisted["batches"])
        if key == reference:
            reference_recovery = recovery
        daily_plan = defaultdict(lambda: defaultdict(float))
        for item in assisted["plan"]:
            for field in ("demand_kg", "required_kg", "planned_kg"):
                daily_plan[item["day"]][field] += item[field]
        projections.append({**entry, "baseline": base, "assisted": new, "selected_services": assisted["services"],
                            "priced_service_inputs": replay["implementation"],
                            "policy_outcomes": [policy_outcome(names[option], applies(key, option)) for option in policies],
                            "cost_savings": round(base["financial"]["total_cost"] - new["financial"]["total_cost"], 2),
                            "contribution_change": round(new["financial"]["contribution"] - base["financial"]["contribution"], 2),
                            "interaction": {"baseline": interaction(entry, baseline_loss), "assisted": interaction(entry, assisted_loss)},
                            "daily_plan": [{"day": day, **{field: round(value, 3) for field, value in amounts.items()}}
                                           for day, amounts in daily_plan.items()],
                            "recovery": {"quantity": recovery["totals"]["quantity_kg"],
                                         "candidate_ids": sorted({row["customer_id"] for row in recovery["lines"]}),
                                         "remaining_spoiled": recovery["remaining_spoiled_kg"]}})
    primary = replays[reference]
    primary["assisted"] = applies(reference, policy)
    primary["assisted"] = {**primary["assisted"], "name": chosen}
    del primary["trials"]
    portfolio = {
        "cases": projections, "reference": reference, "selected_policy": chosen, "policy_ranking": ranking,
        "objective": "Minimize the largest contribution regret relative to the best eligible policy in each case. Ties use mean regret and then the simpler policy. Repair services trigger only for priced scenario faults.",
        "reference_basis": "Headline figures use the combined case with the highest conventional modeled milk loss. Each case keeps its own paired control. Case results are alternatives without probability weights.",
        "unit": "kg", "currency": "QAR",
    }
    return primary, portfolio, reference_recovery


def milk_loss(trial):
    balance = trial["balance"]
    return round(balance["surplus_kg"] + balance["spoiled_kg"], 3)


def policy_outcome(name, trial):
    money = trial["financial"]
    return {"policy": name, "loss": milk_loss(trial), "unmet": trial["balance"]["unmet_kg"],
            "implementation": money["implementation"], "cost": money["total_cost"], "contribution": money["contribution"]}
