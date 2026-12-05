"""Coverage and paired accounting for one automatic scenario workflow."""
from datetime import date, timedelta
from pathlib import Path

import pytest

from dairymind.industrial360 import benchmark
from dairymind.industrial_forecast import fit_forecasts
from dairymind.industrial_scenarios import detect, evaluate
from dairymind.scenario_analysis import choose_reference, interaction, select_policy
from dairymind.upload_scenarios import evaluate as evaluate_upload
from dairymind.waste_data import validate
from dairymind.waste_forecast import apply_forecasts
from dairymind.waste_investigation import allocate, classify

REQUIRED = {
    "routine", "compound_crisis", "demand_drop", "power_failure", "refrigeration_failure", "outside_heat",
    "truck_temperature", "raw_milk_shortage", "overproduction", "inventory_expiration", "supply_disruption",
    "combined_thermal_power", "combined_demand_inventory", "combined_demand_delivery",
}


@pytest.fixture(scope="module")
def industrial_run():
    dataset = benchmark()
    return dataset, evaluate(dataset, fit_forecasts(dataset), detect(dataset))


@pytest.fixture(scope="module")
def upload_document():
    daily = []
    for index in range(180):
        day = str(date(2025, 1, 1) + timedelta(days=index))
        demand = 100 + index % 7 * 3 - (24 if index % 13 == 0 else 0)
        produced = 108 + index % 5 * 4
        power = 4 if index % 9 in (0, 1) else 0
        room = int(index % 8 in (0, 1))
        truck = int(index % 11 in (0, 1))
        delay = 5 if index % 17 in (0, 1) else 0
        spoilage = 3 + power + room * 8 + truck * 6 + delay + (10 if power and room else 0)
        daily.append({"day": day, "product_id": "milk", "demand_l": demand, "produced_l": produced,
                      "spoilage_l": spoilage, "surplus_loss_l": 2, "outside_c": 24 + index % 19,
                      "power_outage_hours": power, "refrigeration_failure": room, "truck_failure": truck,
                      "distribution_delay_hours": delay, "raw_milk_allocated_l": 114 + index % 7 * 3,
                      "capacity_l": 140, "unit_cost": 2.2, "sale_price_per_l": 4.5, "disposal_cost_per_l": .15})
    return {"metadata": {"currency": "QAR"}, "daily": daily,
            "products": [{"product_id": "milk", "shelf_days": 7, "raw_milk_l_per_l": 1,
                          "max_storage_c": 5}]}


def test_detect_archived_observations_and_separate_future_assumptions():
    archive = benchmark()
    scenarios = {row["id"]: row for row in detect(archive)}
    assert REQUIRED <= set(scenarios)
    assert scenarios["routine"]["observed"] == 730
    assert scenarios["refrigeration_failure"]["observed"] == sum(
        row["event_type"] == "refrigeration_failure" for row in archive.tables["equipment_events"]
    )
    assert scenarios["power_failure"]["kind"] == "hypothetical"
    assert scenarios["power_failure"]["inputs"] == {"power_outage_hours": archive.scenarios["power_failure"]["power_outage_hours"]}
    assert scenarios["inventory_expiration"]["observed"] == 0
    assert scenarios["raw_milk_shortage"]["observed"] == 0
    assert scenarios["outside_heat"]["sources"] == ["temperatures.csv", "scenarios.json"]


def test_automatic_cases_keep_holdout_outside_planning(monkeypatch):
    original = Path.open

    def deny_holdout(self, *args, **kwargs):
        assert "holdout_future_30_days" not in self.name
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_holdout)
    dataset = benchmark()
    forecasts = fit_forecasts(dataset)
    _, portfolio, _ = evaluate(dataset, forecasts, detect(dataset))
    assert REQUIRED <= {row["id"] for row in portfolio["cases"] if row["status"] == "evaluated"}
    assert all(len(row["daily_plan"]) == 30 for row in portfolio["cases"])
    assert all(line["day"] > dataset.last for row in portfolio["cases"] for line in row["daily_plan"])


