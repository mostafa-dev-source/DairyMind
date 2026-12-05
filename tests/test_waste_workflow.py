
import csv
import io
import json
from collections import defaultdict
from datetime import date, timedelta

import pytest
from openpyxl import Workbook

from dairymind.waste_data import read_dataset, validate
from dairymind.waste_demo import builtin_dataset
from dairymind.waste_forecast import apply_forecasts, compare_product
from dairymind.waste_investigation import allocate, classify
from conftest import login, snapshot

def series(multiplier=1):
    return [
        {"day": str(date(2025, 1, 1) + timedelta(days=index)), "product_id": "milk",
         "spoilage_l": multiplier * (index % 9 + 3), "surplus_loss_l": multiplier * (index % 4 + 1),
         "surplus_l": multiplier * (index % 14 + 12), "unit_cost": 1.50}
        for index in range(88)
    ]

def latest(event_list):
    return {entry["node"]: entry for entry in event_list}

@pytest.mark.parametrize("format", ["csv", "json", "jsonl", "xlsx"])
def test_importers_preserve_missing_data_and_derive_mathematical_total(format):
    document = {"metadata": {"currency": "QAR"}, "daily": series()[:3]}
    rows = [{"record_type": "metadata", "currency": "QAR"}, *document["daily"]]
    if format == "json":
        raw = json.dumps(document).encode()
    elif format == "jsonl":
        raw = "\n".join(json.dumps(row) for row in rows).encode()
    elif format == "csv":
        output = io.StringIO()
        keys = sorted({key for row in rows for key in row})
        writer = csv.DictWriter(output, keys)
        writer.writeheader()
        writer.writerows(rows)
        raw = output.getvalue().encode()
    else:
        book = Workbook()
        tab = book.active
        tab.title = "daily"
        keys = list(document["daily"][0])
        tab.append(keys)
        for row in document["daily"]:
            tab.append([row[key] for key in keys])
        meta = book.create_sheet("metadata")
        meta.append(["currency"])
        meta.append(["QAR"])
        buffer = io.BytesIO()
        book.save(buffer)
        raw = buffer.getvalue()
    dataset = validate(read_dataset(raw, "source." + format), "uploaded")
    assert dataset.currency == "QAR"
    assert len(dataset.tables["daily"]) == 3
    assert dataset.tables["daily"][0]["waste_l"] == 4
    assert "room_c" not in dataset.tables["daily"][0]
    assert any("No linked quality records" in issue for issue in dataset.issues)

def test_inconsistent_duplicates_and_out_of_cutoff_do_not_train():
    rows = series()
    duplicate = dict(rows[-2], spoilage_l=888)
    rows[-1]["waste_l"] = 999999
    dataset = validate({"metadata": {"as_of": rows[-2]["day"]}, "daily": rows + [duplicate]}, "uploaded")
    assert len(dataset.tables["daily"]) == 86
    assert any("All copies" in issue for issue in dataset.issues)
    assert any("conflict with total" in issue for issue in dataset.issues)
    assert not apply_forecasts(dataset)["targets"]

def test_forecast_model_selection_cannot_see_test_targets_and_responds_to_new_data():
    rows = validate({"daily": series()}, "uploaded").tables["daily"]
    first = compare_product(rows, "waste_l")
    changed = [dict(row) for row in rows]
    validation_end = first["splits"]["validation_end"]
    for row in changed:
        if row["day"] > validation_end:
            row["waste_l"] *= 12
    second = compare_product(changed, "waste_l")
    assert first["selected"] == second["selected"]
    assert {key: row["validation"] for key, row in first["models"].items()} == {
        key: row["validation"] for key, row in second["models"].items()}
    assert first["models"]["Seasonal naive"]["test"]["mae"] != second["models"]["Seasonal naive"]["test"]["mae"]
    assert first["splits"]["train_end"] < validation_end < first["splits"]["test_end"]
    one = apply_forecasts(validate({"daily": series()}, "uploaded"))["targets"]["waste_l"]["summary"]
    two = apply_forecasts(validate({"daily": series(3)}, "uploaded"))["targets"]["waste_l"]["summary"]
    assert two["estimate"] > one["estimate"]
    assert 0 <= one["low"] <= one["estimate"] <= one["high"]

