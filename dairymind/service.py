
"""Transactional application services for decisions, simulation and the marketplace."""
import json
import math
from collections import defaultdict
from datetime import datetime, timezone

from . import external, market
from .dataset import connect, initialize
from .decision import collect, reconcile, recovery_decision
from .domain import COMPANIES, FINISHED, LOCATIONS, PRESETS, PRODUCTS, ZONES, Scenario, risk_band, timestamp
from .forecast import Forecasts
from .simulation import (
    METRICS, RuleError, add_batch, apply_scenario, efficiency, inventory, new_state, safe_command, tick,
)

def load_state(conn, company):
    row = conn.execute("SELECT data FROM state WHERE company=?", (company,)).fetchone()
    if not row:
        return new_state(company)
    state = json.loads(row["data"])
    for metric in METRICS:
        state["metrics"].setdefault(metric, 0.)
    return state

def save_state(conn, state):
    state["revision"] += 1
    conn.execute("INSERT INTO state VALUES(?,?) ON CONFLICT(company) DO UPDATE SET data=excluded.data",
                 (state["company"], json.dumps(state, allow_nan=False)))

def audit(conn, company, actor, kind, detail):
    conn.execute("INSERT INTO audit(company,at,actor,event,details) VALUES(?,?,?,?,?)",
                 (company, datetime.now(timezone.utc).isoformat(), actor, kind, json.dumps(detail, allow_nan=False)))

