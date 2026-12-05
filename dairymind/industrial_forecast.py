
"""Historical-only fitted forecasts and observational risk diagnostics."""
import math
from collections import Counter
from functools import lru_cache
from statistics import median, quantiles

from sklearn.ensemble import RandomForestRegressor

from .industrial360 import group
from .waste_forecast import compare_product

HORIZON = 30
TARGETS = {"total_loss_kg": "Total milk loss", "surplus_kg": "Closing surplus", "spoiled_kg": "Spoilage",
           "demand_kg": "Customer demand"}
FEATURES = ("demand_kg", "produced_kg", "ambient", "room", "truck", "power")
RISK_FEATURES = ("ambient", "room", "truck", "power")

def risk_vector(environment):
    return [environment[key] for key in RISK_FEATURES]

@lru_cache(maxsize=3)
def fit_forecasts(dataset):
    products = group(dataset.tables["operations"], "product_id")
    model_inputs = {
        key: [{**row, "day": row["date"], **dataset.environment(row)} for row in sorted(rows, key=lambda item: item["date"])]
        for key, rows in products.items()
    }
    outputs = {}
    for target, label in TARGETS.items():
        forecasts = {key: compare_product(rows, target, HORIZON, FEATURES, refit=True) for key, rows in model_inputs.items()}
        total = [
            {"day": records[0]["day"],
             **{field: round(math.fsum(item[field] for item in records), 3) for field in ("estimate", "low", "high")}}
            for records in zip(*(model["daily"] for model in forecasts.values()))
        ]
        outputs[target] = {
            "title": label, "daily": total, "products": forecasts, "partial": False, "aggregation": "30 daily cohorts",
            "summary": {field: round(math.fsum(item[field] for item in total), 3) for field in ("estimate", "low", "high")},
        }
    valuations = {field: 0. for field in ("estimate", "low", "high")}
    for key, model in outputs["total_loss_kg"]["products"].items():
        cost = dataset.products[key]["production_cost_qar_per_kg"]
        for row in model["daily"]:
            for field in valuations:
                valuations[field] += row[field] * cost
    return {
        "targets": outputs, "horizon": HORIZON, "history_end": dataset.last, "source": "industrial360", "unit": "kg",
        "unavailable": [], "unavailable_count": 0,
        "exposure": {"currency": "QAR", "range": {key: round(value, 2) for key, value in valuations.items()},
                     "products": list(dataset.products), "partial": False},
        "interval_note": "Daily envelopes use historical validation residuals. Held-out coverage is empirical. Sum of daily bounds is an exposure envelope, not a calibrated 30-day probability. Each forecast uses only the prior observed target and exogenous history at its origin. Selected models are refit on the 730 days for final inference after internal scoring.",
    }

@lru_cache(maxsize=3)
def fit_risk(dataset):
    """Observational spoilage rates under recorded equipment and ambient conditions."""
    models = {}
    for product, rows in group(dataset.tables["operations"], "product_id").items():
        eligible = [row for row in rows if row["produced_kg"] > 0]
        matrix = [risk_vector(dataset.environment(row)) for row in eligible]
        yields = [row["spoiled_kg"] / row["produced_kg"] for row in eligible]
        model = RandomForestRegressor(n_estimators=48, min_samples_leaf=3, max_depth=8,
                                      random_state=dataset.manifest["seed"], n_jobs=1)
        models[product] = model.fit(matrix, yields)
    return models

def triage(dataset, forecast):
    rows = []
    for operation in dataset.operations[dataset.last]:
        key, product = operation["batch_id"], operation["product_id"]
        batch, quality = dataset.batches[key], dataset.quality[key]
        movement = dataset.movements[key]
        rows.append({
            "batch_id": key, "product_id": product, "expires_on": batch["expiry_date"], "qa": batch["quality_status"],
            "surplus_kg": operation["surplus_kg"], "spoiled_kg": operation["spoiled_kg"],
            "uncertain_kg": operation["surplus_kg"] if batch["quality_status"] != "released" else 0.,
            "eligible_surplus_kg": operation["surplus_kg"] if batch["quality_status"] == "released" else 0.,
            "room": batch["room_id"], "truck": batch["truck_id"], "supplier": batch["supplier_id"],
            "recorded_causes": quality["recorded_spoilage_causes"].split(";"),
            "movement": movement, "max_room_c": quality["max_room_c"], "max_truck_c": quality["max_truck_c"],
            "forecast_30_day_loss_kg": round(sum(row["estimate"] for row in forecast["targets"]["total_loss_kg"]["products"][product]["daily"]), 2),
        })
    return {"day": dataset.last, "rows": rows,
            "totals": {key: round(math.fsum(row[key] for row in rows), 3)
                       for key in ("surplus_kg", "spoiled_kg", "uncertain_kg", "eligible_surplus_kg")},
            "basis": "Uncertain material is a subset of recorded surplus; the two cannot be added. Spoilage and surplus quantities come from the cohort ledger. Quality labels are synthetic."}

