
"""Import and validate the waste workflow's linked industrial records."""
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .simulation import RuleError

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 30000
FORMATS = {".csv", ".json", ".jsonl", ".xlsx"}
TARGETS = ("waste_l", "surplus_l", "spoilage_l", "surplus_loss_l")
DAILY_SIGNALS = (
    "produced_l", "demand_l", "sales_l", "inventory_l", "supplier_receipts_l", "capacity_l",
    "outside_c", "room_c", "tank_c", "truck_c", "energy_kwh", "power_outage_hours",
    "refrigeration_failure", "truck_failure", "supplier_quality_failure", "packaging_failure",
    "sanitation_failure", "handling_failure", "fefo_violation", "distribution_delay_hours",
)
KEYS = {
    "daily": ("day", "product_id"),
    "products": ("product_id",),
    "batches": ("batch_id",),
    "rooms": ("room_id",),
    "equipment": ("equipment_id",),
    "trucks": ("truck_id",),
    "shipments": ("shipment_id",),
    "suppliers": ("supplier_id",),
    "quality": ("inspection_id",),
    "telemetry": ("reading_id",),
    "maintenance": ("maintenance_id",),
    "power_events": ("event_id",),
    "packaging": ("event_id",),
    "sanitation": ("event_id",),
    "recovery_routes": ("route_id",),
}
FIELDS = {
    "daily": "day product_id waste_l surplus_l spoilage_l surplus_loss_l produced_l demand_l sales_l inventory_l supplier_receipts_l raw_milk_allocated_l capacity_l outside_c room_c tank_c truck_c energy_kwh power_outage_hours refrigeration_failure truck_failure supplier_quality_failure packaging_failure sanitation_failure handling_failure fefo_violation distribution_delay_hours unit_cost sale_price_per_l disposal_cost_per_l recorded_cause",
    "products": "product_id name max_storage_c shelf_days raw_milk_l_per_l",
    "batches": "batch_id product_id produced_on expires_on observed_on remaining_l surplus_l room_id equipment_id supplier_id unit_cost",
    "rooms": "room_id name",
    "equipment": "equipment_id name room_id",
    "trucks": "truck_id name",
    "shipments": "shipment_id batch_id truck_id day quantity_l peak_c delay_hours fefo_violation",
    "suppliers": "supplier_id name",
    "quality": "inspection_id batch_id day status documentation test_result",
    "telemetry": "reading_id batch_id room_id equipment_id truck_id day max_c",
    "maintenance": "maintenance_id equipment_id day status documentation",
    "power_events": "event_id room_id day duration_hours",
    "packaging": "event_id batch_id day status documentation",
    "sanitation": "event_id room_id day status documentation",
    "recovery_routes": "route_id product_id name channel capacity_l lead_days revenue_per_l cost_per_l documentation accepted_class nonfood_only",
}
DATES = {"day", "produced_on", "expires_on", "observed_on"}
TEMPS = {"outside_c", "room_c", "tank_c", "truck_c", "max_storage_c", "peak_c", "max_c"}
FLAGS = {key for key in DAILY_SIGNALS if key.endswith("failure") or key == "fefo_violation"} | {"nonfood_only"}
NUMBERS = set(TARGETS + DAILY_SIGNALS) | {
    "shelf_days", "remaining_l", "quantity_l", "unit_cost", "capacity_l", "lead_days",
    "revenue_per_l", "cost_per_l", "duration_hours", "delay_hours", "raw_milk_allocated_l", "raw_milk_l_per_l",
    "sale_price_per_l", "disposal_cost_per_l",
} | TEMPS | FLAGS
REQUIRED = {
    "batches": {"product_id", "remaining_l"},
    "quality": {"batch_id", "status", "day"},
    "shipments": {"batch_id", "truck_id", "day"},
    "telemetry": {"day", "max_c"},
    "maintenance": {"equipment_id", "day", "status"},
    "power_events": {"room_id", "day", "duration_hours"},
    "packaging": {"batch_id", "day", "status"},
    "sanitation": {"room_id", "day", "status"},
    "recovery_routes": {"product_id", "channel", "capacity_l", "lead_days", "revenue_per_l", "cost_per_l", "documentation"},
}
LINKS = {
    "batch_id": "batches", "room_id": "rooms", "equipment_id": "equipment",
    "truck_id": "trucks", "supplier_id": "suppliers",
}
ALIASES = {"date": "day", "product": "product_id", "total_waste_l": "waste_l",
           "spoiled_l": "spoilage_l", "expiry_loss_l": "surplus_loss_l", "unit_cost_qar_l": "unit_cost"}