class Service:
    def __init__(self, path):
        self.path = path
        initialize(path)
        self.forecaster = Forecasts(path)
        self.elapsed = defaultdict(float)
        with connect(path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM state").fetchone():
                for company in COMPANIES:
                    save_state(conn, new_state(company))
                market.publish(conn, load_state(conn, "safa"), "safa-shared-raw", 10000, 246, ["hayat", "lulwa", "waha"])
            for company in COMPANIES:
                state = load_state(conn, company)
                state["running"] = False
                self.refresh(conn, state)
                save_state(conn, state)

    def collect(self, conn, state):
        scenario = Scenario(**state["scenario"])
        return collect(state, scenario, self.forecaster,
                       lambda gap: market.visible(conn, state, scenario, gap, load_state))

    def refresh(self, conn, state):
        result = self.collect(conn, state)
        reconcile(state, result)
        return result

    def snapshot(self, company):
        with connect(self.path) as conn:
            conn.execute("BEGIN")
            state = load_state(conn, company)
            result = self.collect(conn, state)
            audit_log = [
                {**dict(row), "details": json.loads(row["details"])} for row in conn.execute(
                    "SELECT at,actor,event,details FROM audit WHERE company=? ORDER BY id DESC LIMIT 45", (company,))
            ]
            weather_archive = conn.execute("SELECT COUNT(*) AS days,MAX(max_c) AS peak_c,SUM(max_c>=42) AS hot_days FROM weather").fetchone()
        scenario = Scenario(**state["scenario"])
        zones = []
        for key, spec in ZONES.items():
            device = state["zones"][key]
            temp = device["temperature"]
            zone_inventory = sum(b["quantity"] for b in state["batches"] if b["zone"] == key)
            zones.append({
                "key": key, "name": spec["name"], "equipment": f"{company.upper()}-{key.upper()}-01", "kind": spec["kind"],
                "temperature": round(temp, 2) if device["sensor"] else None, "sensor": device["sensor"],
                "target": spec["target"], "limit": spec["limit"], "band": risk_band(temp, spec) if device["sensor"] else "unavailable",
                "health": round(device["health"], 3), "efficiency": round(efficiency(key, device, scenario), 3),
                "duty": round(device["duty"], 3), "power": round(device["power"], 2), "capacity_kw": spec["cool"],
                "fill": round(zone_inventory / (COMPANIES[company]["storage"] * .65), 3),
                "operating_limits": {"duty_min": 0, "duty_max": 1, "low_temperature_cutoff": spec["target"] - 1.45},
            })
        result["climate"]["history"] = result["climate"]["archive"] or {**dict(weather_archive), "source": "Synthetic Qatar climatology"}
        metrics = {k: round(v, 2) for k, v in state["metrics"].items()}
        metrics["order_fulfillment"] = round(100 * metrics["sold"] / max(1, metrics["demand"]), 2)
        metrics["shortage"] = metrics["demand"] - metrics["sold"]
        metrics["surplus"] = sum(result["waste"]["surplus"].values())
        return {
            "company": {"id": company, **{k: v for k, v in COMPANIES[company].items() if k not in {"lat", "lon", "reliability"}}},
            "companies": [{"id": key, "name": value["name"], "region": value["region"]} for key, value in COMPANIES.items()],
            "products": PRODUCTS, "source": "Synthetic industrial operation", "revision": state["revision"], "hour": state["hour"],
            "time": timestamp(state["hour"]).isoformat(), "scenario": state["scenario"], "use_weather": state["use_weather"],
            "presets": {key: value[0] for key, value in PRESETS.items()}, "locations": list(LOCATIONS),
            "running": state["running"], "speed": state["speed"], "emergency": state["emergency"], "mode": state["mode"],
            "manual": state["manual"], "zones": zones, "timeline": state["timeline"], "events": state["events"],
            "actions": state["decisions"][::-1], "action_plan": state["action_plan"], "agents": state["agent_runs"],
            "metrics": metrics, "finance_qar": state["finance_cents"] / 100, "audit": audit_log,
            "model_card": self.forecaster.card(), **result,
        }

    def advance(self, conn, state, hours):
        scenario = Scenario(**state["scenario"])
        for _ in range(hours):
            scheduled = bool(state["production"])
            tick(state, scenario, self.forecaster)
            if scheduled:
                executed = state.get("last_execution", {})
                for d in state["decisions"]:
                    if d["status"] == "scheduled":
                        d["status"] = "executed" if sum(executed.values()) else "blocked"
                        d["execution"] = executed
                        audit(conn, state["company"], "simulation", "production " + d["status"], {"decision": d["id"], **executed})
            for d in state["decisions"]:
                if d["kind"] == "cooling" and d["status"] == "active":
                    d["status"] = "executed"
                    d["execution"] = {key: round(zone["duty"], 3) for key, zone in state["zones"].items()}
                    audit(conn, state["company"], "safety controller", "automatic cooling", {"decision": d["id"], "duty": d["execution"]})
        self.refresh(conn, state)

    def run_due(self, elapsed):
        with connect(self.path) as conn:
            company_ids = [r[0] for r in conn.execute("SELECT company FROM state WHERE json_extract(data,'$.running')=1")]
        for company in company_ids:
            with connect(self.path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                state = load_state(conn, company)
                if not state["running"] or state["emergency"]:
                    self.elapsed[company] = 0
                    continue
                self.elapsed[company] += elapsed * state["speed"] / 2
                hours = min(12, int(self.elapsed[company]))
                if hours:
                    self.advance(conn, state, hours)
                    save_state(conn, state)
                    self.elapsed[company] -= hours

    def mutate(self, session, kind, command):
        company, actor = session["company"], session["user"]
        with connect(self.path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            state = load_state(conn, company)
            outcome = command(conn, state)
            self.refresh(conn, state)
            save_state(conn, state)
            audit(conn, company, actor, kind, outcome or {})
            return outcome or {}

    def control(self, session, action, value):
        def command(conn, state):
            if action == "step":
                self.advance(conn, state, value)
            elif action == "speed":
                state["speed"] = value
            elif action == "pause":
                state["running"] = False
            elif action == "resume":
                if state["emergency"]:
                    raise RuleError("Clear the emergency stop before resuming.")
                state["running"] = True
            elif action == "stop":
                state["emergency"], state["running"] = True, False
                state["manual"].clear()
                state["production"].clear()
                for d in state["decisions"]:
                    if d["status"] in {"scheduled", "pending", "active"}:
                        d["status"] = "superseded"
            elif action == "clear":
                state["emergency"] = False
            elif action == "reset":
                company = state["company"]
                new = new_state(company)
                new["revision"] = state["revision"]
                new["finance_cents"] = conn.execute("SELECT COALESCE(SUM(signed_cents),0) FROM ledger WHERE company=?", (company,)).fetchone()[0]
                state.clear()
                state.update(new)
                conn.execute("UPDATE listing SET status='reset' WHERE seller=? AND status='open'", (company,))
                conn.execute("UPDATE requirement SET status='reset' WHERE buyer=? AND status='open'", (company,))
                conn.execute("UPDATE trade SET status='reset' WHERE (buyer=? OR seller=?) AND status='pending'", (company, company))
                if company == "safa":
                    market.publish(conn, state, "safa-shared-raw", 10000, 246, ["hayat", "lulwa", "waha"])
            return {"action": action, "value": value, "hour": state["hour"]}
        return self.mutate(session, "simulation control", command)

    def scenario(self, session, conditions, run=False):
        def command(conn, state):
            apply_scenario(state, conditions)
            state["zones"]["cold"]["sensor"] = not conditions.sensor_fault
            if run and not state["emergency"]:
                state["running"] = True
            return {"scenario": conditions.preset, "conditions": conditions.model_dump()}
        return self.mutate(session, "scenario applied", command)

    def cool(self, session, mode, zone, duty):
        def command(conn, state):
            if state["emergency"]:
                raise RuleError("The simulation emergency stop is active.")
            if zone is not None:
                safe_command(zone, duty, state)
                state["manual"][zone] = duty
            state["mode"] = mode
            if mode == "automatic":
                state["manual"].clear()
            return {"mode": mode, "zone": zone, "duty": duty}
        return self.mutate(session, "cooling mode", command)

    def review(self, session, key, approve):
        def command(conn, state):
            decision = next((item for item in state["decisions"] if item["id"] == key), None)
            if not decision:
                raise RuleError("Decision unavailable.")
            if decision["status"] != "pending" or state["hour"] > decision["expires"]:
                raise RuleError("Decision no longer awaits approval.")
            if not approve:
                decision["status"] = "rejected"
                return {"decision": key, "status": decision["status"]}
            if state["emergency"]:
                raise RuleError("The simulation emergency stop is active.")
            result = self.collect(conn, state)
            kind, payload = decision["kind"], decision["payload"]
            if kind == "hold":
                state["hold_until"] = state["hour"] + 8
                state["production"].clear()
                for other in state["decisions"]:
                    if other["kind"] == "production" and other["status"] in {"pending", "scheduled"}:
                        other["status"] = "superseded"
            elif kind == "production":
                if (state["production"] or state["action_plan"]["safety_hold"]
                        or (state["hold_until"] is not None and state["hour"] <= state["hold_until"])):
                    raise RuleError("Review the current cold-chain hold or scheduled work.")
                current = result["production"]["optimized"]
                if any(payload["quantities"][p] > current[p] for p in FINISHED):
                    raise RuleError("Available stocks or capacity changed. Refresh the production plan.")
                state["production"] = payload["quantities"]
            elif kind == "trade":
                decision["execution"] = market.trade_request(conn, state["company"], payload["listing"], payload["quantity"], load_state)
            elif kind == "recovery":
                decision["execution"] = self.execute_recovery(state, result, payload)
                for other in state["decisions"]:
                    if (other["id"] != key and other["kind"] == "recovery" and other["status"] == "pending"
                            and other["payload"]["batch"] == payload["batch"]):
                        other["status"] = "superseded"
            decision["status"] = "scheduled" if kind == "production" else "awaiting counterparty" if kind == "trade" else "executed"
            return {"decision": key, "status": decision["status"], "execution": decision.get("execution")}
        return self.mutate(session, "decision review", command)

    def stage_recovery(self, session, batch, action):
        def command(conn, state):
            if state["emergency"]:
                raise RuleError("Clear the emergency stop before staging a recovery.")
            result = self.collect(conn, state)
            option = next((r for r in result["recovery"] if r["batch"] == batch and r["action"] == action), None)
            if not option:
                raise RuleError("The batch has no current recommendation for that route.")
            existing = next((d for d in state["decisions"] if d["kind"] == "recovery" and d["status"] == "pending"
                             and d["payload"]["batch"] == batch and d["payload"]["action"] == action), None)
            if existing:
                return {"decision": existing["id"], "status": "pending"}
            selected = recovery_decision(state, option)
            state["decisions"].append(selected)
            return {"decision": selected["id"], "status": "pending"}
        return self.mutate(session, "recovery staged", command)

    def share_material(self, session, audience, **listing):
        def publish(conn, state):
            if "batch_id" in listing:
                kind = "listing"
                key = market.publish(conn, state, audience=audience, **listing)
            else:
                kind = "requirement"
                key = market.require(conn, state, audience=audience, **listing)
            for recipient in sorted(set(audience)):
                observer = load_state(conn, recipient)
                self.refresh(conn, observer)
                save_state(conn, observer)
                audit(conn, recipient, "marketplace", f"shared {kind} received", {kind: key, "company": state["company"]})
            return {kind: key}
        return self.mutate(session, "material shared", publish)

    def quality(self, session, key, status):
        def command(_conn, state):
            batch = market.private_batch(state, key)
            if status == "released":
                zone = state["zones"][batch["zone"]]
                if (state["emergency"] or batch["inspection"] == "unsafe" or batch["expires"] <= state["hour"]
                        or batch["exposure"] >= 2 or not zone["sensor"] or zone["temperature"] > PRODUCTS[batch["product"]]["risk_c"]
                        or any(point["c"] is None for point in batch["temperature_history"])):
                    raise RuleError("Temperature exposure, expiration, measurement gaps or failed QA block release.")
                batch["documentation"] = "Simulated supervisor QA release"
            if status == "unsafe" and not batch.get("waste_recorded"):
                state["metrics"]["waste_raw_equivalent"] += batch["quantity"] * PRODUCTS[batch["product"]]["raw"]
                batch["waste_recorded"] = True
            if batch["inspection"] == "unsafe" and status != "unsafe":
                raise RuleError("A failed or expired batch must proceed through disposal review.")
            batch["inspection"] = status
            return {"batch": key, "status": status}
        return self.mutate(session, "batch quality review", command)

    def execute_recovery(self, state, result, payload):
        match = next((r for r in result["recovery"] if r["batch"] == payload["batch"] and r["action"] == payload["action"]), None)
        if not match or match["quantity"] < payload["quantity"]:
            raise RuleError("That batch no longer qualifies for the approved recovery.")
        batch = market.private_batch(state, payload["batch"])
        count = payload["quantity"]
        action = match["action"]
        net = round(match["net"] * count / match["quantity"], 2)
        if "conversion" in action:
            if result["production"]["raw_shortage"] or result["climate"]["risk_zones"]:
                raise RuleError("Production or cold-chain constraints take priority over conversion.")
            product = action.split()[0]
            item = PRODUCTS[product]
            made = int(count / item["raw"])
            if not made:
                raise RuleError("Insufficient raw material for conversion.")
            raw = math.ceil(made * item["raw"])
            plant = COMPANIES[state["company"]]
            capacity = int(plant["capacity"] * state["scenario"]["capacity"] * (.80 if state["scenario"]["efficiency"] < .5 else 1))
            cold = state["zones"]["cold"]
            if (made > capacity - state["day_produced"] or inventory(state) - raw + made > plant["storage"]
                    or cold["temperature"] > ZONES["cold"]["limit"] or not cold["sensor"]):
                raise RuleError("Conversion exceeds safe processing or cold-storage capacity.")
            batch["quantity"] -= raw
            add_batch(state, product, made)
            state["day_produced"] += made
            state["day_raw_used"] += raw
            energy = made * item["energy"]
            state["metrics"]["energy_kwh"] += energy
            state["metrics"]["process_kwh"] += energy
            state["metrics"]["energy_cost"] += energy * state["scenario"]["electricity"]
            net = round(-made * item["cost"], 2)
        else:
            batch["quantity"] -= count
            if action == "disposal" and not batch.get("waste_recorded"):
                state["metrics"]["waste_raw_equivalent"] += count * PRODUCTS[batch["product"]]["raw"]
        state["finance_cents"] += round(net * 100)
        state["metrics"]["recovery_revenue"] += net
        return {"quantity": count, "net": net, "batch": batch["id"]}

    def review_trade(self, session, key, approve):
        # Reload after settlement so the initiating company never overwrites inventory or finance updates.
        def command(conn, state):
            company = state["company"]
            if approve and state["emergency"]:
                raise RuleError("The simulation emergency stop is active.")
            def persist(connection, updated):
                if updated["company"] == company:
                    state.update(updated)
                else:
                    self.finish_trade_decision(updated, key, "complete")
                save_state(connection, updated)
            status = market.trade_review(conn, company, key, approve, load_state, persist)
            self.finish_trade_decision(state, key, status)
            trade = conn.execute("SELECT buyer,seller FROM trade WHERE id=?", (key,)).fetchone()
            other = next(c for c in trade if c != company)
            if status in {"complete", "rejected"}:
                counterpart = load_state(conn, other)
                self.finish_trade_decision(counterpart, key, status)
                self.refresh(conn, counterpart)
                save_state(conn, counterpart)
            audit(conn, other, "marketplace", "counterparty review", {"trade": key, "status": status})
            return {"trade": key, "status": status}
        return self.mutate(session, "trade review", command)

    @staticmethod
    def finish_trade_decision(state, key, status):
        for decision in state["decisions"]:
            if decision.get("execution") == key and decision["status"] == "awaiting counterparty":
                decision["status"] = "executed" if status == "complete" else status

    def refresh_weather(self, session, include_history):
        company = session["company"]
        with connect(self.path) as conn:
            location = load_state(conn, company)["scenario"]["location"]
        try:
            data = external.weather(location)
        except (OSError, ValueError, KeyError, TypeError):
            data = None
        if data and include_history:
            try:
                data["archive"] = external.archive(location)
            except (OSError, ValueError, KeyError, TypeError):
                pass
        def command(conn, state):
            if state["scenario"]["location"] != location:
                raise RuleError("The weather location changed during refresh.")
            if data:
                if not data["archive"] and state["weather"] and state["weather"]["location"] == location:
                    data["archive"] = state["weather"]["archive"]
                state["weather"] = {**data, "simulation_hour": state["hour"]}
            elif state["weather"]:
                state["weather"]["refresh_failed"] = True
            state["use_weather"] = True
            return {"status": "available" if data else "fallback", "location": location}
        return self.mutate(session, "weather refresh", command)
