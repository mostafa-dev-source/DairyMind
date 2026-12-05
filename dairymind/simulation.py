
"""Hourly events for the software factory. No device interfaces exist here."""
import math
import random
from copy import deepcopy
from datetime import datetime, timedelta

from scipy.optimize import linprog

from .dataset import seasonal_event, stable_seed
from .domain import COMPANIES, FINISHED, PRODUCTS, SUPPLIERS, ZONES, Scenario, bounded, risk_band, timestamp
from .external import weather_input

CHILLED = {"cold", "tanks"}
METRICS = (
    "energy_kwh", "energy_cost", "cooling_kwh", "process_kwh", "production_cost", "waste_raw_equivalent", "temperature_risk_hours",
    "degree_hours", "product_risk_unit_hours", "demand", "sold", "recovery_revenue",
    "trade_cost", "trade_revenue", "sales_revenue", "response_hours",
)

class RuleError(Exception):
    """An operation that cannot be performed in the current factory state."""

def new_state(company):
    state = {
        "company": company, "hour": 0, "revision": 0, "scenario": Scenario().model_dump(),
        "running": False, "speed": 1, "emergency": False, "mode": "automatic", "manual": {},
        "zones": {key: {"temperature": value["target"] + .4, "health": 1., "power": 0., "duty": 0., "sensor": True}
                  for key, value in ZONES.items()},
        "batches": [], "sequence": 0, "production": {}, "decisions": [], "agent_runs": [],
        "timeline": [], "metrics": dict.fromkeys(METRICS, 0.),
        "last_demand": {}, "previous_demand": {}, "day_produced": 0, "day_shipped": 0, "day_raw_used": 0,
        "news": None, "weather": None, "use_weather": False, "surplus_granted": 0,
        "events": [], "finance_cents": 0, "hold_until": None,
    }
    info = COMPANIES[company]
    add_batch(state, "raw", round(info["supply"] * .51), age=6)
    for product, fraction in zip(FINISHED, (.12, .055, .014)):
        add_batch(state, product, round(info["capacity"] * fraction), age=26)
    if company == "safa":
        add_batch(state, "raw", 10000, age=14, batch_id="safa-shared-raw")
    return state

def event(state, kind, detail):
    state["events"] = (state["events"] + [{"hour": state["hour"], "type": kind, "detail": detail}])[-48:]

def add_batch(state, product, quantity, *, age=0, batch_id=None, template=None):
    quantity = int(quantity)
    if quantity <= 0:
        return None
    state["sequence"] += 1
    hour = state["hour"]
    data = {
        "id": batch_id or f"{state['company']}-{state['sequence']:04d}", "company": state["company"],
        "product": product, "quantity": quantity, "produced": hour - age,
        "expires": hour - age + PRODUCTS[product]["shelf"] * 24,
        "zone": "tanks" if product == "raw" else "cold", "inspection": "released",
        "exposure": 0., "peak_c": 3.4, "temperature_history": [],
        "documentation": "Simulated QA release record",
    }
    if template:
        for key in ("produced", "expires", "inspection", "exposure", "peak_c", "documentation"):
            data[key] = template[key]
        data["temperature_history"] = deepcopy(template["temperature_history"])
    state["batches"].append(data)
    return data

def eligible(batch, hour, transit=0):
    return (batch["quantity"] > 0 and batch["inspection"] == "released" and batch["exposure"] < 2
            and batch["expires"] - hour > transit and bool(batch["documentation"]))

def available_batch(state, batch, transit=0):
    zone = state["zones"][batch["zone"]]
    return (zone["sensor"] and zone["temperature"] <= PRODUCTS[batch["product"]]["risk_c"]
            and eligible(batch, state["hour"], transit))

def inventory(state, product=None, *, available=False):
    return sum(batch["quantity"] for batch in state["batches"]
               if (product is None or batch["product"] == product) and (not available or available_batch(state, batch)))

