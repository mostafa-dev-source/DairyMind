
"""Private inventory, explicit sharing, and atomic bilateral simulated trade."""
import json
import math
from uuid import uuid4

from .domain import COMPANIES, PRODUCTS, ZONES, Scenario
from .simulation import RuleError, add_batch, eligible, inventory

def id_for(prefix):
    return f"{prefix}-{uuid4().hex[:12]}"

def audience_keys(audience, owner):
    if not audience or any(key not in COMPANIES or key == owner for key in audience):
        raise RuleError("Choose at least one other company to share with.")
    return sorted(set(audience))

def private_batch(state, key):
    batch = next((b for b in state["batches"] if b["id"] == key and b["quantity"]), None)
    if batch is None:
        raise RuleError("Batch unavailable.")
    return batch

def logistics(seller, buyer, scenario):
    a, b = COMPANIES[seller], COMPANIES[buyer]
    dy = (a["lat"] - b["lat"]) * 111
    dx = (a["lon"] - b["lon"]) * 111 * math.cos(math.radians((a["lat"] + b["lat"]) / 2))
    distance = round(math.hypot(dx, dy) * 1.3, 1)
    return distance, round(1.5 + distance / 58 + scenario.delay, 2)

def usable(state, batch, hour, transit):
    zone = state["zones"][batch["zone"]]
    return zone["sensor"] and zone["temperature"] <= ZONES[batch["zone"]]["limit"] and eligible(batch, hour, transit)

def reserved(conn, company, batch):
    return conn.execute("SELECT COALESCE(SUM(quantity),0) FROM listing WHERE seller=? AND batch=? AND status='open'", (company, batch)).fetchone()[0]

def publish(conn, state, batch_id, quantity, cents, audience):
    owner = state["company"]
    batch = private_batch(state, batch_id)
    if not usable(state, batch, state["hour"], 2) or quantity > batch["quantity"] - reserved(conn, owner, batch_id):
        raise RuleError("Only released, documented stock with cold-chain clearance and unlisted quantity may be shared.")
    key = id_for("offer")
    conn.execute("INSERT INTO listing VALUES(?,?,?,?,?,?,?)",
                 (key, owner, batch_id, json.dumps(audience_keys(audience, owner)), quantity, cents, "open"))
    return key

def require(conn, state, product, quantity, cents, audience):
    owner = state["company"]
    key = id_for("need")
    conn.execute("INSERT INTO requirement VALUES(?,?,?,?,?,?,?)",
                 (key, owner, product, quantity, cents, json.dumps(audience_keys(audience, owner)), "open"))
    return key

def quote(offer, batch, seller, buyer, scenario, needed):
    a, b = seller["company"], buyer["company"]
    seller_delay = seller["scenario"]["delay"]
    scenario = scenario.model_copy(update={"delay": max(scenario.delay, seller_delay)})
    distance, transit = logistics(a, b, scenario)
    hour = max(seller["hour"], buyer["hour"])
    chilled = "tanks" if batch["product"] == "raw" else "cold"
    room = buyer["zones"][chilled]
    if (offer["status"] != "open" or seller["emergency"] or buyer["emergency"] or batch["produced"] > buyer["hour"]
            or not usable(seller, batch, hour, transit + 8)
            or not room["sensor"] or room["temperature"] > ZONES[chilled]["limit"] or transit > 16):
        return None
    storage = max(0, COMPANIES[b]["storage"] - inventory(buyer))
    quantity = min(offer["quantity"], batch["quantity"], needed, storage, int(10500 / (1 + scenario.delay / 12)))
    if quantity <= 0:
        return None
    price = offer["price_cents"] / 100
    benchmark = PRODUCTS[batch["product"]]["price"]
    shelf = batch["expires"] - hour
    score = (.35 * quantity / max(1, needed) + .19 * max(0, 1 - transit / 16)
             + .15 * min(1, shelf / 72) + .14 * min(1, benchmark / price) + .17 * COMPANIES[a]["reliability"])
    return {"id": offer["id"], "seller": a, "seller_name": COMPANIES[a]["name"], "product": batch["product"],
            "quantity": quantity, "available": min(offer["quantity"], batch["quantity"]), "price": price, "total": round(quantity * price, 2),
            "distance_km": distance, "hours": transit, "remaining_hours": shelf, "score": round(score, 3),
            "reliability": COMPANIES[a]["reliability"], "quality": batch["documentation"],
            "cold_chain": "Chilled simulation route (8 h shelf-life buffer)"}

def visible(conn, state, scenario, raw_shortage, load_state):
    company = state["company"]
    matches, listings, requirements = [], [], []
    open_needs = conn.execute("SELECT * FROM requirement WHERE status='open' ORDER BY id").fetchall()
    own_needs = [row for row in open_needs if row["buyer"] == company]
    for row in conn.execute("SELECT * FROM listing WHERE status='open' ORDER BY id"):
        audience = json.loads(row["audience"])
        if row["seller"] == company:
            listings.append({"id": row["id"], "batch": row["batch"], "quantity": row["quantity"],
                             "price": row["price_cents"] / 100, "audience": audience})
            continue
        if company not in audience:
            continue
        seller = load_state(conn, row["seller"])
        try:
            batch = private_batch(seller, row["batch"])
        except RuleError:
            continue
        compatible_needs = [need for need in own_needs if need["product"] == batch["product"] and row["price_cents"] <= need["max_cents"]]
        needed = max((need["quantity"] for need in compatible_needs), default=raw_shortage if batch["product"] == "raw" else 0) or row["quantity"]
        match = quote(row, batch, seller, state, scenario, needed)
        if match:
            matches.append(match)
    for row in open_needs:
        audience = json.loads(row["audience"])
        if row["buyer"] == company or company in audience:
            requirements.append({"id": row["id"], "buyer": row["buyer"], "buyer_name": COMPANIES[row["buyer"]]["name"],
                                 "product": row["product"], "quantity": row["quantity"], "max_price": row["max_cents"] / 100,
                                 **({"audience": audience} if row["buyer"] == company else {})})
    trades = [dict(row) for row in conn.execute("SELECT * FROM trade WHERE buyer=? OR seller=? ORDER BY rowid DESC LIMIT 50", (company, company))]
    ledger = [dict(row) for row in conn.execute("SELECT * FROM ledger WHERE company=? ORDER BY rowid DESC LIMIT 50", (company,))]
    return {"matches": sorted(matches, key=lambda m: (-m["score"], m["id"])), "listings": listings,
            "requirements": requirements, "trades": trades, "ledger": ledger}