def test_builtin_is_reproducible_and_only_eligible_material_is_allocated(training_fixture):
    document = builtin_dataset(training_fixture, "hayat")
    data = validate(document, "synthetic")
    assert data.fingerprint == validate(document, "synthetic").fingerprint
    assert data.issue_count == 0
    assert len(data.tables["daily"]) == 365 * 3
    assert sum(row["surplus_loss_l"] for row in data.tables["daily"]) > 0
    assert sum(row["spoilage_l"] for row in data.tables["daily"]) > 0
    branches = classify(data, {"targets": {}, "horizon": 7})
    assert all(branches[key] for key in ("surplus", "spoilage", "quality"))
    recovery = allocate(data, branches)
    limits = {row["route_id"]: row["capacity_l"] for row in data.tables["recovery_routes"]}
    lots = {row["batch_id"]: row for key in ("surplus", "spoilage", "quality") for row in branches[key]}
    route_used, batch_used = defaultdict(float), defaultdict(float)
    held = {batch["batch_id"] for batch in branches["quality"]}
    rejects = {batch["batch_id"] for batch in branches["spoilage"]}
    for line in recovery["lines"]:
        assert line["batch_id"] not in held
        if line["batch_id"] in rejects:
            assert line["channel"] == "disposal"
        route_used[line["route_id"]] += line["quantity_l"]
        batch_used[line["batch_id"]] += line["quantity_l"]
    assert recovery["status"] == "completed"
    assert all(amount <= limits[key] + 1e-6 for key, amount in route_used.items())
    assert all(amount <= lots[key]["at_risk_l"] + 1e-6 for key, amount in batch_used.items())

def test_workflow_stream_review_roles_and_report_are_tenant_scoped(client):
    endpoint = "/api/waste-workflow/runs"
    assert client.get(endpoint + "/latest").status_code == 401
    login(client, role="viewer")
    assert client.post(endpoint + "?source=builtin").status_code == 403
    login(client)
    original_finance = snapshot(client)["finance_qar"]
    response = client.post(endpoint + "?source=builtin")
    assert response.status_code == 202
    key = response.json()["id"]
    prefix = endpoint + "/" + key
    result = client.get(prefix).json()
    assert result["run"]["status"] == "review"
    steps = latest(result["events"])
    assert steps["prediction"]["duration_ms"] > 0
    assert steps["prediction"]["data"]["targets"]["waste_l"]["summary"]["estimate"] > 0
    assert steps["approval"]["status"] == "decision" and "report" not in steps
    stream = client.get(prefix + "/events?after=" + str(result["events"][0]["seq"]))
    assert stream.status_code == 200
    assert "text/event-stream" in stream.headers["content-type"]
    assert "event: state" in stream.text and '"status":"review"' in stream.text
    assert "Dataset queued for validation." not in stream.text
    login(client, "safa")
    assert client.get(prefix).status_code == 404
    assert client.get(endpoint + "/latest").json()["run"] is None
    login(client, role="operator")
    assert client.post(prefix + "/review", json={"answer": "approve"}).status_code == 403
    login(client)
    approved = client.post(prefix + "/review", json={"answer": "approve", "notes": "Review economic scenario"})
    assert approved.status_code == 200
    report = latest(approved.json()["events"])["report"]["data"]
    assert report["decision"]["actor"] == "hayat:supervisor"
    assert report["approved_route_scenario"] == report["offered_route_scenario"]
    assert report["forecast_exposure"]["estimate"] > 0 and report["verified_savings"] is None
    assert report["actual_transactions"] == 0
    assert snapshot(client)["finance_qar"] == original_finance
    assert client.post(prefix + "/review", json={"answer": "decline"}).status_code == 409

def test_sparse_and_invalid_uploads_explain_unsupported_work(client):
    login(client)
    endpoint = "/api/waste-workflow/runs"
    res = client.post(endpoint + "?source=upload&filename=thin.csv", content=b"day,product_id,waste_l\n2025-01-01,milk,4")
    assert res.status_code == 202
    res = client.get(endpoint + "/" + res.json()["id"]).json()
    assert res["run"]["status"] == "completed"
    results = latest(res["events"])
    assert results["prediction"]["status"] == "insufficient"
    assert results["recovery"]["status"] == "insufficient"
    assert results["approval"]["status"] == "skipped"
    assert results["report"]["data"]["forecast_exposure"] is None
    assert results["remaining"]["data"]["snapshot"] is None
    assert results["report"]["data"]["remaining_current_stock_l"] is None
    failed = client.post(endpoint + "?source=upload&filename=broken.json", content=b"{ incomplete")
    result = client.get(endpoint + "/" + failed.json()["id"]).json()
    assert result["run"]["status"] == "failed"
    assert latest(result["events"])["dataset"]["status"] == "failed"
    assert latest(result["events"])["report"]["status"] == "skipped"
