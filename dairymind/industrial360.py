
"""Read-only Dataset 360 historical adapter. Evaluation has its own reader."""
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from .simulation import RuleError

ROOT = Path(__file__).resolve().parents[1] / "data" / "industrial360"
HISTORY = (
    "products", "assets", "suppliers", "customers", "operations", "batches", "temperatures",
    "equipment_events", "quality", "batch_movements", "daily_costs", "daily_supply",
)
FIELDS = {
    "products": "product_id raw_milk_l_per_kg production_cost_qar_per_kg sale_price_qar_per_kg shelf_life_days storage_max_c",
    "assets": "asset_id asset_type factory_id capacity_kg temperature_limit_c",
    "suppliers": "supplier_id daily_capacity_l lead_time_days price_qar_per_l",
    "customers": "customer_id industry accepted_class daily_capacity_kg price_qar_per_kg transport_qar_per_kg processing_qar_per_kg qualification_required verified_real_buyer",
    "operations": "date product_id batch_id demand_kg produced_kg sold_kg surplus_kg spoiled_kg total_loss_kg unmet_demand_kg loss_cost_qar raw_milk_used_l",
    "batches": "batch_id product_id production_date expiry_date supplier_id quantity_kg room_id truck_id closing_surplus_kg quality_status",
    "temperatures": "timestamp asset_id temperature_c power_available refrigeration_fault",
    "equipment_events": "date asset_id event_type repair_cost_qar",
    "quality": "batch_id date contamination_flag packaging_defect sanitation_failure incoming_quality_failure recorded_spoilage_causes recorded_surplus_cause max_room_c max_truck_c",
    "batch_movements": "batch_id timestamp asset_id",
    "daily_costs": "date electricity_kwh electricity_qar_per_kwh transport_qar maintenance_qar disposal_qar_per_kg",
    "daily_supply": "date supplier_id available_raw_milk_l delivered_raw_milk_l",
}
KEYS = {
    "products": ("product_id",), "assets": ("asset_id",), "suppliers": ("supplier_id",), "customers": ("customer_id",),
    "operations": ("date", "product_id"), "batches": ("batch_id",), "temperatures": ("timestamp", "asset_id"),
    "equipment_events": ("date", "asset_id", "event_type"), "quality": ("batch_id",),
    "batch_movements": ("batch_id", "timestamp"), "daily_costs": ("date",), "daily_supply": ("date", "supplier_id"),
}
NUMERIC = {
    field for fields in FIELDS.values() for field in fields.split()
    if field.endswith(("_kg", "_l", "_c", "_days", "_qar", "_kwh", "_per_kg", "_per_l", "_per_kwh"))
}
FLAGS = {"power_available", "refrigeration_fault", "contamination_flag", "packaging_defect", "sanitation_failure", "incoming_quality_failure"}
MEASURES = ("demand_kg", "produced_kg", "sold_kg", "surplus_kg", "spoiled_kg", "total_loss_kg", "unmet_demand_kg", "loss_cost_qar", "raw_milk_used_l")

def read_rows(path, name, fields):
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != fields.split():
                raise RuleError(f"{path.name} has an unexpected schema.")
            result = []
            for line, raw in enumerate(reader, 2):
                row = {}
                if set(raw) != set(reader.fieldnames):
                    raise RuleError(f"{path.name} line {line} has unexpected columns.")
                for key, value in raw.items():
                    value = (value or "").strip()
                    try:
                        if value == "" and key == "temperature_limit_c":
                            row[key] = None
                        elif not value:
                            raise ValueError()
                        elif key in FLAGS:
                            row[key] = int(value)
                            if row[key] not in (0, 1):
                                raise ValueError()
                        elif key in NUMERIC:
                            row[key] = float(value)
                            if not math.isfinite(row[key]) or (row[key] < 0 and not key.endswith("_c")):
                                raise ValueError()
                        elif key == "date" or key.endswith("_date"):
                            row[key] = date.fromisoformat(value).isoformat()
                        elif key == "timestamp":
                            row[key] = datetime.fromisoformat(value).isoformat()
                        else:
                            row[key] = value
                    except (ValueError, TypeError) as error:
                        raise RuleError(f"{path.name} line {line} has invalid {key}.") from error
                result.append(row)
    except (OSError, UnicodeError, csv.Error) as error:
        raise RuleError(f"Could not read {path.name} from Dataset 360.") from error
    return result

def group(rows, key):
    result = defaultdict(list)
    for row in rows:
        result[row[key]].append(row)
    return dict(result)