def trade_request(conn, actor, listing, quantity, load_state, requirement=None):
    row = conn.execute("SELECT * FROM listing WHERE id=? AND status='open'", (listing,)).fetchone()
    if row is None:
        raise RuleError("Listing unavailable.")
    seller_key = row["seller"]
    buyer_key = actor
    if requirement:
        need = conn.execute("SELECT * FROM requirement WHERE id=? AND status='open'", (requirement,)).fetchone()
        if (need is None or seller_key != actor or actor not in json.loads(need["audience"])
                or need["max_cents"] < row["price_cents"] or quantity > need["quantity"]):
            raise RuleError("Shared requirement unavailable or incompatible.")
        buyer_key = need["buyer"]
    if buyer_key == seller_key or buyer_key not in json.loads(row["audience"]):
        raise RuleError("Listing unavailable.")
    seller, buyer = load_state(conn, seller_key), load_state(conn, buyer_key)
    batch = private_batch(seller, row["batch"])
    if requirement and need["product"] != batch["product"]:
        raise RuleError("Material incompatible with the requirement.")
    buyer_scenario = Scenario(**buyer["scenario"])
    match = quote(row, batch, seller, buyer, buyer_scenario, quantity)
    if not match or match["quantity"] < quantity:
        raise RuleError("Quantity, shelf life, cold-chain conditions, or capacity changed.")
    if conn.execute("SELECT 1 FROM trade WHERE listing=? AND buyer=? AND status='pending'", (listing, buyer_key)).fetchone():
        raise RuleError("A pending transaction already exists for this buyer and listing.")
    key = id_for("trade")
    conn.execute("INSERT INTO trade VALUES(?,?,?,?,?,?,?,?,?)",
                 (key, listing, buyer_key, seller_key, actor, requirement, quantity, quantity * row["price_cents"], "pending"))
    return key

def settle_inventory(seller, buyer, batch, quantity, cents):
    transferred = add_batch(buyer, batch["product"], quantity, template=batch)
    batch["quantity"] -= quantity
    seller["finance_cents"] += cents
    buyer["finance_cents"] -= cents
    seller["metrics"]["trade_revenue"] += cents / 100
    buyer["metrics"]["trade_cost"] += cents / 100
    return transferred

def trade_review(conn, actor, key, approve, load_state, save_state):
    trade = conn.execute("SELECT * FROM trade WHERE id=?", (key,)).fetchone()
    if trade is None or actor not in {trade["buyer"], trade["seller"]}:
        raise RuleError("Transaction unavailable.")
    if trade["status"] != "pending":
        return trade["status"]
    if not approve:
        conn.execute("UPDATE trade SET status='rejected' WHERE id=?", (key,))
        return "rejected"
    if actor == trade["requester"]:
        raise RuleError("The counterparty must give the second approval.")
    offer = conn.execute("SELECT * FROM listing WHERE id=?", (trade["listing"],)).fetchone()
    seller, buyer = load_state(conn, trade["seller"]), load_state(conn, trade["buyer"])
    batch = private_batch(seller, offer["batch"])
    match = quote(offer, batch, seller, buyer, Scenario(**buyer["scenario"]), trade["quantity"])
    if not match or match["quantity"] < trade["quantity"]:
        raise RuleError("The transfer no longer meets quantity, shelf-life or cold-chain constraints.")
    if trade["requirement"]:
        need = conn.execute("SELECT * FROM requirement WHERE id=?", (trade["requirement"],)).fetchone()
        if need["status"] != "open" or need["quantity"] < trade["quantity"]:
            raise RuleError("The requirement no longer has enough open quantity.")
        conn.execute("UPDATE requirement SET quantity=quantity-?,status=CASE WHEN quantity=? THEN 'filled' ELSE 'open' END WHERE id=?",
                     (trade["quantity"], trade["quantity"], need["id"]))
    settle_inventory(seller, buyer, batch, trade["quantity"], trade["total_cents"])
    conn.execute("UPDATE listing SET quantity=quantity-?,status=CASE WHEN quantity=? THEN 'sold' ELSE 'open' END WHERE id=?",
                 (trade["quantity"], trade["quantity"], offer["id"]))
    conn.execute("UPDATE trade SET status='complete' WHERE id=?", (key,))
    conn.executemany("INSERT INTO ledger VALUES(?,?,?,?)", [
        (key, trade["seller"], trade["total_cents"], -trade["quantity"]),
        (key, trade["buyer"], -trade["total_cents"], trade["quantity"]),
    ])
    save_state(conn, seller)
    save_state(conn, buyer)
    return "complete"