def key_name(key):
    return str(key).strip().lower().replace(" ", "_").replace("-", "_")

def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

@dataclass
class Dataset:
    tables: dict
    source: str
    currency: str | None
    as_of: date | None
    fingerprint: str
    issues: list
    issue_count: int

    def summary(self):
        daily = self.tables["daily"]
        coverage = {key: sum(key in row for row in daily) for key in TARGETS + DAILY_SIGNALS + (
            "unit_cost", "raw_milk_allocated_l", "sale_price_per_l", "disposal_cost_per_l",
        )}
        availability = {
            "Waste forecast": "70 consecutive target days support a seven-day forecast. Uploads with 150 consecutive days support a 30-day forecast.",
            "Batch classification": "Current batch snapshot, dated quality records, expiry, temperature evidence and product policy are needed for allocation.",
            "Investigation": "Operational observations and linked incident records support evidence-based hypotheses.",
            "Recovery allocation": "Requires eligible batches and documented routes with capacity, lead time and financial terms.",
            "Financial exposure": "Requires a currency and an explicitly supplied product cost.",
        }
        return {
            "source": self.source, "currency": self.currency, "as_of": str(self.as_of) if self.as_of else None,
            "fingerprint": self.fingerprint, "counts": {key: len(rows) for key, rows in self.tables.items()},
            "coverage": coverage, "issues": self.issues, "issue_count": self.issue_count,
            "analyses": [
                {"name": name, "available": available, "requirement": availability[name]}
                for name, available in zip(availability, (
                    self.forecast_available(),
                    bool(self.tables["batches"] and self.as_of),
                    any(coverage[key] for key in DAILY_SIGNALS) or any(self.tables[key] for key in ("quality", "telemetry", "power_events", "maintenance", "packaging", "sanitation", "shipments")),
                    bool(self.tables["recovery_routes"] and self.tables["batches"] and self.currency),
                    bool(self.currency and coverage["unit_cost"]),
                ))
            ],
        }

    def forecast_available(self):
        if not self.as_of:
            return False
        grouped = defaultdict(dict)
        for row in self.tables["daily"]:
            grouped[row["product_id"]][date.fromisoformat(row["day"])] = row
        from datetime import timedelta
        return any(
            all(target in rows.get(self.as_of - timedelta(days=offset), {}) for offset in range(70))
            for rows in grouped.values() for target in TARGETS
        )

def read_dataset(raw, filename):
    extension = Path(filename).suffix.lower()
    if extension not in FORMATS:
        raise RuleError("Choose a CSV, JSON, JSONL or Excel .xlsx file.")
    if len(raw) > MAX_BYTES:
        raise RuleError("The dataset exceeds the 8 MB upload limit.")
    try:
        if extension == ".xlsx":
            return read_workbook(raw)
        text = raw.decode("utf-8-sig")
        if extension == ".csv":
            reader = csv.DictReader(io.StringIO(text), strict=True)
            if not reader.fieldnames or len({key_name(key) for key in reader.fieldnames}) != len(reader.fieldnames):
                raise RuleError("CSV headers must be present and unique.")
            return rows_to_tables(read_rows(reader))
        if extension == ".jsonl":
            return rows_to_tables(read_rows(json.loads(line) for line in text.splitlines() if line.strip()))
        document = json.loads(text)
        if isinstance(document, list):
            return rows_to_tables(document)
        if isinstance(document, dict):
            return document
        raise RuleError("JSON must contain linked tables or an array of records.")
    except (UnicodeError, csv.Error, ValueError, OSError, BadZipFile, KeyError, RecursionError) as error:
        raise RuleError("The file could not be parsed. Check the format and use UTF-8 for text files.") from error

def read_rows(iterator):
    rows = []
    for row in iterator:
        if len(rows) >= MAX_ROWS:
            raise RuleError("The dataset exceeds the 30,000 record limit.")
        rows.append(row)
    return rows

def rows_to_tables(rows):
    tables = defaultdict(list)
    metadata = {}
    for row in rows:
        if not isinstance(row, dict):
            raise RuleError("Every row must be an object with named fields.")
        fields = {key_name(key): value for key, value in row.items()}
        kind = key_name(fields.pop("record_type", "") or "daily")
        if kind == "metadata":
            metadata.update(fields)
        else:
            tables[kind].append(fields)
    return {**tables, "metadata": metadata}