def investigate(dataset):
    operations = dataset.tables["operations"]
    causes = {}

    def add(group_name, key, row, amount):
        entry = causes.setdefault((group_name, key), {"name": key.replace("_", " ").capitalize(), "cohorts": 0, "associated_kg": 0., "examples": []})
        entry["cohorts"] += 1
        entry["associated_kg"] += amount
        if len(entry["examples"]) < 4:
            entry["examples"].append(row["batch_id"])

    for row in operations:
        q = dataset.quality[row["batch_id"]]
        for label in q["recorded_spoilage_causes"].split(";"):
            if label not in {"none", ""} and row["spoiled_kg"] > 0:
                add("spoilage", label, row, row["spoiled_kg"])
        label = q["recorded_surplus_cause"]
        if label != "none" and row["surplus_kg"] > 0:
            add("surplus", label, row, row["surplus_kg"])

    hot = quantiles([max(row["temperature_c"] for row in dataset.temperatures[day] if row["asset_id"] == "OUTSIDE")
                     for day in dataset.days], n=4)[-1]
    signals = {}
    for product, rows in group(operations, "product_id").items():
        previous = []
        for row in sorted(rows, key=lambda item: item["date"]):
            q = dataset.quality[row["batch_id"]]
            env = dataset.environment(row)
            temp_limit = dataset.products[product]["storage_max_c"]
            ambient_direct = env["ambient"] >= hot
            factors = {
                "Output above demand": (row["produced_kg"] > row["demand_kg"], "surplus_kg"),
                "Lower demand vs trailing 28-day median": (len(previous) >= 7 and row["demand_kg"] < median(previous[-28:]), "surplus_kg"),
                "Outside heat in historical upper quartile": (ambient_direct, "spoiled_kg"),
                "Room maximum above product assumption": (q["max_room_c"] > temp_limit, "spoiled_kg"),
                "Truck maximum above product assumption": (q["max_truck_c"] > temp_limit, "spoiled_kg"),
                "Linked refrigeration event": (bool(env["room"]), "spoiled_kg"),
                "Linked truck cooling event": (bool(env["truck"]), "spoiled_kg"),
                "Site power interruption": (bool(env["power"]), "spoiled_kg"),
                "Incoming quality flag": (bool(q["incoming_quality_failure"]), "spoiled_kg"),
                "Contamination flag": (bool(q["contamination_flag"]), "spoiled_kg"),
                "Packaging defect flag": (bool(q["packaging_defect"]), "spoiled_kg"),
                "Sanitation failure flag": (bool(q["sanitation_failure"]), "spoiled_kg"),
            }
            previous.append(row["demand_kg"])
            for signal, (exposed, target) in factors.items():
                signals.setdefault((signal, target), [[], []])[int(exposed)].append(row[target])
    associations = []
    for (label, target), (control, exposed) in signals.items():
        associations.append({"name": label, "target": target, "flagged": len(exposed), "comparison": len(control),
                             "mean_difference_kg": round(sum(exposed) / len(exposed) - sum(control) / len(control), 3) if control and exposed else None})
    return {
        "recorded": {branch: sorted((value for (kind, _), value in causes.items() if kind == branch),
                                     key=lambda item: (-item["cohorts"], item["name"])) for branch in ("surplus", "spoilage")},
        "signals": associations,
        "ambient_upper_quartile_c": hot,
        "events": dict(Counter(row["event_type"] for row in dataset.tables["equipment_events"])),
        "unsupported": ["FEFO and multi-day stock aging", "Actual distribution delays or sanitation efficacy", "Causal effects of interventions", "Continuous temperature exposure"],
        "basis": "Cause labels may co-occur, so associated kg overlap. Signal differences are observed associations without causal adjustment.",
    }