def take_fefo(state, product, quantity):
    removed = 0
    ordered = sorted(state["batches"], key=lambda batch: (batch["expires"], batch["id"]))
    for batch in ordered:
        if batch["product"] == product and available_batch(state, batch):
            used = min(batch["quantity"], quantity - removed)
            batch["quantity"] -= used
            removed += used
            if removed == quantity:
                break
    return removed

def apply_scenario(state, scenario):
    state["scenario"] = scenario.model_dump()
    state["use_weather"] = False
    for d in state["decisions"]:
        if d["status"] in {"pending", "scheduled", "active"}:
            d["status"] = "superseded"
    state["production"].clear()
    added = min(max(0, scenario.surplus - state["surplus_granted"]), COMPANIES[state["company"]]["storage"] - inventory(state))
    if added > 0:
        add_batch(state, "raw", added, age=19)
        state["surplus_granted"] += added
    event(state, "scenario", scenario.preset)

def load(spec, temperature, ambient, working, door):
    return spec["leak"] * max(0, ambient - temperature) + spec["heat"] * working + spec["leak"] * 7 * door

def efficiency(zone, equipment, scenario):
    factor = scenario.efficiency if zone in CHILLED else 1.
    return bounded(factor * equipment["health"], .15, 1.)

def safe_command(zone, duty, state):
    if zone not in ZONES or not math.isfinite(duty) or not 0 <= duty <= 1:
        raise RuleError("Cooling duty must be finite and between zero and one for a known zone.")
    equipment = state["zones"][zone]
    if state["emergency"]:
        raise RuleError("The simulation emergency stop is active.")
    if not equipment["sensor"]:
        raise RuleError("A missing temperature measurement blocks operator and predictive commands.")
    if equipment["temperature"] < ZONES[zone]["target"] - 1.3 and duty > .15:
        raise RuleError("Cooling blocked by the independent low-temperature limit.")
    if zone in CHILLED and equipment["temperature"] > ZONES[zone]["limit"] and duty < .8:
        raise RuleError("Chilled product risk requires at least 80% simulated cooling.")
    return duty

def cooling_duty(zone, state, scenario, ambient, future, working, door, strategy):
    spec, equipment = ZONES[zone], state["zones"][zone]
    temperature = equipment["temperature"]
    eff = efficiency(zone, equipment, scenario)
    if not equipment["sensor"]:
        return .8 if zone in CHILLED else .5
    elif state["mode"] == "manual" and zone in state["manual"]:
        duty = state["manual"][zone]
    elif strategy == "conventional":
        if temperature >= spec["target"] + .8:
            duty = 1.
        elif temperature <= spec["target"] - .55:
            duty = 0.
        else:
            duty = equipment["duty"]
    else:
        target = spec["target"] - (.55 if max(future[:4]) - ambient >= 4 else 0)
        load_now = load(spec, temperature, ambient, working, door)
        feedforward = load(spec, temperature, (ambient * 2 + max(future[:3])) / 3, working, door)
        duty = bounded((.6 * load_now + .4 * feedforward + .66 * spec["mass"] * (temperature - target)) / (spec["cool"] * eff), 0, 1)
    try:
        return safe_command(zone, duty, state)
    except RuleError:
        return .12 if temperature < spec["target"] - 1.3 else 1.

def thermal_step(temperatures, state, scenario, ambient, future, working, door, strategy):
    results = {}
    for zone, spec in ZONES.items():
        equipment = temperatures[zone]
        current = equipment["temperature"]
        mass = spec["mass"]
        if zone in CHILLED:
            mass += .0011 * sum(batch["quantity"] for batch in state["batches"] if batch["zone"] == zone)
        eff = efficiency(zone, equipment, scenario)
        duty = cooling_duty(zone, state, scenario, ambient, future, working, door, strategy)
        delivered = spec["cool"] * duty * eff
        energy = (spec["cool"] * duty) / (spec["cop"] * (.75 + .25 * eff)) + .6
        delta = (load(spec, current, ambient, working, door) - delivered) / mass
        # Capacity is applied through a compressor low-temperature cutoff.
        temperature = round(max(spec["target"] - 1.45, current + delta), 4)
        results[zone] = {**equipment, "temperature": temperature, "duty": duty, "power": energy,
                         "health": max(.63, equipment["health"] - duty * .00019)}
    return results

