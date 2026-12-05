
"""Paired cohort replay, bounded interventions, customer matching and financial audit."""
import itertools
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from scipy.optimize import linprog

from .industrial360 import group
from .industrial_forecast import HORIZON, fit_risk, risk_vector
from .simulation import RuleError

BASELINE = "Conventional schedule"
PLANNING = "Demand-aligned planning"
INTERVENTIONS = {
    "room": ("failed_asset", "refrigeration_failure", "Refrigeration service"),
    "truck": ("truck_failure", "truck_cooling_failure", "Truck cooling service"),
    "power": ("power_outage_hours", "power_interruption", "Power restoration service"),
}
CALCULATIONS = [
    {"line": "Normal sales revenue", "formula": "Sold kg × product sale price", "sources": "products.csv and simulated sold quantity"},
    {"line": "Production cost", "formula": "Produced kg × catalog production cost", "sources": "products.csv. Treated as inclusive of raw milk to avoid duplicate procurement charges."},
    {"line": "Electricity", "formula": "Analogue kWh × tariff", "sources": "daily_costs.csv. Same consumption for both policies."},
    {"line": "Routine transport and maintenance", "formula": "Recorded analogue transport and maintenance line items", "sources": "daily_costs.csv. Event repairs are not booked a second time."},
    {"line": "Disposition provision", "formula": "Remaining surplus and spoiled kg × disposal tariff", "sources": "daily_costs.csv. Provision at cohort close; QA holds remain unresolved."},
    {"line": "Priced implementation", "formula": "One historical median repair proxy per selected additional service", "sources": "equipment_events.csv, matching event type and asset. Planning labor, software and capex are unpriced."},
    {"line": "Conditional recovery", "formula": "Matched kg × price less incremental transport and processing; residual disposal only", "sources": "customers.csv and daily_costs.csv. Fictional customers; conditional qualification."},
    {"line": "Scenario savings", "formula": "Conventional total cost minus AI total cost", "sources": "Paired replay of the same demand, supply, costs and exogenous stress. No separate avoided-loss cost line."},
    {"line": "Contribution change", "formula": "AI revenue minus cost, less conventional revenue minus cost", "sources": "Includes changes in sales as distinct from cost savings."},
]

def priced_services(dataset, scenario):
    options = []
    for key, (param, kind, title) in INTERVENTIONS.items():
        value = scenario.get(param)
        if not value:
            continue
        asset = value if key != "power" else next(iter(sorted(dataset.factories)))
        observed = [row["repair_cost_qar"] for row in dataset.tables["equipment_events"]
                    if row["event_type"] == kind and row["asset_id"] == asset]
        options.append({"key": key, "name": title, "asset": asset, "cost_qar": median(observed) if observed else None,
                        "observations": len(observed), "source": "equipment_events.csv", "event": kind})
    return options

def environments(dataset, analogues, scenario, repairs=()):
    result = {}
    for recorded_day in analogues:
        for row in dataset.operations[recorded_day]:
            environment = dataset.environment(row, scenario.get("outside_c"))
            for kind, (setting, _event, _title) in INTERVENTIONS.items():
                target = scenario.get(setting)
                if target and kind not in repairs and (kind == "power" or environment[kind + "_id"] == target):
                    environment[kind] = 1
            result[recorded_day, row["product_id"]] = environment
    return result

def rates_for(models, keys, analogues, environments_by_key):
    return {
        product: [max(0., min(.98, float(value))) for value in models[product].predict([
            risk_vector(environments_by_key[day, product]) for day in analogues
        ])]
        for product in keys
    }

def optimise(requested, yields, raw, capacities, total_capacity, products, tariff):
    keys = list(products)
    limits = [min(capacities[key], requested[key] / yields[key]) if yields[key] > 0 else 0. for key in keys]
    terms = [products[key]["sale_price_qar_per_kg"] * yields[key] - products[key]["production_cost_qar_per_kg"] - tariff * (1 - yields[key])
             for key in keys]
    result = linprog([-term for term in terms],
                     A_ub=[[products[key]["raw_milk_l_per_kg"] for key in keys], [1.] * len(keys)],
                     b_ub=[raw, total_capacity], bounds=list(zip([0.] * len(keys), limits)), method="highs")
    if not result.success:
        raise RuleError("Dataset 360 production allocation did not converge.")
    return dict(zip(keys, (max(0., float(value)) for value in result.x)))

