
"""Relational synthetic Qatar operations history and persistent simulation state."""
import csv
import hashlib
import math
import random
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from .domain import COMPANIES, FINISHED, PRODUCTS, SEED, SUPPLIERS, ZONES, bounded

FIRST_DAY = date(2025, 1, 1)
DAYS = 546

SCHEMA = """
CREATE TABLE IF NOT EXISTS company(id TEXT PRIMARY KEY, name TEXT, region TEXT, capacity INTEGER, raw_supply INTEGER);
CREATE TABLE IF NOT EXISTS supplier(id TEXT PRIMARY KEY, name TEXT, route TEXT, share REAL, reliability REAL);
CREATE TABLE IF NOT EXISTS product(id TEXT PRIMARY KEY, name TEXT, shelf_days INTEGER, raw_units REAL);
CREATE TABLE IF NOT EXISTS weather(day TEXT PRIMARY KEY, max_c REAL, min_c REAL, source TEXT);
CREATE TABLE IF NOT EXISTS activity(day TEXT REFERENCES weather, company TEXT REFERENCES company,
  supplier TEXT REFERENCES supplier, supply_units INTEGER, transport_hours REAL, disruption REAL,
  raw_inventory INTEGER, electricity_kwh REAL, PRIMARY KEY(day, company));
CREATE TABLE IF NOT EXISTS sales(day TEXT REFERENCES weather, company TEXT REFERENCES company,
  product TEXT REFERENCES product, demand INTEGER, sold INTEGER, price REAL, promotion INTEGER,
  event TEXT, opening_inventory INTEGER, produced INTEGER, surplus INTEGER, waste INTEGER,
  PRIMARY KEY(day, company, product));
CREATE TABLE IF NOT EXISTS historical_batch(id TEXT PRIMARY KEY, day TEXT, company TEXT, product TEXT,
  expiration TEXT, quantity INTEGER, remaining INTEGER, zone TEXT, peak_c REAL, spoiled INTEGER,
  FOREIGN KEY(day, company, product) REFERENCES sales(day, company, product));
CREATE TABLE IF NOT EXISTS telemetry(day TEXT, company TEXT, zone TEXT, temperature_c REAL,
  device_efficiency REAL, equipment_failure INTEGER, electricity_kwh REAL,
  PRIMARY KEY(day, company, zone), FOREIGN KEY(day, company) REFERENCES activity(day, company));
CREATE TABLE IF NOT EXISTS historical_trade(id TEXT PRIMARY KEY, day TEXT REFERENCES weather,
  seller TEXT REFERENCES company, buyer TEXT REFERENCES company, product TEXT REFERENCES product,
  quantity INTEGER, total_qar REAL, status TEXT);
CREATE TABLE IF NOT EXISTS state(company TEXT PRIMARY KEY REFERENCES company, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT REFERENCES company,
  at TEXT, actor TEXT, event TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS listing(id TEXT PRIMARY KEY, seller TEXT REFERENCES company,
  batch TEXT, audience TEXT, quantity INTEGER, price_cents INTEGER, status TEXT);
CREATE TABLE IF NOT EXISTS requirement(id TEXT PRIMARY KEY, buyer TEXT REFERENCES company,
  product TEXT REFERENCES product, quantity INTEGER, max_cents INTEGER, audience TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS trade(id TEXT PRIMARY KEY, listing TEXT REFERENCES listing,
  buyer TEXT REFERENCES company, seller TEXT REFERENCES company, requester TEXT,
  requirement TEXT REFERENCES requirement, quantity INTEGER, total_cents INTEGER, status TEXT);
CREATE TABLE IF NOT EXISTS ledger(trade TEXT REFERENCES trade, company TEXT REFERENCES company,
  signed_cents INTEGER, quantity INTEGER, PRIMARY KEY(trade, company));
"""

def stable_seed(*parts):
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")

def seasonal_event(day):
    ramadan = ((date(2025, 3, 1), date(2025, 3, 29)), (date(2026, 2, 18), date(2026, 3, 19)))
    if any(start <= day <= end for start, end in ramadan):
        return "ramadan"
    if (day.month, day.day) in {(3, 30), (3, 20), (12, 18), (5, 27), (6, 6)}:
        return "holiday"
    return "regular"

@contextmanager
def connect(path):
    conn = sqlite3.connect(path, timeout=15)
    try:
        with conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
    finally:
        conn.close()

def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT COUNT(*) FROM weather").fetchone()[0]:
            return
        generate(conn)