def supply(state, scenario):
    total = COMPANIES[state["company"]]["supply"] * scenario.raw_supply
    return [
        {**supplier, "available": round(total * supplier["share"] * (1 - scenario.disruption * (.23 if i == 0 else .95))),
         "lead_hours": round((1.2, 4.5, 8)[i] + scenario.delay * (i + 1) / 3, 2)}
        for i, supplier in enumerate(SUPPLIERS)
    ]

def demand_weight(hour):
    if not 7 <= hour <= 20:
        return 0.
    return (1.1 if 11 <= hour <= 16 else .925) / 14

def plan_production(state, scenario, demand, seasonal_baseline=None):
    info = COMPANIES[state["company"]]
    available = inventory(state, "raw", available=True)
    inbound = sum(row["available"] for row in supply(state, scenario) if row["lead_hours"] <= 24)
    residual = sum(demand_weight(hour) for hour in range(timestamp(state["hour"]).hour, 24))
    needs = {p: max(0, round(demand[p] * residual) - inventory(state, p, available=True)) for p in FINISHED}
    capacity = max(0, int(info["capacity"] * scenario.capacity * (.80 if scenario.efficiency < .5 else 1)) - state["day_produced"])
    transport = max(0, int(info["transport"] / (1 + scenario.delay / 18)) - state["day_shipped"])
    storage = max(0, info["storage"] - inventory(state))
    costs = {p: PRODUCTS[p]["cost"] + scenario.electricity * PRODUCTS[p]["energy"] for p in FINISHED}
    raw_factors = [PRODUCTS[p]["raw"] for p in FINISHED]
    result = linprog(
        [-(PRODUCTS[p]["price"] - costs[p]) * (1 + .08 * (p == "milk")) for p in FINISHED],
        A_ub=[raw_factors, [1, 1, 1], [1, 1, 1], [1, 1, 1]],
        b_ub=[available, capacity, storage, transport],
        bounds=[(0, needs[p]) for p in FINISHED], method="highs",
    )
    optimized = dict.fromkeys(FINISHED, 0)
    if result.success:
        raw_budget = available
        for product, amount in zip(FINISHED, result.x):
            raw_factor = PRODUCTS[product]["raw"]
            optimized[product] = min(int(max(0, amount)), int(raw_budget / raw_factor))
            raw_budget -= math.ceil(optimized[product] * raw_factor)
    raw_left, space = available, min(capacity, storage)
    conventional = {}
    for product in FINISHED:
        item = PRODUCTS[product]
        reference = state.get("previous_demand", {}).get(product, (seasonal_baseline or demand)[product])
        target = max(0, round(reference * residual * 1.12) - inventory(state, product, available=True))
        conventional[product] = min(target, space, int(raw_left / item["raw"]))
        raw_left -= math.ceil(conventional[product] * item["raw"])
        space -= conventional[product]
    return {
        "optimized": optimized, "conventional": conventional, "needs": needs,
        "demand": demand, "inventory_targets": {p: min(demand[p], round(demand[p] * .16)) for p in FINISHED},
        "capacity": capacity, "raw_available": available, "expected_inbound": inbound,
        "raw_shortage": max(0, math.ceil(sum(needs[p] * PRODUCTS[p]["raw"] for p in FINISHED) - available)),
        "storage": storage, "transport": transport, "cost": round(sum(costs[p] * optimized[p] for p in FINISHED), 2),
        "raw_allocated": sum(math.ceil(optimized[p] * PRODUCTS[p]["raw"]) for p in FINISHED),
        "produced_today": state["day_produced"], "raw_used_today": state["day_raw_used"],
    }

