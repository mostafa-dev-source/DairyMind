
"""Post-inference evaluation only. This module never returns rows to planning."""
from datetime import date, timedelta

import numpy as np

from .industrial360 import FIELDS, read_rows, unique, validate_cohort
from .simulation import RuleError
from .waste_forecast import score

def score_holdout(dataset, frozen_forecasts):
    target_days = [(date.fromisoformat(dataset.last) + timedelta(days=i + 1)).isoformat()
                   for i in range(dataset.manifest["holdout_days"])]
    for item in frozen_forecasts["targets"].values():
        if set(item["products"]) != set(dataset.products) or any(
            [point["day"] for point in product["daily"]] != target_days for product in item["products"].values()
        ):
            raise RuleError("Freeze complete 30-day forecasts before evaluation.")
    path = dataset.root / "evaluation" / "holdout_future_30_days.csv"
    rows = read_rows(path, "holdout", FIELDS["operations"])
    unique(rows, ("date", "product_id"), "held-out operations")
    observed = {(row["date"], row["product_id"]): row for row in rows}
    if (len(rows) != dataset.manifest["counts"][path.name]
            or set(observed) != {(day, product) for day in target_days for product in dataset.products}):
        raise RuleError("The evaluation dates overlap history or are incomplete.")
    unique(rows, ("batch_id",), "held-out batches")
    for row in rows:
        if row["batch_id"] in dataset.batches:
            raise RuleError("A held-out batch also appears in the training source.")
        validate_cohort(row, dataset.products[row["product_id"]])
    results = {}
    for target, series in frozen_forecasts["targets"].items():
        truth, estimates, naive, captured = [], [], [], []
        for product, forecast in series["products"].items():
            history = [next(row[target] for row in dataset.operations[day] if row["product_id"] == product) for day in dataset.days[-7:]]
            for index, record in enumerate(forecast["daily"]):
                actual = observed[record["day"], product][target]
                truth.append(actual)
                estimates.append(record["estimate"])
                naive.append(history[index % 7])
                captured.append(record["low"] <= actual <= record["high"])
        actual_values = np.array(truth)
        results[target] = {"model": score(actual_values, estimates), "seasonal_naive": score(actual_values, naive),
                           "coverage_pct": round(100 * sum(captured) / len(captured), 2), "observations": len(truth)}
    return {"results": results, "cutoff": dataset.last, "from": target_days[0], "through": target_days[-1], "rows": len(rows),
            "source": "evaluation/holdout_future_30_days.csv", "policy": "The reader opened the holdout only after forecasts and simulated plans were frozen."}