def financial_lines(days, implementation, recovery=None):
    recovery = recovery or {}
    fields = ("sales", "production", "electricity", "routine_transport", "maintenance", "disposal")
    lines = {field: math.fsum(row[field] for row in days) for field in fields}
    lines.update(implementation=implementation, customer_revenue=recovery.get("revenue", 0.),
                 route_transport=recovery.get("transport", 0.), route_processing=recovery.get("processing", 0.))
    lines["disposal"] -= recovery.get("disposal_released", 0.)
    lines["revenue"] = lines["sales"] + lines["customer_revenue"]
    lines["total_cost"] = math.fsum(lines[key] for key in ("production", "electricity", "routine_transport", "maintenance",
                                                          "disposal", "implementation", "route_transport", "route_processing"))
    lines["contribution"] = lines["revenue"] - lines["total_cost"]
    return {field: round(value, 2) for field, value in lines.items()}

def replay_inputs(dataset, forecast):
    keys = list(dataset.products)
    final = date.fromisoformat(dataset.last)
    analogues = dataset.days[-HORIZON:]
    projection_dates = [(final + timedelta(days=step + 1)).isoformat() for step in range(HORIZON)]
    capacities = {key: max(row["produced_kg"] for row in dataset.tables["operations"] if row["product_id"] == key) for key in keys}
    total_capacity = max(math.fsum(row["produced_kg"] for row in batch) for batch in dataset.operations.values())
    demand_forecast = {key: [row["estimate"] for row in forecast["targets"]["demand_kg"]["products"][key]["daily"]] for key in keys}
    weekday_plan = defaultdict(list)
    for historical in dataset.days[-56:]:
        for row in dataset.operations[historical]:
            weekday_plan[row["product_id"], date.fromisoformat(historical).weekday()].append(row["produced_kg"])
    weekday_plan = {key: median(values) for key, values in weekday_plan.items()}
    products = dataset.products
    risk = fit_risk(dataset)
    # Planning uses only scenario inputs and trailing medians; the replay has the same archived driver path for every policy.
    typical = {}
    for key in keys:
        observed = [dataset.environment(row) for day in dataset.days[-30:] for row in dataset.operations[day] if row["product_id"] == key]
        typical[key] = {name: median(item[name] for item in observed) for name in ("ambient", "room", "truck", "power")}
        for asset_key in ("room_id", "truck_id"):
            typical[key][asset_key] = Counter(item[asset_key] for item in observed).most_common(1)[0][0]
    return keys, analogues, projection_dates, capacities, total_capacity, demand_forecast, weekday_plan, risk, typical