def read_workbook(raw):
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    with ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) > 512 or sum(info.file_size for info in archive.infolist()) > 48 * 1024 * 1024:
            raise RuleError("The expanded Excel workbook exceeds the import limit.")
    try:
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    except InvalidFileException as error:
        raise RuleError("Choose a valid .xlsx workbook.") from error
    tables, count = {}, 0
    try:
        for sheet in book.worksheets:
            name = key_name(sheet.title)
            if name not in KEYS and name != "metadata":
                continue
            if sheet.max_column and sheet.max_column > 100 or sheet.max_row and sheet.max_row > MAX_ROWS + 1:
                raise RuleError("An Excel sheet exceeds the record or column limit.")
            iterator = sheet.iter_rows(values_only=True)
            header = next(iterator, ())
            columns = [key_name(key) if key is not None else "" for key in header]
            keys = [key for key in columns if key]
            if len(set(keys)) != len(keys):
                raise RuleError("Excel column names must be unique within each sheet.")
            rows = []
            for row in iterator:
                count += 1
                if count > MAX_ROWS:
                    raise RuleError("The workbook exceeds the 30,000 record limit.")
                values = {key: value for key, value in zip(columns, row) if key and value is not None}
                if values:
                    rows.append(values)
            tables[name] = rows[0] if name == "metadata" and rows else rows
    finally:
        book.close()
    return tables

def field_value(key, value):
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if key in DATES:
        day = value.date() if isinstance(value, datetime) else value if isinstance(value, date) else date.fromisoformat(str(value).strip())
        if not 1970 <= day.year <= 2200:
            raise ValueError("date out of range")
        return day.isoformat()
    if key in FLAGS and isinstance(value, str):
        token = value.strip().lower()
        value = {"true": 1, "false": 0, "yes": 1, "no": 0}.get(token, token)
    if key in NUMBERS:
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("non-finite value")
        low, high = (-90, 100) if key in TEMPS else (0, 1) if key in FLAGS else (0, 1_000_000_000)
        if not low <= value <= high or key in FLAGS and value not in {0, 1}:
            raise ValueError("out of range")
        return value
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise ValueError("expected text")
    text = str(value).strip()
    if len(text) > (240 if key == "documentation" else 100) or any(ord(char) < 32 for char in text):
        raise ValueError("invalid text")
    return text.lower() if key in {"status", "test_result", "channel", "recorded_cause", "accepted_class"} else text

