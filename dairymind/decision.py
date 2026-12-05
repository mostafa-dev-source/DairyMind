
"""Typed agent findings and a safety-first, reviewable action plan."""
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from . import market
from .domain import FINISHED, PRODUCTS, ZONES, timestamp
from .external import weather_input
from .simulation import assess_waste, plan_production, projections, recovery_options, supply

class Finding(BaseModel):
    agent: str
    module: str
    risk: Literal["low", "moderate", "high", "critical"]
    summary: str
    evidence: dict
    confidence: Literal["low", "moderate", "high"]

def crisis(state, scenario, climate):
    cached = state.get("news")
    stale = bool(cached and (datetime.now(timezone.utc) - datetime.fromisoformat(cached["retrieved"])).total_seconds() > 21600)
    suppliers = supply(state, scenario)
    events = []
    if scenario.disruption or scenario.delay or scenario.raw_supply < .85:
        events.append({"description": "Modeled inbound dairy materials disruption", "location": "Abu Samra land corridor / Qatar",
                       "source": "Synthetic scenario", "published": timestamp(state["hour"]).isoformat(),
                       "origin": "Scenario assumption", "category": "supplier disruption", "supplier": suppliers[1]["name"],
                       "route": suppliers[1]["route"], "consequence": f"Regional route leads by {suppliers[1]['lead_hours']:.1f} simulated hours.",
                       "risk": "high" if scenario.disruption > .55 else "moderate", "uncertainty": "Specified scenario inputs.",
                       "credibility": "Synthetic assumption", "response": "Check domestic alternatives and release only documented cold-chain stock."})
    articles = cached["events"] if cached and not stale else []
    level = "high" if scenario.disruption > .55 or scenario.delay > 10 else "moderate" if events or articles or climate["heatwave"] else "low"
    return {"risk": level, "suppliers": suppliers, "events": events + articles,
            "feed_status": "stale" if stale else cached["status"] if cached else "not refreshed",
            "advisory": "Headline screening signals require human verification. Scenario inputs govern supplier quantities."}

def collect(state, scenario, forecaster, marketplace):
    points, source, current = weather_input(scenario, state)
    projected = projections(state, scenario, points)
    risk_zones = [key for key, spec in ZONES.items() if any(row["zones"][key] is not None and row["zones"][key] > spec["limit"] for row in projected)]
    heatwave = sum(p["c"] >= 42 for p in points[:72]) >= 3
    climate = {"source": source, "location": scenario.location, "current": current, "peak": max(p["c"] for p in points[:72]),
               "heatwave": heatwave, "hours": points, "projections": projected, "risk_zones": risk_zones,
               "uncertainty": "Sensitivity band grows from ±1.5°C to ±4°C over seven days. It is a heuristic, without calibrated probability.",
               "archive": state["weather"]["archive"] if state.get("weather") and state["weather"]["location"] == scenario.location else None}
    limits = tuple(round(max(p["c"] for p in points[i:i + 24]), 1) for i in range(0, len(points), 24))
    forecasts = forecaster.predict_company(state["company"], timestamp(state["hour"]).date(), limits, scenario.demand)
    demand = {p: forecasts[p]["days"][0]["demand"] for p in FINISHED}
    seasonal_baseline = {p: forecasts[p]["history"][-7]["sold"] for p in FINISHED}
    plan = plan_production(state, scenario, demand, seasonal_baseline)
    disruption = crisis(state, scenario, climate)
    waste = assess_waste(state, demand, scenario)
    recovery = recovery_options(state, waste, scenario, allow_conversion=not plan["raw_shortage"] and "cold" not in risk_zones)
    trading = marketplace(plan["raw_shortage"])
    return {"climate": climate, "forecast": forecasts, "production": plan, "crisis": disruption,
            "waste": waste, "recovery": recovery, "marketplace": trading}

