
"""Chronologically evaluated time-series forecasts for the waste workflow."""
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .domain import SEED
from .waste_data import TARGETS

HORIZON = 7
MIN_DAYS = 70
UPLOAD_HORIZON = 30
UPLOAD_MIN_DAYS = 150
MAX_SERIES = 24
SIGNALS = (
    "produced_l", "demand_l", "inventory_l", "outside_c", "room_c",
    "truck_c", "power_outage_hours", "refrigeration_failure", "supplier_receipts_l",
)
TITLES = {
    "waste_l": "Total milk loss", "surplus_l": "Closing surplus",
    "spoilage_l": "Spoilage loss", "surplus_loss_l": "Expiry and surplus write-off",
    "demand_l": "Customer demand",
}

def vector(history, day, observed, signals=SIGNALS):
    weekly = 2 * np.pi * day.weekday() / 7
    month = 2 * np.pi * day.timetuple().tm_yday / 365.25
    return [
        history[-1], history[-7], history[-14], np.mean(history[-7:]), np.std(history[-7:]),
        np.sin(weekly), np.cos(weekly), np.sin(month), np.cos(month),
        *(observed.get(key, 0) for key in signals), *(int(key in observed) for key in signals),
    ]

def predict(model, histories, anchors, observations, horizon=HORIZON, signals=SIGNALS):
    paths = [list(values) for values in histories]
    steps = []
    for step in range(1, horizon + 1):
        estimates = [values[-7] for values in paths] if model is None else model.predict([
            vector(values, anchor + timedelta(days=step), known, signals)
            for values, anchor, known in zip(paths, anchors, observations, strict=True)
        ])
        predicted = np.maximum(0., estimates)
        for history, value in zip(paths, predicted, strict=True):
            history.append(float(value))
        steps.append(predicted)
    return np.asarray(steps).T

def score(truth, estimates):
    error = np.asarray(estimates) - truth
    total = float(truth.sum())
    return {
        "mae": round(float(np.abs(error).mean()), 3),
        "rmse": round(float(np.sqrt(np.square(error).mean())), 3),
        "wape": round(100 * float(np.abs(error).sum()) / total, 2) if total else None,
        "bias": round(float(error.mean()), 3),
    }

