
from collections import defaultdict
from pathlib import Path

import pytest

from dairymind.industrial360 import ROOT, benchmark
from dairymind.industrial_forecast import fit_forecasts, investigate, triage
from dairymind.industrial_holdout import score_holdout
from dairymind.industrial_plan import financial_lines, recovery_matches, simulate
from conftest import login, snapshot

@pytest.fixture(scope="module")
def industrial():
    data = benchmark()
    return data

@pytest.fixture(scope="module")
def forecast_360(industrial):
    return fit_forecasts(industrial)

@pytest.fixture(scope="module")
def compound(industrial, forecast_360):
    return simulate(industrial, forecast_360, industrial.scenarios["compound_crisis"])

def test_archive_manifest_all_historical_records_and_synthetic_status(industrial):
    assert len(tuple(ROOT.rglob("*.*"))) == 16
    assert len(industrial.file_hashes) == 15
    assert all("holdout" not in name for name in industrial.file_hashes)
    assert len(industrial.days) == 730 and industrial.last == "2025-12-30"
    assert sum(len(rows) for rows in industrial.tables.values()) == 59238
    assert len(industrial.tables["temperatures"]) == 40880
    assert all(row["quality_status"] in {"hold", "review_required"} for row in industrial.batches.values())
    assert all(row["verified_real_buyer"] == "no" for row in industrial.tables["customers"])

def test_inference_and_replay_never_open_holdout(monkeypatch, industrial):
    original = Path.open
    def deny_holdout(path, *args, **kwargs):
        assert "holdout" not in path.name
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", deny_holdout)
    fit_forecasts.cache_clear()
    frozen = fit_forecasts(industrial)
    plan = simulate(industrial, frozen, industrial.scenarios["demand_drop"])
    assert all(model["splits"]["test_end"] == industrial.last and model["splits"]["train_end"] < model["splits"]["validation_end"]
               for measure in frozen["targets"].values() for model in measure["products"].values())
    assert plan["baseline"]["balance"]["demand_kg"] == plan["assisted"]["balance"]["demand_kg"]
    assert plan["assisted"]["daily"][0]["day"] > industrial.last
    assert plan["assisted"]["daily"][0]["analogue"] <= industrial.last

def test_frozen_forecasts_score_external_holdout_with_baseline(industrial, forecast_360):
    evaluation = score_holdout(industrial, forecast_360)
    assert evaluation["from"] == "2025-12-31" and evaluation["through"] == "2026-01-29"
    assert evaluation["rows"] == 90
    assert {"demand_kg", "total_loss_kg", "surplus_kg", "spoiled_kg"} == set(evaluation["results"])
    assert all(values["observations"] == 90 and 0 <= values["coverage_pct"] <= 100 for values in evaluation["results"].values())
    assert evaluation["results"]["demand_kg"]["model"]["mae"] > 0
    assert evaluation["results"]["demand_kg"]["seasonal_naive"]["rmse"] >= evaluation["results"]["demand_kg"]["seasonal_naive"]["mae"]
    assert all(item["low"] <= item["estimate"] <= item["high"]
               for target in forecast_360["targets"].values() for item in target["daily"])

def test_quality_and_all_temperature_assets_are_reported(industrial, forecast_360):
    stock = triage(industrial, forecast_360)
    assert stock["totals"]["surplus_kg"] == 405
    assert stock["totals"]["spoiled_kg"] == 28
    assert stock["totals"]["uncertain_kg"] == stock["totals"]["surplus_kg"]
    assert stock["totals"]["eligible_surplus_kg"] == 0
    thermal = industrial.thermal(max(industrial.days, key=industrial.excursions))
    assert len(thermal["samples"]) == 56
    assert {row["asset_id"] for row in thermal["samples"]} == set(industrial.assets)
    assert thermal["excursions"] > 0 and industrial.assets["OUTSIDE"]["temperature_limit_c"] is None
    findings = investigate(industrial)
    assert any(entry["name"] == "Contamination" for entry in findings["recorded"]["spoilage"])
    assert any(entry["name"] == "Production exceeds sales" for entry in findings["recorded"]["surplus"])

def test_equivalent_replay_inventory_conservation_and_cash_reconciliation(compound):
    baseline, ai = compound["baseline"], compound["assisted"]
    assert len(ai["plan"]) == 90
    assert all(row["required_kg"] >= row["demand_kg"] and row["simulated_produced_kg"] <= row["planned_kg"] + 1e-6 for row in ai["plan"])
    for left, right in zip(baseline["daily"], ai["daily"], strict=True):
        for key in ("demand_kg", "raw_available_l", "analogue", "electricity", "routine_transport", "maintenance"):
            assert left[key] == right[key]
        for row in (left, right):
            assert row["produced_kg"] == pytest.approx(row["sold_kg"] + row["surplus_kg"] + row["spoiled_kg"], abs=1e-7)
            assert row["raw_l"] <= row["raw_available_l"] + 1e-7
            assert row["produced_kg"] <= compound["capacity"]["total_kg"] + 1e-7
    for policy in (baseline, ai):
        totals = policy["financial"]
        assert totals["contribution"] == pytest.approx(totals["revenue"] - totals["total_cost"], abs=.011)
        assert totals["production"] == pytest.approx(sum(row["produced_kg"] * row["cost_per_kg"] for row in policy["batches"]), abs=.01)
    assert ai["financial"]["contribution"] == max(candidate["financial"]["contribution"] for candidate in compound["alternatives"])
    assert ai["financial"]["implementation"] == sum(service["cost_qar"] for service in compound["implementation"] if service["key"] in ai["services"])