def test_combined_risks_are_joint_replays_with_conserved_material(industrial_run):
    archive, (_, portfolio, _) = industrial_run
    by_key = {row["id"]: row for row in portfolio["cases"]}
    compound = by_key["compound_crisis"]
    assert compound["inputs"] == {key: value for key, value in archive.scenarios["compound_crisis"].items() if key != "id"}
    for policy in ("baseline", "assisted"):
        losses = {key: item[policy]["loss"] for key, item in by_key.items()}
        assert compound["interaction"][policy] == interaction(compound, losses)
        assert abs(compound["interaction"][policy]) > 0
        for item in by_key.values():
            balance = item[policy]["balance"]
            assert balance["produced_kg"] == pytest.approx(
                balance["sold_kg"] + balance["surplus_kg"] + balance["spoiled_kg"], abs=.003)
            assert 0 <= balance["expiry_exposure_kg"] <= balance["surplus_kg"]
    assert by_key["inventory_expiration"]["baseline"]["loss"] == by_key["routine"]["baseline"]["loss"]
    assert by_key["inventory_expiration"]["baseline"]["balance"]["expiry_exposure_kg"] > 0


def test_decision_minimizes_worst_regret_across_cases():
    scores = {"Strong in one case": {"routine": 100, "stress": 0},
              "Best in stress": {"routine": 65, "stress": 105},
              "Robust": {"routine": 84, "stress": 90}}
    choice, ranking = select_policy(scores)
    assert choice == "Robust"
    assert ranking[0]["max_regret"] == 16
    assert ranking[0]["regret_by_case"] == {"routine": 16, "stress": 15}


def test_reference_accounting_uses_selected_policy_and_no_scenario_sum(industrial_run):
    _, (replay, portfolio, routes) = industrial_run
    cases = portfolio["cases"]
    reference = choose_reference(cases, {row["id"]: row["baseline"]["loss"] for row in cases})
    assert portfolio["reference"] == reference
    assert replay["assisted"]["name"] == portfolio["policy_ranking"][0]["policy"]
    row = next(item for item in cases if item["id"] == reference)
    assert row["cost_savings"] == pytest.approx(
        replay["baseline"]["financial"]["total_cost"] - replay["assisted"]["financial"]["total_cost"], abs=.01)
    assert row["cost_savings"] != pytest.approx(sum(item["cost_savings"] for item in cases), abs=.01)
    for item in cases:
        chosen = next(option for option in item["policy_outcomes"] if option["policy"] == portfolio["selected_policy"])
        assert chosen["contribution"] == item["assisted"]["financial"]["contribution"]
        assert portfolio["policy_ranking"][0]["regret_by_case"][item["id"]] == pytest.approx(
            max(option["contribution"] for option in item["policy_outcomes"]) - chosen["contribution"], abs=.01)
        for policy in ("baseline", "assisted"):
            summary = item[policy]
            inputs = summary["financial_inputs"]
            assert summary["financial"]["production"] == pytest.approx(sum(
                product["cost_per_kg"] * product["produced_kg"] for product in inputs["products"].values()), abs=.01)
            assert summary["financial"]["disposal"] == pytest.approx(sum(
                (day["surplus_kg"] + day["spoiled_kg"]) * day["tariff"] for day in inputs["disposition"]), abs=.01)
        assert item["recovery"]["quantity"] <= item["assisted"]["balance"]["spoiled_kg"] + .001
    assert routes["totals"]["quantity_kg"] == row["recovery"]["quantity"]
    assert routes["actual_transactions"] == 0


