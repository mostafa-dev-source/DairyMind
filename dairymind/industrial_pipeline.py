
"""Dataset 360 stages for the existing audited workflow runner."""
from .industrial360 import benchmark
from .industrial_forecast import fit_forecasts, investigate, triage
from .industrial_holdout import score_holdout
from .industrial_scenarios import detect, evaluate
from .simulation import RuleError

STEPS_360 = ("dataset", "prediction", "classification", "surplus", "spoilage", "quality", "thermal", "demand",
             "prevention", "benchmark", "remaining", "recovery", "approval", "report")

def run_industrial(phase):
    def complete(message):
        return lambda data: ("completed", message, data)

    dataset = phase("dataset", "Validating historical tables, cohort balances and links.", benchmark,
                    lambda data: ("completed", f"{len(data.days)} historical days validated and reconciled.", data.summary("automatic")))

    def waste_view(forecasts):
        view = {**forecasts, "targets": {key: value for key, value in forecasts["targets"].items() if key != "demand_kg"}}
        return "completed", "Three 30-day loss targets forecast from historical records.", view

    forecasts = phase("prediction", "Training historical-only models and calibrating intervals.", lambda: fit_forecasts(dataset), waste_view)
    stock = phase("classification", "Reconciling cutoff cohorts with quality records.", lambda: triage(dataset, forecasts),
                  complete("Recorded surplus, spoiled stock and unresolved QA screened."))
    findings = None
    for branch, measure in (("surplus", "surplus_kg"), ("spoilage", "spoiled_kg"), ("quality", "uncertain_kg")):
        def branch_data():
            nonlocal findings
            if findings is None:
                findings = investigate(dataset)
            return {"unit": "kg", "branch": branch, "quantity_kg": stock["totals"][measure],
                    "rows": [row for row in stock["rows"] if row[measure] > 0],
                    "causes": findings["recorded"].get(branch, []),
                    "signals": [item for item in findings["signals"] if item["target"] == measure],
                    "unsupported": findings["unsupported"], "basis": findings["basis"]}

        phase(branch, "Tracing cohort quantities and associated historical evidence.", branch_data,
              lambda data: ("decision" if branch == "quality" and data["rows"] else "completed",
                            f"{data['quantity_kg']:,.1f} kg in this branch at the cutoff.", data))

    def temperature():
        worst = max(dataset.days, key=dataset.excursions)
        return dataset.thermal(worst)

    phase("thermal", "Joining recorded room, tank, truck and ambient samples.", temperature,
          complete("3D replay starts on the historical day with the most sampled excursions."))
    phase("demand", "Preparing the 30-day demand forecast.",
          lambda: {**forecasts, "targets": {"demand_kg": forecasts["targets"]["demand_kg"]}},
          complete("Demand forecasts available. The prevention stage sizes orders under capacity and supply constraints."))
    plans, portfolio, matches = phase("prevention", "Detecting risks and comparing policies across every supported case.",
                  lambda: evaluate(dataset, forecasts, detect(dataset)),
                  lambda result: ("completed", f"{sum(case['status'] == 'evaluated' for case in result[1]['cases'])} scenarios evaluated in one run.", {
                      key: result[0][key] for key in ("alternatives", "implementation", "capacity", "planning_basis", "model_basis")
                  } | {"selected": result[0]["assisted"]["name"], "production_plan": result[0]["assisted"]["plan"], "portfolio": result[1],
                       "quality_actions": [item["name"] for item in findings["recorded"]["spoilage"]
                                           if item["name"] != "Background loss"]}))

    def compare():
        # At this point both forecast and replay objects are frozen. Only evaluation metrics cross this boundary.
        try:
            evaluation = score_holdout(dataset, forecasts)
        except (RuleError, OSError, KeyError, ValueError) as error:
            evaluation = {"error": str(error), "source": "evaluation/holdout_future_30_days.csv"}
        old, new = plans["baseline"]["financial"], plans["assisted"]["financial"]
        return {
            "evaluation": evaluation, "analogue_from": plans["analogue_from"], "analogue_through": plans["analogue_through"],
            "portfolio": portfolio,
            "prevention_cost_savings_qar": round(old["total_cost"] - new["total_cost"], 2),
            "prevention_contribution_change_qar": round(new["contribution"] - old["contribution"], 2),
            "baseline": {key: plans["baseline"][key] for key in ("name", "financial", "balance", "daily", "batches")},
            "assisted": {key: plans["assisted"][key] for key in ("name", "financial", "balance", "daily", "batches")},
        }

    phase("benchmark", "Scoring frozen forecasts on the separate future holdout and reconciling the paired replay.",
          compare, lambda value: ("insufficient" if "error" in value["evaluation"] else "completed",
                                  "Paired replay complete. Inspect the separate holdout scorecard.", value))
    phase("remaining", "Reconciling material left after prevention.",
          lambda: {"unit": "kg", "cutoff": stock["totals"], "baseline": plans["baseline"]["balance"],
                   "assisted": plans["assisted"]["balance"]},
          complete("Remaining quantities balance to production, sales and modeled losses."))
    recovery = phase("recovery", "Matching projected nonfood material to class-compatible fictional customers.",
                     lambda: {**matches, "reference": portfolio["reference"]},
                     complete("Conditional routes checked against material class, economics and daily customer capacity."))
    return {"quality_holds": sum(row["uncertain_kg"] > 0 for row in stock["rows"]),
            "prevention_actions": len(plans["assisted"]["services"]) + 1, "route_lines": len(recovery["lines"]),
            "industrial": True, "reference": portfolio["reference"]}