def compare_product(rows, target, horizon=HORIZON, signals=SIGNALS, refit=False):
    days = [date.fromisoformat(row["day"]) for row in rows]
    values = [row[target] for row in rows]
    count = len(values)
    windows = max(2, min(8, count // (5 * horizon)))
    split_test = count - horizon * windows
    split_validation = split_test - horizon * windows
    X = [vector(values[i - 14:i], days[i], rows[i - 1], signals) for i in range(14, split_validation)]
    y = values[14:split_validation]
    candidates = {
        "Seasonal naive": None,
        "Autoregressive ridge": make_pipeline(StandardScaler(), Ridge(alpha=12.)),
        "Random forest": RandomForestRegressor(n_estimators=36, max_depth=8, min_samples_leaf=3, n_jobs=1, random_state=SEED),
    }

    def evaluate(model, start, end):
        origins = range(start, end, horizon)
        actual = np.array([values[index:index + horizon] for index in origins])
        estimates = predict(model, [values[index - 14:index] for index in origins],
                            [days[index - 1] for index in origins], [rows[index - 1] for index in origins], horizon, signals)
        return actual, estimates

    evaluations, residuals = {}, {}
    for name, model in candidates.items():
        if model is not None:
            model.fit(X, y)
        observed, predicted = evaluate(model, split_validation, split_test)
        errors = np.abs(observed - predicted)
        # The small-sample upper order statistic is capped at the largest observed residual.
        rank = min(windows - 1, int(np.ceil((windows + 1) * .9)) - 1)
        radii = np.sort(errors, axis=0)[rank]
        # Pool validation residuals into a minimum width to reduce unstable, tiny lead-specific samples.
        radii = np.maximum(radii, np.quantile(errors, .9))
        residuals[name] = radii
        evaluations[name] = {"validation": score(observed, predicted)}
    winner = min(candidates, key=lambda name: evaluations[name]["validation"]["mae"])
    for name, model in candidates.items():
        actual, prediction = evaluate(model, split_test, count)
        stats = score(actual, prediction)
        stats["coverage"] = round(float(np.mean(np.abs(actual - prediction) <= residuals[name])) * 100, 2)
        stats["points"] = int(actual.size)
        evaluations[name]["test"] = stats
    best = candidates[winner]
    if best is not None and refit:
        best.fit([vector(values[i - 14:i], days[i], rows[i - 1], signals) for i in range(14, count)], values[14:])
    forecast = predict(best, [values[-14:]], [days[-1]], [rows[-1]], horizon, signals)[0]
    recent_cost = next((row["unit_cost"] for row in reversed(rows[-30:]) if "unit_cost" in row), None)
    horizon = [
        {"day": str(days[-1] + timedelta(days=step)), "estimate": round(float(value), 3),
         "low": round(max(0., float(value) - float(width)), 3), "high": round(float(value) + float(width), 3)}
        for step, (value, width) in enumerate(zip(forecast, residuals[winner]), 1)
    ]
    return {
        "selected": winner, "models": evaluations, "daily": horizon, "unit_cost": recent_cost,
        "splits": {"train_end": str(days[split_validation - 1]), "validation_end": str(days[split_test - 1]),
                   "test_end": str(days[-1]), "observations": count, "calibration_windows": windows},
        "recent": [{"day": item["day"], "actual": item[target]} for item in rows[-14:]],
    }

def value_loss(total, currency):
    values = {"estimate": 0., "low": 0., "high": 0.}
    products = total.get("products", {})
    valued = []
    for name, product in products.items():
        unit_cost = product["unit_cost"]
        if currency is None or unit_cost is None:
            continue
        valued.append(name)
        for row in product["daily"]:
            for key in values:
                values[key] += row[key] * unit_cost
    return {"currency": currency, "range": {key: round(value, 2) for key, value in values.items()} if valued else None,
            "products": valued, "partial": total.get("partial", False) or len(valued) < len(products)}

def apply_forecasts(dataset):
    uploaded = dataset.source == "uploaded"
    daily = dataset.tables["daily"]
    groups = defaultdict(dict)
    for row in daily:
        groups[row["product_id"]][date.fromisoformat(row["day"])] = row
    results, unavailable = {}, []
    for target in (*TARGETS, "demand_l") if uploaded else TARGETS:
        candidates = []
        for product, observations in groups.items():
            rows = []
            if dataset.as_of:
                anchor = dataset.as_of
                while len(rows) < 730 and target in observations.get(anchor, {}):
                    rows.append(observations[anchor])
                    anchor -= timedelta(days=1)
            candidates.append((product, rows))
        extended = uploaded and (target == "demand_l" or any(len(rows) >= UPLOAD_MIN_DAYS for _, rows in candidates))
        horizon, minimum = (UPLOAD_HORIZON, UPLOAD_MIN_DAYS) if extended else (HORIZON, MIN_DAYS)
        eligible = []
        for product, rows in candidates:
            if len(rows) >= minimum:
                eligible.append((product, list(reversed(rows))))
            else:
                unavailable.append({"product_id": product, "target": target, "available_days": len(rows),
                                    "reason": f"Requires {minimum} consecutive target days ending at the dataset cutoff."})
        eligible.sort(key=lambda series: (-len(series[1]), series[0]))
        for product, rows in eligible[MAX_SERIES:]:
            unavailable.append({"product_id": product, "target": target, "available_days": len(rows),
                                "reason": "The per-run model limit was reached."})
        products = {product: compare_product(rows, target, horizon=horizon, refit=uploaded) for product, rows in eligible[:MAX_SERIES]}
        if not products:
            continue
        combined = [
            {"day": entries[0]["day"], **{key: round(sum(row[key] for row in entries), 3) for key in ("estimate", "low", "high")}}
            for entries in zip(*(model["daily"] for model in products.values()))
        ]
        summary = combined[-1] if target == "surplus_l" else {
            key: round(sum(row[key] for row in combined), 3) for key in ("estimate", "low", "high")
        }
        results[target] = {"title": TITLES[target], "products": products, "daily": combined, "summary": summary,
                           "aggregation": f"closing stock on day {horizon}" if target == "surplus_l" else f"sum over {horizon} days",
                           "horizon": horizon, "partial": len(products) < len(groups)}
    return {"targets": results, "unavailable": unavailable[:120], "unavailable_count": len(unavailable),
            "exposure": value_loss(results.get("waste_l", {}), dataset.currency),
            "horizon": max((target["horizon"] for target in results.values()), default=UPLOAD_HORIZON if uploaded else HORIZON),
            "interval_note": (
                "Nominal 90% daily envelope from validation residuals. Held-out coverage is reported by model and product. "
                "Summed ranges are planning envelopes. Exogenous inputs use the last observed values available at each forecast origin."
            )}