def findings(state, results):
    climate, plan = results["climate"], results["production"]
    trade = results["marketplace"]["matches"]
    cold = state["zones"]["cold"]
    forecast = results["forecast"]
    return [
        Finding(agent="Climate Agent", module="Climate Intelligence", risk="high" if climate["heatwave"] else "low",
                summary=f"{climate['peak']:.1f}°C peak over the next 72 hours",
                evidence={"source": climate["source"], "zones_at_risk": climate["risk_zones"]}, confidence="moderate"),
        Finding(agent="Cooling Agent", module="Virtual Smart Factory", risk="high" if climate["risk_zones"] or not cold["sensor"] else "low",
                summary="Missing cold sensor measurement" if not cold["sensor"] else "Predictive thermal response calculated",
                evidence={"cold_storage_c": round(cold["temperature"], 2) if cold["sensor"] else None, "at_risk": climate["risk_zones"]}, confidence="moderate"),
        Finding(agent="Sales Agent", module="Market Intelligence", risk="moderate" if any(p["unexpected"] for p in forecast.values()) else "low",
                summary=f"{sum(plan['demand'].values()):,} units forecast for this operating day",
                evidence={"demand": plan["demand"]}, confidence="moderate"),
        Finding(agent="Production Agent", module="Production Intelligence", risk="high" if plan["raw_shortage"] else "low",
                summary=f"{plan['raw_shortage']:,} L raw-milk gap against unconstrained demand",
                evidence={"optimized": plan["optimized"], "inbound_24h": plan["expected_inbound"]}, confidence="high"),
        Finding(agent="Crisis Agent", module="Crisis Intelligence", risk=results["crisis"]["risk"],
                summary="Domestic sourcing reviewed against route exposure",
                evidence={"suppliers": results["crisis"]["suppliers"], "feed_status": results["crisis"]["feed_status"]}, confidence="moderate"),
        Finding(agent="Waste Agent", module="Waste Intelligence", risk="high" if results["waste"]["predicted_waste"] > 800 else "moderate",
                summary=f"{round(results['waste']['predicted_waste']):,} L-equivalent projected at risk",
                evidence={"loss_qar": results["waste"]["loss"], "recovery_options": len(results["recovery"])}, confidence="moderate"),
        Finding(agent="Trading Agent", module="Industrial Marketplace", risk="moderate" if plan["raw_shortage"] else "low",
                summary=f"{len(trade)} feasible shared offers checked against cold-chain limits",
                evidence={"best_match": trade[0]["id"] if trade else None}, confidence="high"),
    ]

def recovery_decision(state, option):
    hour = state["hour"]
    batch = next(b for b in state["batches"] if b["id"] == option["batch"])
    return {
        "id": market.id_for("decision"), "hour": hour, "timestamp": timestamp(hour).isoformat(), "expires": hour + 8,
        "kind": "recovery", "title": f"Review {option['action']} for {PRODUCTS[batch['product']]['name'].lower()}",
        "explanation": option["reason"], "risk": "high" if option["action"] == "disposal" else "moderate",
        "cost": max(0, -option["net"]), "benefit": f"Estimated net QAR {option['net']:,.2f}; {option['avoided']:,.0f} L-equivalent diverted.",
        "sources": ["Waste Agent", "Production Agent"], "evidence": {"batch": option["batch"], "quantity": option["quantity"]},
        "payload": option, "status": "pending", "uncertainty": "Batch eligibility and available capacity are rechecked at execution.",
        "approval": "Supervisor or administrator",
    }