def simulate(dataset, forecast, scenario, *, inputs=None, trials=False):
    keys, analogues, projection_dates, capacities, total_capacity, demand_forecast, weekday_plan, risk, typical = (
        inputs if inputs is not None else replay_inputs(dataset, forecast)
    )
    scenario_demand = 1 + scenario.get("demand_change_pct", 0) / 100
    scenario_supply = 1 - scenario.get("supplier_capacity_reduction_pct", 0) / 100
    products, costs = dataset.products, dataset.costs
    supply = {day: math.fsum(row["delivered_raw_milk_l"] * (
        1 - scenario.get("supplier_disruption_pct", 0) / 100 if row["supplier_id"] == scenario.get("supplier_id") else 1
    ) for row in dataset.supply[day]) * scenario_supply for day in analogues}
    expected_supply = median(supply.values())
    services = priced_services(dataset, scenario)
    permitted = [service for service in services if service["cost_qar"] is not None]

    def trial(name, service_set, conventional=False):
        chosen = {service["key"] for service in service_set}
        implementation = math.fsum(service["cost_qar"] for service in service_set)
        actual_env = environments(dataset, analogues, scenario, chosen)
        risk_rates = rates_for(risk, keys, analogues, actual_env)
        planned_rates = {}
        for key, reference in typical.items():
            env = dict(reference, ambient=scenario.get("outside_c", reference["ambient"]))
            for kind, (setting, _event, _label) in INTERVENTIONS.items():
                value = scenario.get(setting)
                if value and kind not in chosen and (kind == "power" or env[kind + "_id"] == value):
                    env[kind] = 1
            planned_rates[key] = max(0., min(.98, float(risk[key].predict([risk_vector(env)])[0])))
        days, plan, physical = [], [], []
        for idx, (future, analogue) in enumerate(zip(projection_dates, analogues, strict=True)):
            price = costs[analogue]
            raw = supply[analogue]
            expected = {key: demand_forecast[key][idx] * scenario_demand for key in keys}
            if conventional:
                orders = {key: min(capacities[key], weekday_plan[key, date.fromisoformat(future).weekday()]
                                   * (1 + scenario.get("production_increase_pct", 0) / 100)) for key in keys}
            else:
                orders = optimise(expected, {key: 1 - rate for key, rate in planned_rates.items()},
                                  expected_supply, capacities, total_capacity, products, price["disposal_qar_per_kg"])
            # Reduce all policy orders proportionally if the common realized resource cap binds.
            planned_raw = math.fsum(orders[key] * products[key]["raw_milk_l_per_kg"] for key in keys)
            scheduled = math.fsum(orders.values())
            scale = min(1., raw / planned_raw if planned_raw else 1., total_capacity / scheduled if scheduled else 1.)
            totals = defaultdict(float)
            for item in dataset.operations[analogue]:
                key = item["product_id"]
                actual_demand = item["demand_kg"] * scenario_demand
                made = orders[key] * scale
                reject = made * risk_rates[key][idx]
                sold = min(actual_demand, made - reject)
                surplus = max(0., made - reject - sold)
                row = {"day": future, "analogue": analogue, "product_id": key, "demand_kg": actual_demand, "produced_kg": made,
                       "sold_kg": sold, "surplus_kg": surplus, "spoiled_kg": reject, "unmet_kg": actual_demand - sold,
                       "raw_l": made * products[key]["raw_milk_l_per_kg"], "disposal_tariff": price["disposal_qar_per_kg"],
                       "sale_price": products[key]["sale_price_qar_per_kg"], "cost_per_kg": products[key]["production_cost_qar_per_kg"]}
                row["expiry_exposure_kg"] = surplus if scenario.get("expiry_review") and (
                    date.fromisoformat(future) + timedelta(days=products[key]["shelf_life_days"])
                    <= date.fromisoformat(projection_dates[-1])
                ) else 0.
                physical.append(row)
                for field in ("demand_kg", "produced_kg", "sold_kg", "surplus_kg", "spoiled_kg", "unmet_kg", "raw_l", "expiry_exposure_kg"):
                    totals[field] += row[field]
                totals["sales"] += sold * products[key]["sale_price_qar_per_kg"]
                totals["production"] += made * products[key]["production_cost_qar_per_kg"]
                totals["disposal"] += (surplus + reject) * price["disposal_qar_per_kg"]
                plan.append({"day": future, "product_id": key, "demand_kg": expected[key], "modeled_spoilage_rate": planned_rates[key],
                             "required_kg": expected[key] / (1 - planned_rates[key]), "planned_kg": orders[key],
                             "simulated_produced_kg": made, "raw_l": orders[key] * products[key]["raw_milk_l_per_kg"]})
            days.append({"day": future, "analogue": analogue, "raw_available_l": raw, "disposal_tariff": price["disposal_qar_per_kg"],
                         "electricity": price["electricity_kwh"] * price["electricity_qar_per_kwh"],
                         "routine_transport": price["transport_qar"], "maintenance": price["maintenance_qar"], **totals})
        balance = {key: round(math.fsum(day[key] for day in days), 3) for key in (
            "demand_kg", "produced_kg", "sold_kg", "surplus_kg", "spoiled_kg", "unmet_kg", "raw_l", "expiry_exposure_kg")}
        return {"name": name, "services": [service["key"] for service in service_set], "financial": financial_lines(days, implementation),
                "balance": balance, "daily": days, "batches": physical, "plan": plan}

    baseline = trial(BASELINE, (), conventional=True)
    alternatives = [trial(PLANNING + (" + " + " + ".join(value["name"] for value in pair) if pair else ""), pair)
                    for count in range(len(permitted) + 1) for pair in itertools.combinations(permitted, count)]
    best = max(alternatives, key=lambda trial: trial["financial"]["contribution"])
    result = {
        "baseline": baseline, "assisted": best, "alternatives": [{key: trial[key] for key in ("name", "services", "financial", "balance")} for trial in alternatives],
        "implementation": services, "capacity": {"product_kg": capacities, "total_kg": total_capacity, "expected_raw_l": expected_supply},
        "analogue_from": analogues[0], "analogue_through": analogues[-1],
        "scenario": scenario, "model_basis": "Spoilage is simulated with a historical Random Forest fitted to produced-cohort loss rates and ambient, room, truck and site power indicators. The paired replay shares archived demand, raw delivery and operating costs. A priced repair removes only the added scenario fault, and its modeled change is an assumption rather than a measured treatment effect.",
        "planning_basis": "Conventional uses weekday median production over the previous 56 historical days. The AI allocates against 30-day demand with estimated yield and historical capacity proxies. Unexpected raw constraints reduce both policies' schedules proportionally.",
    }
    if trials:
        result["trials"] = {frozenset(trial["services"]): trial for trial in alternatives}
    return result