def run_production(state, scenario, plan):
    info = COMPANIES[state["company"]]
    capacity = max(0, int(info["capacity"] * scenario.capacity * (.80 if scenario.efficiency < .5 else 1)) - state["day_produced"])
    capacity = min(capacity, max(0, int(info["transport"] / (1 + scenario.delay / 18)) - state["day_shipped"]))
    made = {}
    cold = state["zones"]["cold"]
    if (state["hold_until"] is not None and state["hour"] <= state["hold_until"]) or not cold["sensor"] or cold["temperature"] > ZONES["cold"]["limit"]:
        event(state, "safety hold", "Production blocked by cold storage condition.")
        return dict.fromkeys(FINISHED, 0)
    for p in FINISHED:
        item = PRODUCTS[p]
        space = info["storage"] - inventory(state)
        amount = max(0, min(int(plan.get(p, 0)), capacity, space, int(inventory(state, "raw", available=True) / item["raw"])))
        raw = math.ceil(amount * item["raw"])
        if amount:
            take_fefo(state, "raw", raw)
            add_batch(state, p, amount)
            state["metrics"]["production_cost"] += amount * item["cost"]
            energy = amount * item["energy"]
            state["metrics"]["energy_kwh"] += energy
            state["metrics"]["process_kwh"] += energy
            state["metrics"]["energy_cost"] += energy * scenario.electricity
            state["day_produced"] += amount
            state["day_raw_used"] += raw
            capacity -= amount
        made[p] = amount
    return made

def assess_waste(state, demand, scenario):
    rows = []
    current_hour = state["hour"]
    horizon = timestamp(current_hour).hour
    allocated = dict.fromkeys(PRODUCTS, 0)
    for batch in sorted(state["batches"], key=lambda item: (item["expires"], item["id"])):
        if not batch["quantity"]:
            continue
        left = batch["expires"] - current_hour
        cold = state["zones"][batch["zone"]]
        quantity = batch["quantity"]
        use = demand.get(batch["product"], sum(demand.values()) * .65)
        zone_risk = cold["temperature"] - PRODUCTS[batch["product"]]["risk_c"]
        risk = bounded(.07 * batch["exposure"] + .17 * max(0, zone_risk) + .28 * (not cold["sensor"]) + .26 * (left <= 24), 0, 1)
        status = ("unsafe" if batch["inspection"] == "unsafe" or left <= 0 else
                  "inspection required" if not available_batch(state, batch) else
                  "expiring" if left <= 24 else "released")
        consumed = min(quantity, max(0, int(use * bounded(left / 24, 0, 1)) - allocated[batch["product"]])) if status in {"expiring", "released"} else 0
        allocated[batch["product"]] += consumed
        projected = quantity - consumed if left <= 24 else 0
        threatened = quantity if status == "unsafe" else max(projected, round(quantity * risk))
        rows.append({
            **batch, "remaining_hours": left, "status": status, "risk": round(risk, 3),
            "projected_waste": threatened, "estimated_loss": round(threatened * PRODUCTS[batch["product"]]["cost"], 2),
            "produced_at": timestamp(batch["produced"]).isoformat(), "expires_at": timestamp(batch["expires"]).isoformat(),
        })
    surplus = {p: max(0, inventory(state, p, available=True) - round(demand[p] * max(.3, (24 - horizon) / 24))) for p in FINISHED}
    return {"batches": rows, "predicted_waste": sum(r["projected_waste"] * PRODUCTS[r["product"]]["raw"] for r in rows),
            "surplus": surplus, "loss": round(sum(r["estimated_loss"] for r in rows), 2)}