def validate(document, source):
    raw_meta = document.get("metadata", {})
    if not isinstance(raw_meta, dict):
        raise RuleError("Dataset metadata must be an object.")
    tables = {key: [] for key in KEYS}
    issues, issue_count = [], 0

    def issue(message):
        nonlocal issue_count
        issue_count += 1
        if len(issues) < 45:
            issues.append(message)

    for name in document:
        if name not in KEYS and name != "metadata":
            issue(f"Ignored unsupported table '{str(name)[:45]}'.")
    total_rows = 0
    qar_hint = False
    for name, required_keys in KEYS.items():
        rows = document.get(name, [])
        if not isinstance(rows, list):
            raise RuleError(f"The '{name}' table must be a list of records.")
        total_rows += len(rows)
        if total_rows > MAX_ROWS:
            raise RuleError("The dataset exceeds the 30,000 record limit.")
        allowed = set(FIELDS[name].split())
        normalized = []
        for index, raw in enumerate(rows, 1):
            location = f"{name} row {index}"
            if not isinstance(raw, dict):
                issue(f"{location}: expected a record.")
                continue
            row = {}
            for raw_key, value in raw.items():
                clean = key_name(raw_key)
                qar_hint |= clean == "unit_cost_qar_l" and value not in (None, "")
                key = ALIASES.get(clean, clean)
                if key not in allowed:
                    continue
                if key in row:
                    issue(f"{location}: duplicate field '{key}'.")
                    continue
                try:
                    parsed = field_value(key, value)
                    if parsed is not None:
                        row[key] = parsed
                except (ValueError, TypeError, OverflowError):
                    issue(f"{location}: invalid '{key}' was omitted.")
            missing = (set(required_keys) | REQUIRED.get(name, set())) - row.keys()
            if missing:
                issue(f"{location}: excluded because {', '.join(sorted(missing))} is missing.")
                continue
            if name == "daily":
                spoilage, expiry, waste = (row.get(field) for field in ("spoilage_l", "surplus_loss_l", "waste_l"))
                if spoilage is not None and expiry is not None and waste is None:
                    row["waste_l"] = spoilage + expiry
                elif waste is not None and (
                    (spoilage is not None and spoilage > waste + .01) or (expiry is not None and expiry > waste + .01)
                    or (spoilage is not None and expiry is not None and abs(spoilage + expiry - waste) > .01)
                ):
                    issue(f"{location}: waste components conflict with total. Loss targets on this row were omitted.")
                    for field in ("waste_l", "spoilage_l", "surplus_loss_l"):
                        row.pop(field, None)
            if name == "batches" and row.get("surplus_l", 0) > row["remaining_l"]:
                issue(f"{location}: surplus exceeds remaining stock. The surplus value was omitted.")
                row.pop("surplus_l")
            if name == "batches" and row.get("expires_on", "9999-12-31") < row.get("produced_on", ""):
                issue(f"{location}: expiry precedes production. The expiry value was omitted.")
                row.pop("expires_on")
            if name == "batches" and row.get("observed_on", "9999-12-31") < row.get("produced_on", ""):
                issue(f"{location}: observation precedes production. The snapshot date was omitted.")
                row.pop("observed_on")
            if name == "recovery_routes" and row["channel"] not in {"human", "animal", "industrial", "disposal"}:
                issue(f"{location}: excluded because the recovery channel is unknown.")
                continue
            if name == "recovery_routes" and row.get("accepted_class") not in {None, "surplus", "spoiled"}:
                issue(f"{location}: excluded because the material class is unknown.")
                continue
            normalized.append(row)
        counts = Counter(tuple(row[key] for key in required_keys) for row in normalized)
        for duplicate, count in counts.items():
            if count > 1:
                issue(f"{name}: {count} records share {' / '.join(duplicate)}. All copies were excluded.")
        tables[name] = [row for row in normalized if counts[tuple(row[key] for key in required_keys)] == 1]

    for name, rows in tables.items():
        references = {field: table for field, table in LINKS.items() if field not in KEYS[name]}
        known_ids = {field: {row[field] for row in tables[table]} for field, table in references.items()}
        retained = []
        for row in rows:
            missing = [field for field in references if field in row and row[field] not in known_ids[field]]
            if missing:
                issue(f"{name} {' / '.join(row[key] for key in KEYS[name])}: unlinked {', '.join(missing)}.")
                if name in {"quality", "shipments", "telemetry", "maintenance", "power_events", "packaging", "sanitation"}:
                    continue
            retained.append(row)
        tables[name] = sorted(retained, key=lambda row: tuple(row[key] for key in KEYS[name]))

    dates = [row["day"] for row in tables["daily"]] + [row["observed_on"] for row in tables["batches"] if "observed_on" in row]
    as_of = date.fromisoformat(max(dates)) if dates else None
    try:
        if raw_meta.get("as_of"):
            as_of = date.fromisoformat(field_value("day", raw_meta["as_of"]))
    except (TypeError, ValueError):
        issue("The declared dataset cutoff is invalid. The latest observed record date was used.")
    if as_of and any(row["day"] > str(as_of) for row in tables["daily"]):
        issue("Daily records after the declared cutoff were excluded.")
        tables["daily"] = [row for row in tables["daily"] if row["day"] <= str(as_of)]
    currency = str(raw_meta.get("currency", "QAR" if qar_hint else "")).strip().upper()
    if currency and not re.fullmatch(r"[A-Z]{3}", currency):
        issue("Currency must be a three-letter code. Financial totals are unavailable.")
        currency = ""
    if not currency:
        issue("No currency supplied. Monetary exposure and route totals require a currency.")
    if not tables["daily"]:
        issue("No valid daily history. Model training requires dated product-level loss observations.")
    if not tables["batches"]:
        issue("No valid batch inventory records. Affected batches and recovery allocations are unavailable.")
    if not tables["quality"]:
        issue("No linked quality records. Existing material cannot qualify for a recovery route requiring release.")
    if not tables["recovery_routes"]:
        issue("No documented recovery routes. Route economics and capacity cannot be evaluated.")
    if not any(tables.values()):
        raise RuleError("The file contains no supported, valid records. See the dataset format in the workflow guide.")
    fingerprint = hashlib.sha256(canonical_json({"tables": tables, "as_of": str(as_of), "currency": currency}).encode()).hexdigest()
    return Dataset(tables, source, currency or None, as_of, fingerprint, issues, issue_count)