def test_upload_discovers_joint_stress_and_uses_supplied_terms(upload_document):
    dataset = validate(upload_document, "uploaded")
    prediction = apply_forecasts(dataset)
    assert prediction["targets"]["demand_l"]["horizon"] == 30
    portfolio = evaluate_upload(dataset, prediction)
    cases = {item["id"]: item for item in portfolio["cases"]}
    assert REQUIRED <= {key for key, item in cases.items() if item["status"] == "evaluated"}
    assert portfolio["rate_validation"]["milk"]["test_rows"] >= 30
    assert portfolio["rate_validation"]["milk"]["test_start"] < dataset.as_of.isoformat()
    assert portfolio["regret_unit"] == "QAR"
    assert cases["power_failure"]["inputs"]["power_outage_hours"] == 4
    compound = cases["combined_thermal_power"]
    assert abs(compound["interaction"]["baseline"]) > 0
    assert compound["baseline"]["balance"]["spoiled"] > cases["routine"]["baseline"]["balance"]["spoiled"]
    for item in cases.values():
        assert len(item["daily_plan"]) == 30
        balance = item["assisted"]["balance"]
        assert balance["produced"] == pytest.approx(balance["sold"] + balance["spoiled"] + balance["surplus"], abs=.002)
    for lines in portfolio["ledger"].values():
        for row in lines:
            assert row["production"] == pytest.approx(row["produced"] * row["unit_cost"])
            assert row["sales"] == pytest.approx(row["sold"] * row["sale_price_per_l"])
            assert row["disposal"] == pytest.approx((row["surplus"] + row["spoiled"]) * row["disposal_cost_per_l"])
    reference = cases[portfolio["reference"]]
    assert reference["assisted"]["financial"]["implementation"] is None
    assert reference["cost_savings"] == pytest.approx(
        reference["baseline"]["financial"]["priced_operating_cost"] - reference["assisted"]["financial"]["priced_operating_cost"], abs=.01)


def test_missing_upload_terms_allow_volume_analysis_without_invented_finance(upload_document):
    rows = [{key: value for key, value in row.items() if key not in {"sale_price_per_l", "disposal_cost_per_l", "unit_cost"}}
            for row in upload_document["daily"]]
    dataset = validate({**upload_document, "daily": rows}, "uploaded")
    portfolio = evaluate_upload(dataset, apply_forecasts(dataset))
    assert portfolio["reference"]
    assert portfolio["regret_unit"] == "L-eq"
    assert all(case["cost_savings"] is None and case["assisted"]["exposure"] is None for case in portfolio["cases"])
    cutoff = "2025-01-01"
    sparse = validate({"daily": [{"day": cutoff, "product_id": "milk", "power_outage_hours": 3}]}, "uploaded")
    limited = evaluate_upload(sparse, apply_forecasts(sparse))
    power = next(case for case in limited["cases"] if case["id"] == "power_failure")
    assert power["status"] == "insufficient" and power["observed"] == 1
    assert limited["reference"] is None


def test_uploaded_industrial_routes_check_class_nonfood_documentation_and_capacity():
    data = validate({
        "metadata": {"as_of": "2025-04-10", "currency": "QAR"},
        "batches": [{"batch_id": "expired", "product_id": "milk", "remaining_l": 8, "expires_on": "2025-04-10", "observed_on": "2025-04-10"},
                    {"batch_id": "held", "product_id": "milk", "remaining_l": 10, "observed_on": "2025-04-10"}],
        "recovery_routes": [{"route_id": key, "channel": channel, "accepted_class": "spoiled", "nonfood_only": nonfood,
                             "product_id": "milk", "capacity_l": cap, "lead_days": 0, "revenue_per_l": price,
                             "cost_per_l": .1, "documentation": "Conditional acceptance of characterized material"}
                            for key, channel, nonfood, cap, price in (
                                ("qualified", "industrial", 1, 5, 1), ("unspecified", "industrial", 0, 20, 2),
                                ("food", "human", 0, 20, 2), ("residual", "disposal", 1, 20, 0))],
    }, "uploaded")
    result = allocate(data, classify(data, {"horizon": 30, "targets": {}}))
    assert {line["route_id"]: line["quantity_l"] for line in result["lines"]} == {"qualified": 5, "residual": 3}
    assert {line["batch_id"] for line in result["lines"]} == {"expired"}