def unique(rows, keys, label):
    counts = Counter(tuple(row[key] for key in keys) for row in rows)
    if any(count != 1 for count in counts.values()):
        raise RuleError(f"{label} contains duplicate keys.")

def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise RuleError(f"Could not read Dataset 360 {path.name}.") from error

def validate_cohort(row, product):
    balance = row["sold_kg"] + row["surplus_kg"] + row["spoiled_kg"]
    if (not math.isclose(row["produced_kg"], balance, abs_tol=.011) or row["sold_kg"] > row["demand_kg"]
            or not math.isclose(row["unmet_demand_kg"], row["demand_kg"] - row["sold_kg"], abs_tol=.011)
            or not math.isclose(row["total_loss_kg"], row["surplus_kg"] + row["spoiled_kg"], abs_tol=.011)
            or not math.isclose(row["raw_milk_used_l"], row["produced_kg"] * product["raw_milk_l_per_kg"], abs_tol=.011)
            or not math.isclose(row["loss_cost_qar"], row["total_loss_kg"] * product["production_cost_qar_per_kg"], abs_tol=.011)):
        raise RuleError(f"Dataset 360 cohort {row['batch_id']} does not reconcile.")

class Industrial360:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.manifest = read_json(self.root / "manifest.json")
        self.scenarios = {"routine": {}}
        self.scenarios.update({entry["id"]: entry for entry in read_json(self.root / "scenarios.json")})
        self.tables = {name: read_rows(self.root / (name + ".csv"), name, FIELDS[name]) for name in HISTORY}
        self.products = {row["product_id"]: row for row in self.tables["products"]}
        self.assets = {row["asset_id"]: row for row in self.tables["assets"]}
        self.suppliers = {row["supplier_id"]: row for row in self.tables["suppliers"]}
        self.batches = {row["batch_id"]: row for row in self.tables["batches"]}
        self.quality = {row["batch_id"]: row for row in self.tables["quality"]}
        self.costs = {row["date"]: row for row in self.tables["daily_costs"]}
        self.days = sorted(group(self.tables["operations"], "date"))
        self.first, self.last = self.days[0], self.days[-1]
        self.operations = group(self.tables["operations"], "date")
        self.supply = group(self.tables["daily_supply"], "date")
        self.events = group(self.tables["equipment_events"], "date")
        self.movements = group(self.tables["batch_movements"], "batch_id")
        self.temperatures = group(({**row, "date": row["timestamp"][:10]} for row in self.tables["temperatures"]), "date")
        self.factories = {row["factory_id"] for row in self.assets.values()}
        self.validate()
        source_files = ["manifest.json", "scenarios.json", "README.md", *(name + ".csv" for name in HISTORY)]
        self.file_hashes = {name: hashlib.sha256((self.root / name).read_bytes()).hexdigest() for name in source_files}
        self.fingerprint = hashlib.sha256(json.dumps(self.file_hashes, sort_keys=True).encode()).hexdigest()

    def validate(self):
        if self.manifest.get("synthetic") is not True:
            raise RuleError("The benchmark manifest must identify the source as synthetic.")
        for name, rows in self.tables.items():
            unique(rows, KEYS[name], name)
            if len(rows) != self.manifest["counts"][name + ".csv"]:
                raise RuleError(f"{name}.csv row count differs from the manifest.")
        start = date.fromisoformat(self.first)
        if self.days != [(start + timedelta(days=i)).isoformat() for i in range(self.manifest["history_days"])]:
            raise RuleError("The historical operation dates must be consecutive.")
        days = set(self.days)
        for name in ("daily_costs", "daily_supply", "quality", "equipment_events", "operations"):
            if any(row["date"] not in days for row in self.tables[name]):
                raise RuleError(f"{name}.csv has a date outside the historical range.")
        if set(self.costs) != days or set(self.supply) != days or set(self.temperatures) != days:
            raise RuleError("The historical cost, supply or temperature calendar is incomplete.")
        seen = set()
        for day, rows in self.operations.items():
            if {row["product_id"] for row in rows} != set(self.products):
                raise RuleError(f"The operation cohort for {day} is incomplete.")
            for row in rows:
                key = row["batch_id"]
                batch = self.batches.get(key)
                quality = self.quality.get(key)
                if (not batch or not quality or key in seen or batch["product_id"] != row["product_id"]
                        or batch["production_date"] != day or quality["date"] != day
                        or batch["quantity_kg"] != row["produced_kg"] or batch["closing_surplus_kg"] != row["surplus_kg"]
                        or batch["expiry_date"] < day or batch["supplier_id"] not in self.suppliers
                        or batch["room_id"] not in self.assets or batch["truck_id"] not in self.assets):
                    raise RuleError(f"Dataset 360 lot links do not reconcile for {key}.")
                validate_cohort(row, self.products[row["product_id"]])
                journey = sorted(self.movements.get(key, []), key=lambda value: value["timestamp"])
                if ([item["asset_id"] for item in journey] != ["TANK01", "PROD01", batch["room_id"], batch["truck_id"]]
                        or any(item["timestamp"][:10] != day for item in journey)):
                    raise RuleError(f"Dataset 360 movement links are incomplete for {key}.")
                seen.add(key)
            delivery = self.supply[day]
            if ({row["supplier_id"] for row in delivery} != set(self.suppliers)
                    or any(not row["delivered_raw_milk_l"] <= row["available_raw_milk_l"] <= self.suppliers[row["supplier_id"]]["daily_capacity_l"] for row in delivery)
                    or sum(row["raw_milk_used_l"] for row in rows) > sum(row["delivered_raw_milk_l"] for row in delivery) + .01):
                raise RuleError(f"Dataset 360 raw milk reconciliation failed on {day}.")
            samples = {(row["asset_id"], row["timestamp"][11:19]) for row in self.temperatures[day]}
            if samples != {(asset, f"{hour:02}:00:00") for asset in self.assets for hour in range(0, 24, 3)}:
                raise RuleError(f"Dataset 360 sampling is incomplete on {day}.")
        if seen != self.batches.keys() or seen != self.quality.keys() or seen != self.movements.keys():
            raise RuleError("Dataset 360 contains unlinked batch records.")
        if any(event["asset_id"] not in self.assets.keys() | self.factories for event in self.tables["equipment_events"]):
            raise RuleError("Dataset 360 contains an unlinked equipment event.")
        if any(customer["accepted_class"] not in {"surplus", "spoiled"} or customer["verified_real_buyer"] != "no"
               for customer in self.tables["customers"]):
            raise RuleError("The benchmark customer or material class is invalid.")

    def summary(self, scenario):
        return {
            "source": "industrial360", "currency": "QAR", "as_of": self.last, "first": self.first,
            "fingerprint": self.fingerprint, "counts": {key: len(value) for key, value in self.tables.items()},
            "historical_days": len(self.days), "holdout_days": self.manifest["holdout_days"], "scenario": scenario,
            "source_files": self.file_hashes, "coverage": {},
            "issue_count": 4,
            "issues": [
                "All source records describe a synthetic benchmark. All buyers are fictional and require qualification.",
                "Each day is a separate production cohort. Closing material does not carry into the next day's production.",
                "There are no released batches. Temperature readings are three-hour samples and two assets have no supplied threshold.",
                "Causal intervention effects, implementation labor and actual transactions are unobserved.",
            ],
            "analyses": [
                {"name": "Historical cohort conservation", "available": True, "requirement": "Production, sales, surplus, spoilage, batch and raw-milk joins reconciled."},
                {"name": "30-day planning", "available": True, "requirement": "730 consecutive historical days per product. Future holdout is evaluation-only."},
                {"name": "Customer qualification", "available": False, "requirement": "Customer records support conditional comparison only. There are no verified buyers or QA releases."},
            ],
        }

    def thermal(self, day):
        if day not in self.temperatures:
            raise RuleError("Choose a day inside the historical sensor range.")
        rows = self.temperatures[day]
        return {"day": day, "assets": list(self.assets.values()), "samples": rows, "events": self.events.get(day, []),
                "excursions": self.excursions(day), "first": self.first, "last": self.last}

    def excursions(self, day):
        rows = self.temperatures[day]
        return sum(limit is not None and row["temperature_c"] > limit
                   for row in rows if (limit := self.assets[row["asset_id"]]["temperature_limit_c"]) is not None)

    def environment(self, row, ambient=None):
        day, batch = row["date"], self.batches[row["batch_id"]]
        events = {(item["asset_id"], item["event_type"]) for item in self.events.get(day, [])}
        return {
            "ambient": max(item["temperature_c"] for item in self.temperatures[day] if item["asset_id"] == "OUTSIDE") if ambient is None else ambient,
            "room": int((batch["room_id"], "refrigeration_failure") in events),
            "truck": int((batch["truck_id"], "truck_cooling_failure") in events),
            "power": int(any((site, "power_interruption") in events for site in self.factories)),
            "room_id": batch["room_id"], "truck_id": batch["truck_id"],
        }

@lru_cache(maxsize=1)
def benchmark():
    return Industrial360()
