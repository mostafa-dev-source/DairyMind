
"""Repeatable side-by-side 48-hour comparison from identical synthetic fixtures."""
import math

from .decision import collect
from .domain import COMPANIES, FINISHED, ZONES, timestamp
from .market import private_batch, quote, settle_inventory
from .simulation import apply_scenario, inventory, new_state, plan_production, tick

LABELS = {
    "waste_raw_equivalent": ["Recorded waste", "L-eq"], "surplus": ["Closing released surplus", "units"],
    "temperature_risk_hours": ["Temperature excursions", "zone-h"], "degree_hours": ["Thermal exposure", "°C-h"],
    "stability": ["Chilled target RMSE", "°C"],
    "product_risk_unit_hours": ["Product risk exposure", "unit-h"], "energy_kwh": ["Electricity", "kWh"],
    "cooling_kwh": ["Cooling electricity", "kWh"], "process_kwh": ["Production electricity", "kWh"],
    "energy_cost": ["Electricity cost", "QAR"], "production_cost": ["Production cost", "QAR"],
    "shortage": ["Unfulfilled demand", "units"], "raw_gap": ["Closing raw gap", "L"],
    "forecast_wape": ["Demand forecast WAPE", "%"], "recovery_revenue": ["Recovery net value", "QAR"],
    "order_fulfillment": ["Order fulfillment", "%"], "response_hours": ["First ≥80% cooling duty", "h"],
    "net": ["Estimated operating contribution", "QAR"],
}

def comparison(forecaster, company, scenario, hours=48):
    runs = {}
    for strategy in ("conventional", "predictive"):
        state = new_state(company)
        apply_scenario(state, scenario)
        supplier = new_state("safa") if company != "safa" else None
        samples = []
        traded = False
        goals = {}
        for hour in range(hours):
            # Both branches get identical exogenous weather and demand. Actions use
            # the same safety checks as the live simulation and isolated fixtures.
            if hour % 24 in {0, 6, 11}:
                result = collect(state, scenario, forecaster, lambda _: {"matches": []})
                plan = result["production"]
                if strategy == "predictive" and supplier and not traded and plan["raw_shortage"]:
                    raw = private_batch(supplier, "safa-shared-raw")
                    offer = {"id": "benchmark", "status": "open", "quantity": 10000, "price_cents": 246}
                    match = quote(offer, raw, supplier, state, scenario, plan["raw_shortage"])
                    if match:
                        q = match["quantity"]
                        settle_inventory(supplier, state, raw, q, q * 246)
                        traded = True
                        plan = plan_production(state, scenario, plan["demand"])
                safe = (state["zones"]["cold"]["sensor"] and not scenario.sensor_fault
                        and (strategy == "conventional" or "cold" not in result["climate"]["risk_zones"]))
                if safe:
                    state["production"] = plan["optimized" if strategy == "predictive" else "conventional"]
                goals = plan["demand"]
            tick(state, scenario, forecaster, strategy)
            samples.append({"hour": hour + 1, "cold": state["zones"]["cold"]["temperature"],
                            "tank": state["zones"]["tanks"]["temperature"], "energy": state["metrics"]["energy_kwh"]})
        end = state["metrics"]
        wape = forecaster.card()["demand"]["metrics"]["Seasonal naive" if strategy == "conventional" else forecaster.models["demand"]["selected"]]["test"]["wape"]
        runs[strategy] = {
            **end, "shortage": end["demand"] - end["sold"],
            "stability": math.sqrt(sum((s["cold"] - ZONES["cold"]["target"]) ** 2 + (s["tank"] - ZONES["tanks"]["target"]) ** 2 for s in samples) / (2 * hours)),
            "raw_gap": plan_production(state, scenario, goals)["raw_shortage"],
            "surplus": sum(max(0, inventory(state, p, available=True) - goals[p]) for p in FINISHED),
            "forecast_wape": wape, "order_fulfillment": 100 * end["sold"] / max(1, end["demand"]),
            "net": end["sales_revenue"] + end["recovery_revenue"] + end["trade_revenue"] - end["trade_cost"] - end["energy_cost"] - end["production_cost"],
            "response_hours": end["response_hours"] or None, "series": samples,
        }
    rows = []
    for key, (label, unit) in LABELS.items():
        base, ai = (runs[k][key] for k in ("conventional", "predictive"))
        both = base is not None and ai is not None
        rows.append({"key": key, "label": label, "unit": unit, "conventional": round(base, 2) if base is not None else None,
                     "ai": round(ai, 2) if ai is not None else None, "change": round(ai - base, 2) if both else None,
                     "percent": round((ai - base) / abs(base) * 100, 2) if both and base else None})
    return {"company": COMPANIES[company]["name"], "scenario": scenario.preset, "hours": hours,
            "date": timestamp(0).isoformat(), "rows": rows,
            "series": {key: value["series"] for key, value in runs.items()},
            "assumptions": [
                "Both branches begin from the same fixture and use the same hourly conditions, arrival schedule, demand draws, expiry tracking and cold-chain policy.",
                "Both plan at shift start and two daytime reviews. The conventional branch uses reactive thermostats and a seasonal-naive initial reorder followed by prior-day demand. Predictive control uses a thermal forecast, demand model and linear production constraints.",
                "The predictive branch may simulate one bilateral transfer, assuming both parties approve. Comparison excludes discretionary recovery execution, capital costs, taxes and labor. An offer is backed by a synthetic QA record.",
                "Held-out WAPE comes from the historical test split. Simulated output uses different operational draws; the replay does not estimate real-world efficacy.",
                "Positive differences mean the AI value is larger. A missing percentage indicates a zero baseline or no qualifying event.",
            ]}
