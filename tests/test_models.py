
import math
from copy import deepcopy
from datetime import date

import pytest

from dairymind.dataset import DAYS, connect, export
from dairymind.domain import FINISHED, PRODUCTS, ZONES, Scenario, preset
from dairymind.evaluation import comparison
from dairymind.forecast import Forecasts, metrics
from dairymind.simulation import (
    RuleError, add_batch, apply_scenario, assess_waste, eligible, inventory, new_state,
    plan_production, projections, recovery_options, safe_command, take_fefo, tick,
)
from dairymind.external import simulated_weather, weather_input

def test_history_is_consistent_and_exportable(db, tmp_path):
    with connect(db) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT COUNT(*) FROM weather").fetchone()[0] == DAYS
        assert conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == DAYS * 5 * 3
        assert conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == DAYS * 5 * 6
        assert conn.execute("SELECT COUNT(*) FROM sales WHERE sold>demand OR sold>opening_inventory+produced").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM historical_trade").fetchone()[0] > 0
        assert conn.execute("SELECT COUNT(*) FROM telemetry WHERE equipment_failure=1").fetchone()[0] > 0
        assert conn.execute("SELECT MIN(day),MAX(day) FROM weather").fetchone()[0] == "2025-01-01"
    export(db, tmp_path / "export")
    assert (tmp_path / "export/sales.csv").read_text().startswith("day,company,product,demand,sold")

def test_forecast_models_chronology_and_forecast_intervals(training_fixture):
    model = Forecasts(training_fixture)
    cards = model.card()
    for target in cards.values():
        assert target["train_through"] < target["validation_through"] < target["test_through"]
        assert {"Seasonal naive", "XGBoost", "Random forest", "Autoregressive ridge", "Linear regression"} <= set(target["metrics"])
        assert target["metrics"][target["selected"]]["validation"]["wape"] == min(v["validation"]["wape"] for v in target["metrics"].values())
    normal = model.predict_company("hayat", date(2026, 7, 1), (38.,), 1.)
    surge = model.predict_company("hayat", date(2026, 7, 1), (48.,), 1.32)
    for p in FINISHED:
        assert len(normal[p]["days"]) == 30
        assert all(row["low"] <= row["demand"] <= row["high"] and row["forecast_sales"] <= row["demand"] for row in surge[p]["days"])
        assert normal[p]["horizons"]["monthly"]["demand"] == sum(row["demand"] for row in normal[p]["days"])
        assert surge[p]["days"][0]["demand"] > normal[p]["days"][0]["demand"]
    assert metrics([10, 20], [12, 14]) == {"mae": 4., "rmse": 4.47, "wape": 26.67, "bias": -13.33}

def test_hourly_thermal_model_is_repeatable_and_weather_sensitive():
    severe = preset("combined")
    normal = preset("normal")
    state, duplicate, moderate = (new_state("hayat") for _ in range(3))
    for _ in range(20):
        tick(state, severe, None)
        tick(duplicate, severe, None)
        tick(moderate, normal, None)
    assert state["timeline"] == duplicate["timeline"]
    severe_series = [frame["zones"]["cold"]["temperature"] for frame in state["timeline"]]
    normal_series = [frame["zones"]["cold"]["temperature"] for frame in moderate["timeline"]]
    assert max(abs(a - b) for a, b in zip(severe_series, normal_series)) > .1
    assert state["metrics"]["energy_kwh"] > moderate["metrics"]["energy_kwh"]
    assert len(state["timeline"]) == 20
    assert state["metrics"]["energy_kwh"] > 0
    assert all(value["temperature"] > ZONES[k]["target"] - 1.5 for k, value in state["zones"].items())
    points = simulated_weather(severe, 0)
    assert max(p["c"] for p in points[:24]) == 48
    assert projections(new_state("hayat"), normal, simulated_weather(normal, 0))[0]["zones"]["cold"] == pytest.approx(3., abs=.6)

def test_safety_rejects_invalid_manual_duty_and_cools_on_sensor_fault():
    state = new_state("hayat")
    for value in (float("nan"), float("inf"), -.1, 1.01):
        with pytest.raises(RuleError):
            safe_command("cold", value, state)
    state["zones"]["cold"]["temperature"] = 7
    with pytest.raises(RuleError, match="80%"):
        safe_command("cold", .1, state)
    conditions = Scenario(sensor_fault=True, ambient=60, heatwave=14)
    tick(state, conditions, None)
    assert state["zones"]["cold"]["duty"] == .8
    assert state["timeline"][0]["zones"]["cold"]["temperature"] is None
    assert inventory(state, "milk", available=True) == 0