def reconcile(state, results):
    hour = state["hour"]
    climate, plan = results["climate"], results["production"]
    safety = "cold" in climate["risk_zones"] or not state["zones"]["cold"]["sensor"]
    match = next((row for row in results["marketplace"]["matches"] if row["product"] == "raw" and row["quantity"] >= 100), None)
    match_quantities = {row["id"]: row["quantity"] for row in results["marketplace"]["matches"]}
    agents = findings(state, results)
    active = state["decisions"]
    if safety:
        state["production"].clear()
        for decision in active:
            if decision["kind"] == "production" and decision["status"] == "scheduled":
                decision["status"] = "superseded"
    for decision in active:
        if decision["status"] == "pending" and hour > decision["expires"]:
            decision["status"] = "expired"
    for decision in active:
        if decision["status"] == "pending" and ((safety and decision["kind"] == "production") or
                (decision["kind"] == "production" and decision["payload"]["quantities"] != plan["optimized"]) or
                (decision["kind"] == "trade" and (plan["raw_shortage"] == 0 or
                    match_quantities.get(decision["payload"]["listing"], 0) < decision["payload"]["quantity"])) or
                (decision["kind"] == "recovery" and not any(
                    option["batch"] == decision["payload"]["batch"] and option["action"] == decision["payload"]["action"]
                    for option in results["recovery"]))):
            decision["status"] = "superseded"

    def decision(kind, title, description, risk, cost, benefit, sources, evidence, payload, status="pending"):
        identity = (kind, payload.get("batch") or payload.get("listing") or "")
        if any((d["kind"], d["payload"].get("batch") or d["payload"].get("listing") or "") == identity
               and d["status"] in {"pending", "scheduled", "active", "awaiting counterparty"} for d in active):
            return
        if any(d["kind"] == kind and (d["hour"] == hour if kind == "cooling" else d["hour"] // 24 == hour // 24)
               and (d["status"] == "rejected" or d["status"] == "executed" and kind != "production")
               for d in active):
            return
        active.append({
            "id": market.id_for("decision"), "hour": hour, "timestamp": timestamp(hour).isoformat(), "expires": hour + 8,
            "kind": kind, "title": title, "explanation": description, "risk": risk, "cost": round(cost, 2),
            "benefit": benefit, "sources": sources, "evidence": evidence, "payload": payload,
            "status": status, "uncertainty": "Synthetic operations. Revalidate inventory, sensor health and capacity at execution.",
            "approval": "Supervisor or administrator" if status == "pending" else "Automatic, within the independent cooling limits",
        })

    if state.get("emergency"):
        summary = "Emergency stop active. Operational execution is suspended."
    else:
        if state["mode"] == "automatic":
            power = climate["projections"][0]["power_kw"] if climate["projections"] else 0.
            decision("cooling", "Stage predictive cooling", "Hourly control follows the forecast thermal load and independent limits.",
                     "low", power * state["scenario"]["electricity"], "Reduce excursions in chilled zones within operating bounds.",
                     ["Climate Agent", "Cooling Agent"], {"peak_c": climate["peak"], "next_hour_kw": power}, {}, "active")
        if safety:
            decision("hold", "Place production on a cold-chain hold",
                     "Projected temperature or missing data conflicts with higher throughput. Product handling is deferred until review.",
                     "critical", 0, "Avoid creating additional at-risk refrigerated inventory.",
                     ["Cooling Agent", "Waste Agent", "Production Agent"], {"zones": climate["risk_zones"]}, {})
        elif sum(plan["optimized"].values()) and not state["production"]:
            decision("production", "Approve constrained production plan",
                     "The solver prioritizes demand and contribution margin subject to released raw stock, line, storage and transport limits.",
                     "moderate", plan["cost"], f"Schedule {sum(plan['optimized'].values()):,} finished units.",
                     ["Sales Agent", "Production Agent", "Crisis Agent"], {"raw_available": plan["raw_available"], "capacity": plan["capacity"]},
                     {"quantities": plan["optimized"]})
        if plan["raw_shortage"] and match:
            amount = min(plan["raw_shortage"], match["quantity"])
            decision("trade", "Source released milk from " + match["seller_name"],
                     "Shared raw stock can cover part of the demand-driven shortage after shelf-life and route checks. Both companies must approve.",
                     "high" if results["crisis"]["risk"] == "high" else "moderate", amount * match["price"],
                     f"Offer to acquire {amount:,} L of released raw milk.",
                     ["Crisis Agent", "Trading Agent", "Production Agent"],
                     {"remaining_hours": match["remaining_hours"], "transport_hours": match["hours"], "raw_gap": plan["raw_shortage"]},
                     {"listing": match["id"], "quantity": amount})
        option = next((r for r in results["recovery"] if r["action"] == "disposal" or ("conversion" not in r["action"] and r["net"] > 0) or
                       (not safety and plan["raw_shortage"] == 0 and r["net"] > 0)), None)
        if option and not any(d["kind"] == "recovery" and d["payload"]["batch"] == option["batch"] and
                              (d["status"] == "pending" or d["hour"] // 24 == hour // 24) for d in active):
            active.append(recovery_decision(state, option))
        summary = ("Hold new production and safeguard chilled inventory. " if safety else "Align approved output with demand and released inventory. ")
        if plan["raw_shortage"]:
            summary += "Confirm domestic inbound supply and pursue the shared offer." if match else "Review alternate suppliers for the raw-milk gap."
    agents.append(Finding(agent="Supervisor Agent", module="Decision Engine", risk="critical" if safety else results["crisis"]["risk"],
                          summary=summary, evidence={"priority": "Food safety", "pending": sum(d["status"] == "pending" for d in active)}, confidence="moderate"))
    state["decisions"] = active[-80:]
    state["agent_runs"] = [a.model_dump() for a in agents]
    state["action_plan"] = {"summary": summary, "updated": timestamp(hour).isoformat(), "safety_hold": safety}