def recovery_options(state, waste, scenario, *, allow_conversion=True):
    options = []
    for batch in waste["batches"]:
        key, product = batch["id"], batch["product"]
        quantity = batch["quantity"]
        left = batch["remaining_hours"]
        if batch["status"] == "unsafe":
            options.append({"batch": key, "action": "disposal", "quantity": quantity, "net": round(-.15 * quantity, 2),
                            "avoided": 0, "reason": "Remove expired or simulated QA-failed stock from distributable inventory."})
            continue
        if batch["status"] == "inspection required":
            continue
        if available_batch(state, batch, 2 + scenario.delay) and (left <= 28 or waste["surplus"].get(product, 0) or product == "raw"):
            candidate = [
                ("discount", .54, .10, "Released finished stock can move through a controlled discount.", 2000),
                ("redistribution", .32, .18, "A simulated retail partner can absorb released stock through a short cold-chain route.", 1050),
                ("donation", 0, .20, "Released stock can reach a local partner within its remaining cold-chain window.", 850),
            ] if product != "raw" else [
                ("yogurt conversion", 3.35, 2.28, "Released raw milk can use spare culture-line capacity at a 1.05:1 input ratio.", 1600),
                ("cheese conversion", 3.05, 1.92, "Released raw milk can use spare cheese-line capacity at a 4.2:1 input ratio.", 1200),
            ]
            if product == "raw" and left <= 18:
                candidate.extend([
                    ("animal-feed recovery", .22, .16, "The simulated feed partner can accept released raw stock in its remaining delivery window.", 650),
                    ("industrial recovery", .18, .15, "The simulated industrial partner has limited capacity for released raw dairy material.", 900),
                ])
            for action, revenue, unit_cost, reason, capacity in candidate:
                amount = min(quantity, capacity)
                if "conversion" in action:
                    if not allow_conversion:
                        continue
                    plant = COMPANIES[state["company"]]
                    amount = min(amount, max(0, int(plant["capacity"] * scenario.capacity) - state["day_produced"]))
                if not amount:
                    continue
                cost = unit_cost + .014 * scenario.delay + (.04 * scenario.electricity if "conversion" in action else 0)
                options.append({"batch": key, "action": action, "quantity": amount,
                                "net": round((revenue - cost) * amount, 2), "transport_hours": round(2 + scenario.delay, 2),
                                "avoided": amount * PRODUCTS[product]["raw"], "reason": reason})
    return sorted(options, key=lambda row: (row["action"] == "disposal", row["net"], row["avoided"]), reverse=True)

def actual_demand(state, scenario, ambient, product):
    day = timestamp(state["hour"]).date()
    rng = random.Random(stable_seed(state["company"], str(day), product))
    fraction = dict(zip(FINISHED, (.53, .24, .055)))[product]
    event_factor = 1 + .12 * (seasonal_event(day) == "ramadan") + .07 * (day.weekday() >= 4)
    return COMPANIES[state["company"]]["capacity"] * fraction * 1.08 * event_factor * scenario.demand * (1 + .006 * (ambient - 34)) * rng.uniform(.91, 1.09)

