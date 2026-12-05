
"""Reproducible linked waste case derived from the local Qatar simulation catalog."""
import math
import random
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache

from .dataset import connect, stable_seed
from .domain import COMPANIES, FINISHED, PRODUCTS, SEED, SUPPLIERS

@lru_cache(maxsize=5)
def builtin_dataset(path, company):
    with connect(path) as conn:
        weather = list(reversed(conn.execute("SELECT day,max_c FROM weather ORDER BY day DESC LIMIT 365").fetchall()))
    rng = random.Random(stable_seed("waste-study", SEED, company))
    rooms = [{"room_id": "cold-a", "name": "Cold room A"}, {"room_id": "tank-a", "name": "Milk tank room"}]
    equipment = [{"equipment_id": "ref-a", "room_id": "cold-a", "name": "Chiller A"},
                 {"equipment_id": "tank-a", "room_id": "tank-a", "name": "Tank cooling jacket"}]
    trucks = [{"truck_id": "truck-a", "name": "Refrigerated truck A"}]
    tables = defaultdict(list)
    cutoff = date.fromisoformat(weather[-1]["day"])
    tables.update(rooms=rooms, equipment=equipment, trucks=trucks)
    tables["suppliers"] = [{"supplier_id": s["id"], "name": s["name"]} for s in SUPPLIERS]
    stock = defaultdict(list)
    dispatch_after = {}
    for key in FINISHED:
        spec = PRODUCTS[key]
        tables["products"].append({"product_id": key, "name": spec["name"], "max_storage_c": spec["risk_c"], "shelf_days": spec["shelf"]})
        for channel, label, capacity, lead, revenue, cost in (
            ("human", "Qualified dairy redistribution", 1900, 1, .55, .21),
            ("industrial", "Approved industrial recovery partner", 1350, 2, .26, .11),
            ("animal", "Documented feed recovery partner", 950, 2, .19, .10),
            ("disposal", "Controlled disposal", 3000, 0, 0., .09),
        ):
            tables["recovery_routes"].append({
                "route_id": f"{key}-{channel}", "product_id": key, "name": label, "channel": channel,
                "capacity_l": capacity, "lead_days": lead, "revenue_per_l": revenue, "cost_per_l": cost,
                "documentation": f"SYN-ROUTE-{channel.upper()} • simulation agreement",
            })
    for index, point in enumerate(weather):
        day = date.fromisoformat(point["day"])
        last = day == cutoff
        ambient = point["max_c"]
        outage = round(rng.uniform(1.5, 5), 1) if rng.random() < .025 else 0
        chiller = rng.random() < .031 or bool(outage and ambient > 40)
        truck_fault = rng.random() < .036
        sanitation = rng.random() < .018
        delay = round(rng.uniform(2, 10), 1) if truck_fault or rng.random() < .04 else 0
        room_c = round(2.6 + max(0., ambient - 33) * .07 + 2.8 * chiller + outage * .45, 2)
        tank_c = round(2.7 + max(0., ambient - 34) * .07 + outage * .34, 2)
        truck_c = round(3.1 + max(0., ambient - 34) * .07 + 4.1 * truck_fault, 2)
        if outage:
            tables["power_events"].append({"event_id": f"power-{index}", "room_id": "cold-a", "day": str(day), "duration_hours": outage})
        if chiller or index % 35 == 0:
            tables["maintenance"].append({"maintenance_id": f"maint-{index}", "equipment_id": "ref-a", "day": str(day),
                                          "status": "fault" if chiller else "serviced", "documentation": f"SYN-WORK-{index}"})
        if sanitation:
            tables["sanitation"].append({"event_id": f"clean-{index}", "room_id": "cold-a", "day": str(day),
                                        "status": "failed", "documentation": f"SYN-CLEAN-{index}"})
        for product, mix in zip(FINISHED, (.51, .27, .14)):
            spec = PRODUCTS[product]
            supplier = SUPPLIERS[(index + len(product)) % len(SUPPLIERS)]["id"]
            nominal = COMPANIES[company]["capacity"] * mix
            seasonal = 1 + .11 * math.sin(index * math.tau / 91)
            cancelled_orders = index >= len(weather) - 4 or rng.random() < .075
            demand = int(nominal * seasonal * rng.uniform(.84, 1.16) * (.65 if cancelled_orders else 1))
            receipt = int(nominal * rng.uniform(.85, 1.35))
            capacity = int(nominal * 1.22)
            lots = stock[product]
            opening = sum(batch["remaining_l"] for batch in lots)
            produced = min(capacity, receipt, max(0, int(nominal * seasonal * rng.uniform(1., 1.18) - opening * .28)))
            packaging = (last and product == "milk") or rng.random() < .034
            supplier_failure = rng.random() < .018
            handling = rng.random() < .015
            temperature_problem = max(room_c, tank_c, truck_c) > spec["risk_c"]
            reason = next((label for indicator, label in (
                (packaging, "packaging failure"), (supplier_failure, "supplier quality"),
                (sanitation, "sanitation problem"), (temperature_problem and chiller, "refrigeration failure"),
                (temperature_problem and truck_fault, "truck refrigeration problem"),
                (handling, "handling problem"), (temperature_problem, "temperature exposure"),
            ) if indicator), None)
            spoiled = min(produced, int(produced * rng.uniform(.035, .24))) if reason else 0
            expiry_loss = 0
            for batch in lots[:]:
                if batch["expires_on"] <= str(day):
                    expiry_loss += batch["remaining_l"]
                    batch.update(remaining_l=0, surplus_l=0, observed_on=str(day))
                    lots.remove(batch)
            cost = round(spec["cost"] / spec["raw"] * (1 + (ambient - 30) * .003), 3)
            key = f"{company}-{product}-{index}"

            def batch_record(batch_id, quantity):
                batch = {"batch_id": batch_id, "product_id": product, "produced_on": str(day),
                         "expires_on": str(day + timedelta(days=spec["shelf"])), "observed_on": str(day),
                         "remaining_l": quantity, "surplus_l": 0, "room_id": "cold-a",
                         "equipment_id": "ref-a", "supplier_id": supplier, "unit_cost": cost}
                tables["batches"].append(batch)
                return batch

            def inspection(batch_id, status, result):
                tables["quality"].append({"inspection_id": f"qa-{batch_id}", "batch_id": batch_id, "day": str(day),
                                           "status": status, "test_result": result, "documentation": f"SYN-QA-{batch_id}"})

            missing_release = last and product == "yogurt"
            good = produced - spoiled
            delayed = int(good * rng.uniform(.04, .13)) if delay > 6 and not missing_release and not last else 0
            if good:
                batch = batch_record(key, good - delayed)
                if not missing_release:
                    inspection(key, "released", "pass")
                    lots.append(batch)
                tables["telemetry"].append({"reading_id": f"store-{key}", "batch_id": key, "day": str(day),
                                            "room_id": "cold-a", "equipment_id": "ref-a", "max_c": min(room_c, spec["risk_c"] - .25)})
            if delayed:
                delayed_id = key + "-dispatch"
                lots.append(batch_record(delayed_id, delayed))
                inspection(delayed_id, "released", "pass")
                dispatch_after[delayed_id] = day + timedelta(days=spec["shelf"] + 1)
                tables["shipments"].append({"shipment_id": f"hold-{delayed_id}", "batch_id": delayed_id,
                                            "truck_id": "truck-a", "day": str(day), "quantity_l": 0,
                                            "peak_c": truck_c, "delay_hours": (spec["shelf"] + 1) * 24,
                                            "fefo_violation": 0})
            if spoiled:
                source = key + "-reject"
                batch_record(source, spoiled if last else 0)
                inspection(source, "rejected", "fail" if supplier_failure or sanitation else "not_tested")
                tables["telemetry"].append({"reading_id": f"store-{source}", "batch_id": source, "day": str(day),
                                            "room_id": "cold-a", "equipment_id": "ref-a", "max_c": room_c})
                if packaging:
                    tables["packaging"].append({"event_id": f"pack-{source}", "batch_id": source, "day": str(day),
                                               "status": "failed", "documentation": f"SYN-PACK-{key}"})
            sold = 0
            ready = [lot for lot in lots if dispatch_after.get(lot["batch_id"], day) <= day]
            fefo = len(ready) >= 2 and rng.random() < .029
            for lot in (reversed(ready) if fefo else ready):
                moved = min(lot["remaining_l"], demand - sold)
                if moved <= 0:
                    continue
                sold += moved
                lot["remaining_l"] -= moved
                lot.update(surplus_l=min(lot["surplus_l"], lot["remaining_l"]), observed_on=str(day))
                tables["shipments"].append({"shipment_id": f"ship-{lot['batch_id']}-{index}", "batch_id": lot["batch_id"],
                                            "truck_id": "truck-a", "day": str(day), "quantity_l": moved, "peak_c": truck_c,
                                            "delay_hours": delay, "fefo_violation": int(fefo)})
            lots[:] = [lot for lot in lots if lot["remaining_l"]]
            buffer = int(nominal * .1)
            for lot in lots:
                allocatable = max(0, lot["remaining_l"] - buffer)
                buffer = max(0, buffer - lot["remaining_l"])
                lot.update(observed_on=str(day), surplus_l=allocatable)
                if last and lot["batch_id"] != key:
                    tables["telemetry"].append({"reading_id": f"close-{lot['batch_id']}", "batch_id": lot["batch_id"],
                                                "day": str(day), "room_id": "cold-a", "equipment_id": "ref-a", "max_c": room_c})
            surplus = sum(lot["surplus_l"] for lot in lots)
            row = {"day": str(day), "product_id": product, "waste_l": spoiled + expiry_loss,
                   "surplus_loss_l": expiry_loss, "spoilage_l": spoiled, "surplus_l": surplus,
                   "produced_l": produced, "demand_l": demand, "sales_l": sold, "inventory_l": opening,
                   "supplier_receipts_l": receipt, "capacity_l": capacity, "outside_c": ambient, "room_c": room_c,
                   "tank_c": tank_c, "truck_c": truck_c, "energy_kwh": round(nominal * (.05 + .002 * max(0, ambient - 27)) + produced * .03, 2),
                   "unit_cost": cost, "power_outage_hours": outage, "refrigeration_failure": int(chiller),
                   "truck_failure": int(truck_fault), "supplier_quality_failure": int(supplier_failure),
                   "packaging_failure": int(packaging), "sanitation_failure": int(sanitation),
                   "handling_failure": int(handling), "distribution_delay_hours": delay, "fefo_violation": int(fefo)}
            if reason or expiry_loss:
                row["recorded_cause"] = reason or "expiry"
            tables["daily"].append(row)
    return {**tables, "metadata": {"currency": "QAR", "as_of": str(cutoff), "dataset": "synthetic", "seed": SEED}}