def test_cooling_manual_changes_physical_response():
    a, b = new_state("hayat"), new_state("hayat")
    b["mode"], b["manual"] = "manual", {"cold": 1}
    scenario = Scenario()
    tick(a, scenario, None)
    tick(b, scenario, None)
    assert b["zones"]["cold"]["temperature"] < a["zones"]["cold"]["temperature"]
    assert b["zones"]["cold"]["power"] > a["zones"]["cold"]["power"]

def test_refrigeration_failure_forecasts_a_chilled_excursion():
    conditions = preset("failure")
    forecast = projections(new_state("hayat"), conditions, simulated_weather(conditions, 0))
    assert any(point["zones"]["cold"] > ZONES["cold"]["limit"] for point in forecast)

def test_fefo_and_insufficient_production_resources():
    state = new_state("hayat")
    older = add_batch(state, "milk", 50, age=110)
    newer = add_batch(state, "milk", 70)
    assert take_fefo(state, "milk", 85) == 85
    assert older["quantity"] == 0
    assert newer["quantity"] == 70
    plan = plan_production(state, Scenario(capacity=.2, delay=35), dict.fromkeys(FINISHED, 12000))
    assert sum(plan["optimized"].values()) <= min(plan["capacity"], plan["transport"], plan["storage"])
    assert sum(math.ceil(plan["optimized"][p] * PRODUCTS[p]["raw"]) for p in FINISHED) <= plan["raw_available"]
    for batch in state["batches"]:
        if batch["product"] == "raw":
            batch["inspection"] = "hold"
    assert sum(plan_production(state, Scenario(), dict.fromkeys(FINISHED, 12000))["optimized"].values()) == 0

def test_expired_and_temperature_held_stock_are_excluded_from_recovery():
    state = new_state("hayat")
    bad = add_batch(state, "milk", 135, age=200)
    suspect = add_batch(state, "raw", 100, age=30)
    suspect["exposure"] = 2.3
    waste = assess_waste(state, dict.fromkeys(FINISHED, 1500), Scenario())
    assert not eligible(bad, state["hour"]) and not eligible(suspect, state["hour"])
    assert any(r["action"] == "disposal" and r["batch"] == bad["id"] for r in recovery_options(state, waste, Scenario()))
    assert not any(r["batch"] == suspect["id"] for r in recovery_options(state, waste, Scenario()))

def test_short_shelf_life_can_offer_simulated_nonfood_recovery():
    state = new_state("hayat")
    ready = add_batch(state, "raw", 950, age=58)
    forecasts = dict.fromkeys(FINISHED, 3500)
    options = recovery_options(state, assess_waste(state, forecasts, Scenario()), Scenario(), allow_conversion=False)
    actions = {row["action"] for row in options if row["batch"] == ready["id"]}
    assert actions == {"animal-feed recovery", "industrial recovery"}
    ready["inspection"] = "unsafe"
    options = recovery_options(state, assess_waste(state, forecasts, Scenario()), Scenario())
    assert {row["action"] for row in options if row["batch"] == ready["id"]} == {"disposal"}

def test_shared_scenario_comparison_measures_real_differences(training_fixture):
    forecaster = Forecasts(training_fixture)
    report = comparison(forecaster, "hayat", preset("combined"), 48)
    repeated = comparison(forecaster, "hayat", preset("combined"), 48)
    assert report == repeated
    assert len(report["series"]["predictive"]) == 48
    rows = {row["key"]: row for row in report["rows"]}
    assert rows["energy_kwh"]["change"] != 0
    assert rows["energy_kwh"]["ai"] > 0
    assert rows["forecast_wape"]["conventional"] >= 0
    assert len(report["assumptions"]) >= 4

def test_missing_and_stale_weather_fall_back_to_labeled_synthetic():
    state = new_state("hayat")
    state["use_weather"] = True
    points, label, current = weather_input(Scenario(), state)
    assert "fallback" in label
    assert current == points[0]["c"]
    state["weather"] = {"location": "Doha", "series": points, "current": 42, "retrieved": "2025-01-01T00:00:00+00:00", "simulation_hour": 0}
    assert "fallback" in weather_input(Scenario(), state)[1]

def test_scenario_surplus_is_not_duplicated_on_retry():
    state = new_state("hayat")
    current = inventory(state, "raw")
    for _ in range(2):
        apply_scenario(state, preset("demand_drop"))
    assert inventory(state, "raw") == current + 2500
