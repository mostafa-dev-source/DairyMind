
"""Conservative batch triage, evidence-based investigation and recovery planning."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from scipy.optimize import linprog
from scipy.sparse import coo_matrix

CAUSES = {
    "surplus": {
        "Overproduction": ("produced_l", "demand_l"),
        "Reduced customer demand": ("demand_l",),
        "Production planning mismatch": ("produced_l", "demand_l", "inventory_l"),
        "Excess opening inventory": ("inventory_l", "demand_l"),
        "Poor stock rotation": ("fefo_violation",),
        "Expiry and storage duration": ("surplus_loss_l",),
        "Distribution delay": ("distribution_delay_hours",),
        "Supplier oversupply": ("supplier_receipts_l", "produced_l"),
    },
    "spoilage": {
        "Refrigeration failure": ("refrigeration_failure",),
        "Elevated product-room temperature": ("room_c",),
        "High outside temperature": ("outside_c",),
        "Truck refrigeration problem": ("truck_failure",),
        "Power interruption": ("power_outage_hours",),
        "Contamination test failure": (),
        "Supplier quality problem": ("supplier_quality_failure",),
        "Packaging failure": ("packaging_failure",),
        "Sanitation problem": ("sanitation_failure",),
        "Handling problem": ("handling_failure",),
        "Long storage duration": (),
    },
}
SIGNALS = {
    "Poor stock rotation": ("shipments", "fefo_violation", "positive"),
    "Distribution delay": ("shipments", "delay_hours", "positive"),
    "Refrigeration failure": ("maintenance", "status", "fault"),
    "Truck refrigeration problem": ("shipments", "peak_c", "over_limit"),
    "Power interruption": ("power_events", "duration_hours", "positive"),
    "Contamination test failure": ("quality", "test_result", "fail"),
    "Packaging failure": ("packaging", "status", "failed"),
    "Sanitation problem": ("sanitation", "status", "failed"),
}

def linked(rows, key, cutoff):
    groups = defaultdict(list)
    for row in rows:
        if key in row and row["day"] <= cutoff:
            groups[row[key]].append(row)
    return groups

def classify(dataset, forecast):
    if not dataset.as_of:
        return {"surplus": [], "spoilage": [], "quality": [], "out_of_snapshot": 0, "forecast_linked": 0}
    cutoff = str(dataset.as_of)
    products = {row["product_id"]: row for row in dataset.tables["products"]}
    qa = linked(dataset.tables["quality"], "batch_id", cutoff)
    readings = linked(dataset.tables["telemetry"], "batch_id", cutoff)
    shipments = linked(dataset.tables["shipments"], "batch_id", cutoff)
    result = {"surplus": [], "spoilage": [], "quality": [], "out_of_snapshot": 0, "forecast_linked": 0}
    for row in dataset.tables["batches"]:
        if row["remaining_l"] <= 0:
            continue
        if row.get("observed_on") != cutoff:
            result["out_of_snapshot"] += 1
            continue
        key, product = row["batch_id"], row["product_id"]
        first = row.get("produced_on", cutoff)
        inspections = sorted((item for item in qa[key] if item["day"] >= first), key=lambda item: item["day"])
        release = inspections[-1] if inspections else {}
        conflicting = any(item["day"] == release.get("day") and item["status"] != release.get("status") for item in inspections)
        failed_test = any(item.get("test_result") == "fail" for item in inspections)
        batch_readings = [item for item in readings[key] if item["day"] >= first]
        temps = [item["max_c"] for item in batch_readings]
        temps += [item["peak_c"] for item in shipments[key] if item["day"] >= first and "peak_c" in item]
        limit = products.get(product, {}).get("max_storage_c")
        peak = max(temps, default=None)
        expiry = row.get("expires_on")
        days_left = (date.fromisoformat(expiry) - dataset.as_of).days if expiry else None
        rejected = release.get("status") in {"rejected", "unsafe"}
        if (days_left is not None and days_left <= 0) or (rejected and not conflicting):
            branch = "spoilage"
            evidence = "Expired at the dataset cutoff." if days_left is not None and days_left <= 0 else "The latest dated inspection records rejection."
        elif conflicting or failed_test:
            branch, evidence = "quality", "Quality records indicate a failed test or conflicting release states."
        elif (not row.get("produced_on") or not expiry or peak is None or limit is None
                or not any(item["day"] == cutoff for item in batch_readings)
                or release.get("status") != "released" or not release.get("documentation")
                or release.get("test_result") == "fail" or peak > limit):
            branch, evidence = "quality", "Release, shelf-life or temperature evidence is incomplete or exceeds the reported product limit."
        elif row.get("surplus_l", 0) > 0:
            branch, evidence = "surplus", "Reported surplus with dated release documentation and observed temperatures within the supplied limit."
        else:
            continue  # Released working stock stays with production.
        linked_model = forecast["targets"].get("waste_l", {}).get("products", {}).get(product)
        projected = next((item["day"] for item in linked_model["daily"] if item["estimate"] > 0), None) if linked_model else None
        affected_date = None
        if branch == "spoilage":
            affected_date = str(min(date.fromisoformat(expiry), dataset.as_of)) if days_left is not None and days_left <= 0 else release.get("day")
        elif days_left is not None and 0 < days_left <= forecast["horizon"]:
            affected_date = expiry
        elif branch == "surplus" and projected:
            affected_date = projected
        forecast_linked = projected is not None and branch != "spoilage"
        result["forecast_linked"] += int(forecast_linked)
        result[branch].append({
            **row, "evidence": evidence, "days_left": days_left, "peak_c": peak, "limit_c": limit,
            "inspection_id": release.get("inspection_id"), "candidate_date": affected_date, "forecast_linked": forecast_linked,
            "candidate_basis": "Recorded disposition" if branch == "spoilage" else "Expiry or product-level forecast; batch risk is a screening result.",
            "at_risk_l": row["surplus_l"] if branch == "surplus" else row["remaining_l"],
        })
    return result

def root_causes(dataset):
    cutoff = str(dataset.as_of or date.min)
    daily = defaultdict(list)
    for row in dataset.tables["daily"]:
        daily[row["product_id"]].append(row)
    products = {item["product_id"]: item for item in dataset.tables["products"]}
    evidence = {branch: {label: {"checked": 0, "matched": 0, "with_l": [], "without_l": [], "examples": []}
                         for label in causes} for branch, causes in CAUSES.items()}
    hypotheses = {}

    def check(branch, label, result, row):
        if result is None:
            return
        item = evidence[branch][label]
        item["checked"] += 1
        item["matched"] += int(result)
        volume = row.get("spoilage_l" if branch == "spoilage" else "surplus_l")
        if volume is not None:
            item["with_l" if result else "without_l"].append(volume)
        recorded = row.get("recorded_cause", "")
        if result and (volume is None or volume > 0) and len(item["examples"]) < 3:
            item["examples"].append(f"{row['day']} · {row['product_id']}" + (f" · {recorded}" if recorded else ""))

    for product, rows in daily.items():
        previous = []
        limit = products.get(product, {}).get("max_storage_c")
        for row in rows:
            expected = median(previous[-14:]) if len(previous) >= 7 else None
            produced, demand, inventory, receipts = (row.get(key) for key in ("produced_l", "demand_l", "inventory_l", "supplier_receipts_l"))
            if demand is not None:
                previous.append(demand)
            positive = lambda key: row[key] > 0 if key in row else None
            checks = {
                "Overproduction": produced > demand if None not in (produced, demand) else None,
                "Reduced customer demand": demand < .85 * expected if demand is not None and expected is not None else None,
                "Production planning mismatch": produced + inventory > demand and produced > demand if None not in (produced, demand, inventory) else None,
                "Excess opening inventory": inventory > .35 * demand if None not in (inventory, demand) else None,
                "Poor stock rotation": positive("fefo_violation"),
                "Expiry and storage duration": positive("surplus_loss_l"),
                "Distribution delay": positive("distribution_delay_hours"),
                "Supplier oversupply": receipts > 1.12 * produced if None not in (receipts, produced) and produced > 0 else None,
            }
            for label, match in checks.items():
                check("surplus", label, match, row)
            checks = {
                "Refrigeration failure": positive("refrigeration_failure"),
                "Elevated product-room temperature": row["room_c"] > limit if limit is not None and "room_c" in row else None,
                "High outside temperature": row["outside_c"] > 40 if "outside_c" in row else None,
                "Truck refrigeration problem": positive("truck_failure"),
                "Power interruption": positive("power_outage_hours"),
                "Supplier quality problem": positive("supplier_quality_failure"),
                "Packaging failure": positive("packaging_failure"),
                "Sanitation problem": positive("sanitation_failure"),
                "Handling problem": positive("handling_failure"),
            }
            for label, match in checks.items():
                check("spoilage", label, match, row)

    batches = {item["batch_id"]: item for item in dataset.tables["batches"]}
    for branch in CAUSES:
        findings = []
        for label in CAUSES[branch]:
            item = evidence[branch][label]
            event_rows = []
            event_checked = 0
            mapping = SIGNALS.get(label)
            if mapping:
                table, field, expected = mapping
                for row in dataset.tables[table]:
                    if row["day"] > cutoff or field not in row:
                        continue
                    value = row[field]
                    if table == "quality" and value not in {"pass", "fail"}:
                        continue
                    if expected == "over_limit":
                        limit = products.get(batches.get(row["batch_id"], {}).get("product_id"), {}).get("max_storage_c")
                        if limit is None:
                            continue
                        hit = value > limit
                    else:
                        hit = value > 0 if expected == "positive" else value == expected
                    event_checked += 1
                    if hit:
                        key = next(iter(row.values()), "")
                        record = next((value for name, value in row.items() if name in {"inspection_id", "shipment_id", "maintenance_id", "event_id"}), key)
                        event_rows.append(f"{row['day']} · {record}")
            if label == "Long storage duration":
                for batch in batches.values():
                    expiry, observed = batch.get("expires_on"), batch.get("observed_on")
                    if expiry and observed and observed <= cutoff:
                        event_checked += 1
                        if expiry <= observed and batch["remaining_l"] > 0:
                            event_rows.append(f"{observed} · {batch['batch_id']}")
            with_l, without_l = item.pop("with_l"), item.pop("without_l")
            lift = round(sum(with_l) / len(with_l) - sum(without_l) / len(without_l), 2) if len(with_l) >= 3 and len(without_l) >= 3 else None
            findings.append({
                "name": label, **item, "event_records": len(event_rows), "event_checked": event_checked,
                "loss_difference_l": lift, "supported": bool(item["checked"] or event_checked),
                "examples": event_rows[:3] + item["examples"],
            })
        hypotheses[branch] = sorted(findings, key=lambda item: (-(item["matched"] + item["event_records"]), item["name"]))
    return hypotheses

def prevention(dataset, forecast, findings, batches):
    actions = []
    final_date = str(dataset.as_of) if dataset.as_of else ""
    active = [item for item in dataset.tables["daily"] if item["day"] == final_date and all(key in item for key in ("produced_l", "demand_l", "surplus_l"))]
    excess = sum(min(row["surplus_l"], max(0, row["produced_l"] - row["demand_l"])) for row in active)
    if excess > 0:
        actions.append({"title": "Review the next production order", "evidence": f"{len(active)} product records with output, demand and surplus at the cutoff.",
                        "quantity_l": round(excess, 2), "basis": "Maximum initial review volume is the lower of reported surplus and production above demand. Check outstanding orders before changing the schedule."})
    expiring = [row for row in batches["surplus"] if row["days_left"] is not None and row["days_left"] <= forecast["horizon"]]
    if expiring:
        actions.append({"title": "Prioritize earlier expiry", "evidence": f"{len(expiring)} released surplus batches expire within the forecast window.",
                        "quantity_l": round(sum(row["at_risk_l"] for row in expiring), 2),
                        "basis": "Use first-expiry-first-out after QA release and demand confirmation."})
    interventions = {
        "Refrigeration failure": "Inspect refrigeration and protect cold storage",
        "Truck refrigeration problem": "Review truck refrigeration before dispatch",
        "Power interruption": "Review backup power and incident response",
        "Packaging failure": "Inspect package integrity and equipment",
        "Sanitation problem": "Review the sanitation incident records",
        "Supplier quality problem": "Escalate documented supplier quality exceptions",
        "Contamination test failure": "Escalate linked test results to quality staff",
        "Handling problem": "Review batch handling records",
    }
    for evidence in findings["spoilage"]:
        quantity = evidence["event_records"] or evidence["matched"]
        if evidence["name"] in interventions and quantity:
            actions.append({"title": interventions[evidence["name"]], "evidence": f"{quantity} matching historical observations or linked incident records.",
                            "quantity_l": None, "basis": "Confirm current equipment and approved quality procedures before intervention."})
    if batches["quality"]:
        actions.append({"title": "Hold unresolved material for quality review", "evidence": f"{len(batches['quality'])} current batches with missing or conflicting evidence.",
                        "quantity_l": round(sum(batch["remaining_l"] for batch in batches["quality"]), 2),
                        "basis": "Obtain the missing records and a physical QA disposition. This run cannot release a batch."})
    return {"actions": actions, "verified_savings": None}

def allocate(dataset, branches):
    routes = dataset.tables["recovery_routes"]
    candidates = sorted(branches["surplus"] + branches["spoilage"], key=lambda batch: (batch.get("expires_on", "9999"), batch["batch_id"]))
    if not dataset.currency or not routes or not candidates:
        return {"lines": [], "status": "insufficient", "excluded_pairs": 0, "currency": dataset.currency,
                "reason": "A current eligible batch, currency and a documented route with terms are required."}
    spoilage = {batch["batch_id"] for batch in branches["spoilage"]}
    edges = []
    for candidate_index, batch in enumerate(candidates[:250]):
        for route_index, route in enumerate(routes[:200]):
            if route["product_id"] != batch["product_id"] or route["capacity_l"] <= 0:
                continue
            disposal = route["channel"] == "disposal"
            net = route["revenue_per_l"] - route["cost_per_l"]
            spoiled = batch["batch_id"] in spoilage
            accepted = route.get("accepted_class")
            if spoiled:
                industrial = route["channel"] == "industrial" and accepted == "spoiled" and route.get("nonfood_only") == 1
                if accepted == "surplus" or not (disposal or industrial):
                    continue
            elif disposal or accepted == "spoiled" or (route.get("nonfood_only") and route["channel"] != "industrial") or (
                not batch["days_left"] or route["lead_days"] >= batch["days_left"] or net <= 0
            ):
                continue
            edges.append((candidate_index, route_index, net, spoiled))
    if not edges:
        return {"lines": [], "status": "skipped", "excluded_pairs": 0, "currency": dataset.currency,
                "reason": "No route passed product, disposition, capacity, economics and shelf-life checks."}
    constraints = len(candidates[:250])
    bounds = [row["at_risk_l"] for row in candidates[:250]] + [row["capacity_l"] for row in routes[:200]]
    rows, cols, values = [], [], []
    for idx, (batch_idx, route_idx, _net, _spoiled) in enumerate(edges):
        rows.extend((batch_idx, constraints + route_idx))
        cols.extend((idx, idx))
        values.extend((1., 1.))
    prioritize_disposition = max(abs(edge[2]) for edge in edges) + 1
    result = linprog([-(net + (prioritize_disposition if spoiled else 0)) for _, _, net, spoiled in edges],
                     A_ub=coo_matrix((values, (rows, cols)), shape=(len(bounds), len(edges))).tocsc(),
                     b_ub=bounds, bounds=(0, None), method="highs", options={"time_limit": 8.})
    if not result.success:
        return {"lines": [], "status": "failed", "excluded_pairs": 0, "currency": dataset.currency,
                "reason": "The allocation solver could not produce a feasible plan within its run limit."}
    lines = []
    for (batch_idx, route_idx, net, spoiled), quantity in zip(edges, result.x):
        liters = int((float(quantity) + 1e-8) * 100) / 100
        if liters <= 0:
            continue
        batch, route = candidates[batch_idx], routes[route_idx]
        lines.append({"batch_id": batch["batch_id"], "product_id": batch["product_id"],
                      "route": route.get("name", route["route_id"]), "channel": route["channel"], "route_id": route["route_id"],
                      "quantity_l": liters, "lead_days": route["lead_days"], "documentation": route["documentation"],
                      "revenue": round(liters * route["revenue_per_l"], 2), "cost": round(liters * route["cost_per_l"], 2),
                      "net": round(liters * net, 2), "disposal": route["channel"] == "disposal", "material_class": "spoiled" if spoiled else "surplus"})
    return {"lines": lines, "status": "completed" if lines else "skipped", "currency": dataset.currency,
            "excluded_pairs": max(0, len(candidates) * len(routes) - min(250, len(candidates)) * min(200, len(routes))),
            "reason": "Allocations use documented product, material class, route terms and capacity. Industrial routes for spoiled stock require explicit nonfood acceptance and operational qualification."}

def financial(dataset_summary, prediction, mitigation, recovery, decision):
    currency = dataset_summary.get("currency")
    exposure = prediction.get("exposure", {"range": None, "products": [], "partial": False})
    lines = recovery.get("lines", [])
    scenario = None
    if lines and currency:
        revenue = round(sum(entry["revenue"] for entry in lines), 2)
        cost = round(sum(entry["cost"] for entry in lines), 2)
        scenario = {"revenue": revenue, "cost": cost, "net": round(revenue - cost, 2),
                    "quantity_l": round(sum(entry["quantity_l"] for entry in lines), 2)}
    portfolio = mitigation.get("portfolio")
    reference = next((case for case in portfolio["cases"] if case["id"] == portfolio["reference"]), None) if portfolio else None
    exposure_horizon = prediction["targets"].get("waste_l", {}).get("horizon", prediction["horizon"])
    return {
        "currency": currency, "source": dataset_summary.get("source"), "dataset_fingerprint": dataset_summary.get("fingerprint"),
        "forecast_exposure": exposure["range"], "valued_products": exposure["products"], "exposure_partial": exposure["partial"],
        "offered_route_scenario": scenario, "approved_route_scenario": scenario if decision.get("answer") == "approve" else None,
        "decision": decision, "verified_savings": None, "actual_transactions": 0, "prevention_actions": len(mitigation.get("actions", [])),
        "portfolio": portfolio,
        "reference_impact": {key: reference[key] for key in ("id", "cost_savings", "contribution_change", "baseline", "assisted")} if reference else None,
        "remaining_current_stock_l": recovery.get("after_proposed_routes_l" if decision.get("answer") == "approve" else "current_stock_l"),
        "approved_lines": lines if decision.get("answer") == "approve" else [],
        "method": [
            f"Exposure uses {exposure_horizon}-day predicted losses multiplied by the most recent supplied cost per liter within 30 days.",
            "Route economics sum documented, capacity-checked allocations. Revenue minus route cost is an estimated net value.",
            "Forecast exposure and route economics use different scopes. They are not subtracted as savings.",
            "Workflow approval records a planning decision. Physical disposition and trade remain subject to separate operational controls.",
        ],
    }