def tick(state, scenario, forecast, strategy="predictive"):
    if state["emergency"]:
        raise RuleError("Clear the emergency stop before advancing the simulation.")
    hour = state["hour"]
    day_hour = timestamp(hour).hour
    for supplier in supply(state, scenario):
        if hour and hour % 24 == min(23, math.ceil(supplier["lead_hours"])):
            storage = COMPANIES[state["company"]]["storage"] - inventory(state)
            amount = min(storage, supplier["available"])
            add_batch(state, "raw", amount)
            if amount:
                event(state, "delivery", f"{supplier['name']} delivered {amount:,} L.")
    if state["production"]:
        made = run_production(state, scenario, state.pop("production"))
        state["production"] = {}
        state["last_execution"] = made
        event(state, "production", made)
    points, _, _ = weather_input(scenario, state)
    future = [point["c"] for point in points]
    ambient = future[0]
    previous = state["zones"]
    previous["cold"]["sensor"] = not scenario.sensor_fault
    state["zones"] = thermal_step(previous, state, scenario, ambient, future, 1. if 6 <= day_hour <= 18 else .28, hour % 5 == 0, strategy)
    energy = sum(zone["power"] for zone in state["zones"].values())
    state["metrics"]["energy_kwh"] += energy
    state["metrics"]["cooling_kwh"] += energy
    state["metrics"]["energy_cost"] += energy * scenario.electricity
    for key, item in state["zones"].items():
        over = max(0., item["temperature"] - ZONES[key]["limit"])
        if over:
            state["metrics"]["temperature_risk_hours"] += 1
            state["metrics"]["degree_hours"] += over
            if previous[key]["temperature"] <= ZONES[key]["limit"]:
                event(state, "temperature alert", ZONES[key]["name"])
        if item["duty"] >= .8 and state["metrics"]["response_hours"] == 0:
            state["metrics"]["response_hours"] = hour + 1
    for batch in state["batches"]:
        if not batch["quantity"]:
            continue
        zone = state["zones"][batch["zone"]]
        temperature = zone["temperature"]
        exposure = max(0., temperature - PRODUCTS[batch["product"]]["risk_c"])
        batch["peak_c"] = max(batch["peak_c"], temperature)
        batch["exposure"] += exposure
        batch["temperature_history"] = (batch["temperature_history"] + [{"hour": hour + 1, "c": round(temperature, 2) if zone["sensor"] else None}])[-48:]
        state["metrics"]["product_risk_unit_hours"] += batch["quantity"] * (exposure > 0 or not zone["sensor"])
        if batch["inspection"] == "released" and (batch["exposure"] >= 2 or not zone["sensor"] or batch["expires"] <= hour + 1):
            batch["inspection"] = "hold"
            event(state, "QA hold", batch["id"])
        if batch["expires"] <= hour + 1:
            batch["inspection"] = "unsafe"
            if not batch.get("waste_recorded"):
                state["metrics"]["waste_raw_equivalent"] += batch["quantity"] * PRODUCTS[batch["product"]]["raw"]
                batch["waste_recorded"] = True
    if 7 <= day_hour <= 20:
        slot_load = demand_weight(day_hour)
        for product in FINISHED:
            expected = actual_demand(state, scenario, ambient, product)
            wanted = round(expected * slot_load)
            transport = max(0, int(COMPANIES[state["company"]]["transport"] / (1 + scenario.delay / 18)) - state["day_shipped"])
            sold = take_fefo(state, product, min(wanted, transport))
            state["metrics"]["demand"] += wanted
            state["metrics"]["sold"] += sold
            state["metrics"]["sales_revenue"] += sold * PRODUCTS[product]["price"]
            state["day_shipped"] += sold
            state["last_demand"][product] = round(expected)
    state["hour"] += 1
    if timestamp(state["hour"]).hour == 6:
        state["day_produced"] = state["day_shipped"] = state["day_raw_used"] = 0
        state["previous_demand"], state["last_demand"] = state["last_demand"], {}
    state["timeline"] = (state["timeline"] + [{
        "hour": state["hour"], "time": timestamp(state["hour"]).isoformat(), "ambient": ambient, "kwh": round(energy, 2),
        "zones": {key: {"temperature": round(item["temperature"], 2) if item["sensor"] else None,
                        "health": round(item["health"] * efficiency(key, {"health": 1}, scenario), 3), "duty": round(item["duty"], 3),
                        "tank_fill": (inventory(state, "raw") / (COMPANIES[state["company"]]["storage"] * .65)) if key == "tanks" else None}
                  for key, item in state["zones"].items()},
    }])[-168:]
    state["batches"] = [b for b in state["batches"] if b["quantity"] or state["hour"] - b["expires"] < 48]

def projections(state, scenario, points):
    clone = deepcopy(state)
    result = []
    temps = [point["c"] for point in points[:25]]
    for offset, ambient in enumerate(temps[:24], 1):
        step = state["hour"] + offset - 1
        local_hour = timestamp(step).hour
        clone["zones"] = thermal_step(clone["zones"], clone, scenario, ambient, temps[offset - 1:], 1. if 6 <= local_hour <= 18 else .28, step % 5 == 0, "predictive")
        zones = {key: round(item["temperature"], 2) if item["sensor"] and not (scenario.sensor_fault and key == "cold") else None for key, item in clone["zones"].items()}
        next_time = points[offset]["time"] if offset < len(points) else (datetime.fromisoformat(points[-1]["time"]) + timedelta(hours=1)).isoformat()
        result.append({"hour": state["hour"] + offset, "time": next_time, "ambient": ambient, "zones": zones,
                       "power_kw": round(sum(item["power"] for item in clone["zones"].values()), 2)})
    return result