def test_routine_and_power_profiles_keep_common_conditions(industrial, forecast_360):
    routine = simulate(industrial, forecast_360, industrial.scenarios["routine"])
    outage = simulate(industrial, forecast_360, industrial.scenarios["power_failure"])
    assert not routine["implementation"]
    assert {entry["event"] for entry in outage["implementation"]} == {"power_interruption"}
    assert outage["baseline"]["balance"]["spoiled_kg"] > routine["baseline"]["balance"]["spoiled_kg"]
    assert outage["baseline"]["balance"]["demand_kg"] == outage["assisted"]["balance"]["demand_kg"]

def test_recovery_capacity_compatibility_remaining_material_and_costs(industrial, compound):
    ai = compound["assisted"]
    recovery = recovery_matches(industrial, ai["batches"])
    customers = {row["customer_id"]: row for row in recovery["customers"]}
    days = defaultdict(float)
    for line in recovery["lines"]:
        customer = customers[line["customer_id"]]
        assert line["accepted_class"] == customer["accepted_class"] == "spoiled"
        assert customer["industry"] in {"biogas", "licensed_treatment"}
        assert line["conditional"] and not line["verified_real_buyer"]
        days[line["day"], line["customer_id"]] += line["quantity_kg"]
    assert recovery["lines"]
    assert all(amount <= customers[key[1]]["daily_capacity_kg"] + 1e-7 for key, amount in days.items())
    total = recovery["totals"]
    assert recovery["unreleased_surplus_kg"] == pytest.approx(ai["balance"]["surplus_kg"], abs=.001)
    assert total["quantity_kg"] + recovery["remaining_spoiled_kg"] == pytest.approx(ai["balance"]["spoiled_kg"], abs=.001)
    with_recovery = financial_lines(ai["daily"], ai["financial"]["implementation"], total)
    assert with_recovery["contribution"] - ai["financial"]["contribution"] == pytest.approx(total["net_incremental"], abs=.02)
    assert with_recovery["disposal"] == pytest.approx(ai["financial"]["disposal"] - total["disposal_released"], abs=.02)

def test_complete_industrial_run_and_approval_preserve_live_inventory(client):
    login(client)
    url = "/api/waste-workflow"
    previous = snapshot(client)
    assert client.post(url + "/runs?scenario=undocumented").status_code == 422
    assert client.get(url + "/industrial360/temperatures?day=2025-12-31").status_code == 409
    start = client.post(url + "/runs")
    assert start.status_code == 202
    run_path = url + "/runs/" + start.json()["id"]
    result = client.get(run_path).json()
    assert result["run"]["source"] == "industrial360"
    assert result["run"]["status"] == "review", result["events"][-2:]
    nodes = {event["node"]: event for event in result["events"]}
    portfolio = nodes["benchmark"]["data"]["portfolio"]
    assert len(portfolio["cases"]) > 11
    assert nodes["approval"]["data"]["reference"] == portfolio["reference"]
    assert nodes["benchmark"]["status"] == "completed"
    assert nodes["benchmark"]["data"]["prevention_cost_savings_qar"] == pytest.approx(
        nodes["benchmark"]["data"]["baseline"]["financial"]["total_cost"] - nodes["benchmark"]["data"]["assisted"]["financial"]["total_cost"]
    )
    assert nodes["prediction"]["seq"] < nodes["demand"]["seq"] < nodes["benchmark"]["seq"]
    assert nodes["quality"]["status"] == "decision" and "report" not in nodes
    approved = client.post(run_path + "/review", json={"answer": "approve", "notes": "Simulated scenario only"})
    assert approved.status_code == 200
    report = approved.json()["events"][-1]["data"]
    assert report["scenario"] == report["approved_plan"]["reference"] == portfolio["reference"]
    assert report["portfolio"] == portfolio
    assert len([event for event in approved.json()["events"] if event["node"] == "report" and event["status"] == "completed"]) == 1
    assert report["approved_plan"]["quality_holds"] == 3
    assert report["verified_savings"] is None and report["actual_transactions"] == 0
    assert report["ai_with_approved_conditional_recovery"]["disposal"] <= report["ai_prevention_only"]["disposal"]
    assert report["expected_cost_savings"] == pytest.approx(report["conventional"]["total_cost"] - report["ai_with_approved_conditional_recovery"]["total_cost"])
    assert len(report["ledger"]["conventional_cohorts"]) == 90
    assert snapshot(client)["finance_qar"] == previous["finance_qar"]
    assert client.post(run_path + "/review", json={"answer": "decline"}).status_code == 409