def generate(conn):
    rng = random.Random(SEED)
    conn.executemany("INSERT INTO company VALUES(?,?,?,?,?)",
        [(key, row["name"], row["region"], row["capacity"], row["supply"]) for key, row in COMPANIES.items()])
    conn.executemany("INSERT INTO supplier VALUES(?,?,?,?,?)", [tuple(s.values()) for s in SUPPLIERS])
    conn.executemany("INSERT INTO product VALUES(?,?,?,?)",
        [(key, item["name"], item["shelf"], item["raw"]) for key, item in PRODUCTS.items()])
    stock = {(c, p): [] for c in COMPANIES for p in FINISHED}
    previous = {(c, p): 0 for c in COMPANIES for p in FINISHED}
    raw_stock = dict.fromkeys(COMPANIES, 0)
    for i in range(DAYS):
        day = FIRST_DAY + timedelta(days=i)
        high = round(34 + 10.5 * math.cos((day.timetuple().tm_yday - 206) * math.tau / 365) + rng.gauss(0, 1.65), 2)
        conn.execute("INSERT INTO weather VALUES(?,?,?,?)", (str(day), high, round(high - 8.6, 2), "synthetic Qatar climatology"))
        daily_disruption = rng.uniform(.25, .65) if rng.random() < .055 else 0.
        trade_units = 380 if daily_disruption and i % 2 == 0 else 0
        if trade_units:
            transferred = min(raw_stock["safa"], trade_units)
            raw_stock["safa"] -= transferred
            raw_stock["hayat"] += transferred
            if transferred:
                conn.execute("INSERT INTO historical_trade VALUES(?,?,?,?,?,?,?,?)",
                    (f"H-{i}", str(day), "safa", "hayat", "raw", transferred, round(transferred * 2.45, 2), "simulated complete"))
        for company, info in COMPANIES.items():
            disruption = daily_disruption * (1 if company == "hayat" else .55)
            supply = int(info["supply"] * (.96 + rng.uniform(-.07, .07)) * (1 - disruption))
            route = SUPPLIERS[1 if disruption else 0]
            transport = 2.1 + 13 * disruption
            failure = rng.random() < .043
            temperatures = []
            for zone, spec in ZONES.items():
                efficiency = .42 if failure and zone in {"cold", "tanks"} else .94
                load = spec["leak"] * max(0, high - spec["target"]) + spec["heat"]
                residual = max(0, load - spec["cool"] * efficiency)
                temperature = round(spec["target"] + .15 + residual / spec["mass"] * 6, 2)
                kwh = round(24 * min(load, spec["cool"] * efficiency) / spec["cop"], 2)
                temperatures.append((zone, temperature, efficiency, int(efficiency < .5), kwh))
            cold = next(item[1] for item in temperatures if item[0] == "cold")
            event = seasonal_event(day)
            counts = []
            raw = supply + int(raw_stock[company] * .55)
            capacity = info["capacity"]
            for product, share in zip(FINISHED, (.53, .24, .055)):
                item = PRODUCTS[product]
                promo = int((i + len(product) + len(company)) % 19 < 3)
                price = round(item["price"] * (.9 if promo else 1), 2)
                factor = 1 + .07 * (day.weekday() >= 4) + .12 * (event == "ramadan") + .14 * promo
                trend = 1 + .08 * i / DAYS + (high - 34) * (.006 if product != "cheese" else -.002)
                demand = max(0, round(info["capacity"] * share * factor * trend * rng.uniform(.9, 1.1)))
                batches = stock[company, product]
                opening = sum(batch[1] for batch in batches)
                loss = 0
                for batch in batches:
                    if batch[2] <= i or (cold > 5 and rng.random() < min(.9, (cold - 5) * .25)):
                        loss += batch[1]
                        conn.execute("UPDATE historical_batch SET remaining=0, spoiled=spoiled+?, peak_c=MAX(peak_c,?) WHERE id=?", (batch[1], cold, batch[0]))
                        batch[1] = 0
                planned = max(0, int((previous[company, product] or demand) * 1.09) - sum(batch[1] for batch in batches))
                produced = min(planned, capacity, int(raw / item["raw"]))
                capacity -= produced
                raw -= produced * item["raw"]
                batch_id = f"B-{company}-{product}-{i}"
                batches.append([batch_id, produced, i + item["shelf"]])
                remaining_demand = demand
                for batch in batches:
                    used = min(batch[1], remaining_demand)
                    batch[1] -= used
                    remaining_demand -= used
                sold = demand - remaining_demand
                previous[company, product] = sold
                surplus = sum(batch[1] for batch in batches)
                counts.append((str(day), company, product, demand, sold, price, promo, event, opening, produced, surplus, loss))
                conn.execute("INSERT INTO sales VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", counts[-1])
                conn.execute("INSERT INTO historical_batch VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (batch_id, str(day), company, product, str(day + timedelta(days=item["shelf"])), produced, batches[-1][1], "cold", cold, 0))
                for batch in batches[:-1]:
                    conn.execute("UPDATE historical_batch SET remaining=?, peak_c=MAX(peak_c,?) WHERE id=?", (batch[1], cold, batch[0]))
                stock[company, product] = [batch for batch in batches if batch[1]]
            raw_stock[company] = int(bounded(raw, 0, info["capacity"]))
            energy = sum(row[-1] for row in temperatures) + sum(row[9] * PRODUCTS[row[2]]["energy"] for row in counts)
            conn.execute("INSERT INTO activity VALUES(?,?,?,?,?,?,?,?)", (str(day), company, route["id"], supply, transport, disruption, raw_stock[company], round(energy, 2)))
            conn.executemany("INSERT INTO telemetry VALUES(?,?,?,?,?,?,?)", [(str(day), company, *row) for row in temperatures])

def export(path, target):
    target.mkdir(parents=True, exist_ok=True)
    tables = "company supplier product weather activity sales historical_batch telemetry historical_trade".split()
    with connect(path) as conn:
        for table in tables:
            cursor = conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
            with (target / f"{table}.csv").open("w", newline="", encoding="utf-8") as output:
                writer = csv.writer(output)
                writer.writerow([column[0] for column in cursor.description])
                writer.writerows(cursor)