def recovery_matches(dataset, batches):
    """Allocate conditional, class-compatible routes without releasing held material."""
    customers = dataset.tables["customers"]
    remaining = {(row["day"], row["product_id"]): row["spoiled_kg"] for row in batches}
    lines = []
    for day, daily in group(batches, "day").items():
        disposed_unit = daily[0]["disposal_tariff"]
        candidates = [
            customer for customer in customers if customer["accepted_class"] == "spoiled"
            and customer["industry"] in {"biogas", "licensed_treatment"}
            and customer["price_qar_per_kg"] + disposed_unit > customer["transport_qar_per_kg"] + customer["processing_qar_per_kg"]
        ]
        candidates.sort(key=lambda item: (-(item["price_qar_per_kg"] - item["transport_qar_per_kg"] - item["processing_qar_per_kg"]), item["customer_id"]))
        for customer in candidates:
            capacity = customer["daily_capacity_kg"]
            for row in daily:
                key = day, row["product_id"]
                qty = min(capacity, remaining[key])
                if qty <= 0:
                    continue
                remaining[key] -= qty
                capacity -= qty
                revenue = qty * customer["price_qar_per_kg"]
                transport = qty * customer["transport_qar_per_kg"]
                processing = qty * customer["processing_qar_per_kg"]
                lines.append({
                    "day": day, "product_id": row["product_id"], "customer_id": customer["customer_id"],
                    "industry": customer["industry"], "accepted_class": "spoiled", "quantity_kg": qty,
                    "revenue": revenue, "transport": transport, "processing": processing,
                    "disposal_released": qty * disposed_unit,
                    "price_qar_per_kg": customer["price_qar_per_kg"], "transport_qar_per_kg": customer["transport_qar_per_kg"],
                    "processing_qar_per_kg": customer["processing_qar_per_kg"], "disposal_qar_per_kg": disposed_unit,
                    "conditional": True, "qualification": "Pending industrial qualification and material characterization", "verified_real_buyer": False,
                })
    totals = {field: math.fsum(row[field] for row in lines) for field in (
        "quantity_kg", "revenue", "transport", "processing", "disposal_released")}
    totals["net_incremental"] = totals["revenue"] - totals["transport"] - totals["processing"] + totals["disposal_released"]
    return {"lines": lines, "totals": totals, "customers": customers, "unreleased_surplus_kg": math.fsum(row["surplus_kg"] for row in batches),
            "remaining_spoiled_kg": math.fsum(remaining.values()), "actual_transactions": 0,
            "policy": "Only projected spoilage enters conditional nonfood matching. Unresolved surplus has no allocation. Simulation approval never verifies a customer, releases product or executes a transaction."}

def financial_report(run_data, decision):
    benchmark = run_data["benchmark"]
    portfolio = benchmark.get("portfolio")
    baseline, assisted = benchmark["baseline"], benchmark["assisted"]
    routes = run_data["recovery"]
    base_money, ai_money = baseline["financial"], assisted["financial"]
    allocation = decision.get("answer") == "approve" and bool(routes["lines"])
    conditional = financial_lines(assisted["daily"], ai_money["implementation"], routes["totals"]) if allocation else None
    result = conditional or ai_money
    return {
        "source": "industrial360", "currency": "QAR", "unit": "kg", "fingerprint": run_data["dataset"]["fingerprint"],
        "scenario": portfolio["reference"] if portfolio else run_data["dataset"]["scenario"],
        "portfolio": portfolio, "conventional": base_money, "ai_prevention_only": ai_money,
        "ai_with_approved_conditional_recovery": conditional, "approved_plan": decision,
        "expected_cost_savings": round(base_money["total_cost"] - result["total_cost"], 2),
        "expected_contribution_change": round(result["contribution"] - base_money["contribution"], 2),
        "forecast_exposure": run_data["prediction"]["exposure"]["range"],
        "baseline_balance": baseline["balance"], "assisted_balance": assisted["balance"],
        "remaining": {"surplus_kg": round(routes["unreleased_surplus_kg"], 3),
                      "spoiled_kg": round(routes["remaining_spoiled_kg"], 3) if allocation else assisted["balance"]["spoiled_kg"]},
        "evaluation": benchmark["evaluation"], "calculation_trace": CALCULATIONS,
        "sources": run_data["dataset"]["source_files"],
        "ledger": {"conventional": baseline["daily"], "ai_assisted": assisted["daily"],
                   "conventional_cohorts": baseline["batches"], "ai_assisted_cohorts": assisted["batches"],
                   "conditional_routes": routes["lines"] if allocation else []},
        "verified_savings": None, "actual_transactions": 0,
    }
