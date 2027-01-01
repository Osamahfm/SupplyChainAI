"""Transactional order processing for a single local operations workspace."""
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import date, datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS products(
 sku TEXT PRIMARY KEY, name TEXT NOT NULL, stock INTEGER NOT NULL CHECK(stock >= 0));
CREATE TABLE IF NOT EXISTS offers(
 id INTEGER PRIMARY KEY, supplier TEXT NOT NULL, sku TEXT NOT NULL REFERENCES products,
 available INTEGER NOT NULL CHECK(available >= 0), cents INTEGER NOT NULL,
 days INTEGER NOT NULL, reliability INTEGER NOT NULL, UNIQUE(supplier, sku));
CREATE TABLE IF NOT EXISTS orders(
 id TEXT PRIMARY KEY, customer TEXT NOT NULL, sku TEXT NOT NULL REFERENCES products,
 qty INTEGER NOT NULL, reserved INTEGER NOT NULL DEFAULT 0, build INTEGER NOT NULL DEFAULT 0,
 stage TEXT NOT NULL, hold TEXT NOT NULL DEFAULT '',
 tracking TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS purchases(
 order_id TEXT NOT NULL REFERENCES orders, offer_id INTEGER NOT NULL REFERENCES offers,
 supplier TEXT NOT NULL, qty INTEGER NOT NULL, cents INTEGER NOT NULL, days INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, at TEXT NOT NULL, order_id TEXT, sender TEXT NOT NULL,
 recipient TEXT NOT NULL, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_jobs(
 order_id TEXT PRIMARY KEY REFERENCES orders, phase TEXT NOT NULL, due REAL NOT NULL,
 managed INTEGER NOT NULL, quotes TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS route_jobs(
 order_id TEXT PRIMARY KEY REFERENCES orders, phase TEXT NOT NULL, due REAL NOT NULL,
 managed INTEGER NOT NULL, quotes TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS comparison_reviews(order_id TEXT PRIMARY KEY REFERENCES orders,review TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_policy(role TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS retailer_profiles(customer TEXT PRIMARY KEY COLLATE NOCASE, weights TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS route_decisions(order_id TEXT PRIMARY KEY REFERENCES orders,weights TEXT NOT NULL,ranking TEXT);
CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, payload TEXT NOT NULL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_controls(
 order_id TEXT PRIMARY KEY REFERENCES orders, origin_role TEXT NOT NULL,
 supervised INTEGER NOT NULL, release_at TEXT, first_due TEXT, current_due TEXT,
 dispatch_due TEXT, delivered_at TEXT);
CREATE TABLE IF NOT EXISTS order_intake(
 order_id TEXT PRIMARY KEY REFERENCES orders, buyer_due_at TEXT,
 replenishment INTEGER NOT NULL DEFAULT 0 CHECK(replenishment IN (0,1)));
CREATE TABLE IF NOT EXISTS route_awards(
 order_id TEXT NOT NULL REFERENCES orders, version INTEGER NOT NULL, quotes TEXT NOT NULL,
 PRIMARY KEY(order_id,version));
CREATE TABLE IF NOT EXISTS supplier_withdrawals(
 order_id TEXT NOT NULL REFERENCES orders, version INTEGER NOT NULL,
 offer_id INTEGER NOT NULL REFERENCES offers, details TEXT NOT NULL,
 PRIMARY KEY(order_id,version));
"""
STAGES = ["Awaiting stock", "Awaiting materials", "In production", "Awaiting warehouse receipt",
          "Ready to dispatch", "In transit", "Delivered"]

class Conflict(ValueError):
    pass

def now(stamp=None):
    value = datetime.now(timezone.utc) if stamp is None else datetime.fromtimestamp(stamp, timezone.utc)
    return value.isoformat(timespec="milliseconds")

def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def initialize(path):
    with closing(connect(path)) as db:
        from . import market
        from . import planning
        db.executescript(SCHEMA + market.SCHEMA + planning.SCHEMA)
        with db:
            market.migrate(db)

def string(data, key, limit=100):
    value = data.get(key)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError(f"Enter a valid {key} (up to {limit} characters).")
    return value.strip()

def integer(data, key, low=0, high=1000000):
    value = data.get(key)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key.capitalize()} must be a whole number from {low} to {high}.")
    return value

def order_intake(db, oid, data, replenishment=False):
    value = data.get("buyer_deadline")
    deadline = None
    if value is not None and value != "":
        try:
            day = date.fromisoformat(string(data,"buyer_deadline",10)).isoformat()
            if day != value:
                raise ValueError
        except ValueError as exc:
            raise ValueError("Enter the buyer delivery deadline as YYYY-MM-DD.") from exc
        if data.get("release_on") and date.fromisoformat(string(data,"release_on",10)) > date.fromisoformat(day):
            raise ValueError("The buyer delivery deadline cannot be before the scheduled release date.")
        deadline = day + "T23:59:59.999+00:00"
    if deadline or replenishment:
        db.execute("INSERT INTO order_intake VALUES(?,?,?)", (oid,deadline,int(replenishment)))

def record_delivery(db, oid):
    db.execute("""INSERT INTO order_controls(order_id, origin_role, supervised, delivered_at)
                  VALUES(?,'Retailer',0,?) ON CONFLICT(order_id)
                  DO UPDATE SET delivered_at=excluded.delivered_at""", (oid,now()))

AGENT_ROLES = frozenset({"Retailer", "Coordinator", "Supplier", "Factory", "Warehouse"})
PEER_ROLES = AGENT_ROLES - {"Coordinator"}


def event(db, order, sender, recipient, message):
    """Record communication through the central broker, not peer-to-peer.

    External customer/operator inputs are not agent messages. Relaying an
    internal notice records two communication hops, not two business actions.
    """
    if sender in PEER_ROLES and recipient in PEER_ROLES:
        hops = ((sender, "Coordinator", f"{message} [For relay to {recipient}]"),
                ("Coordinator", recipient, f"{message} [Relayed from {sender}]"))
    else:
        hops = ((sender, recipient, message),)
    return [db.execute("INSERT INTO events(at,order_id,sender,recipient,message) VALUES(?,?,?,?,?)",
                       (now(), order, source, target, text)).lastrowid
            for source, target, text in hops]

# Preserve earlier ledger records unchanged, but do not surface the retired
# service's messages or comparisons in the current five-agent interface.
_PEER_SQL = "('Retailer','Supplier','Factory','Warehouse')"
CURRENT_EVENT = ("sender <> 'Carrier' AND recipient <> 'Carrier' AND lower(message) NOT LIKE '%carrier%' "
                 "AND lower(message) NOT LIKE '%transport%' "
                 f"AND NOT (sender IN {_PEER_SQL} AND recipient IN {_PEER_SQL})")

def retired_plan(plan):
    return "carrier" in plan or len(plan.get("fees", [])) > 3

def historical_plan_view(plan):
    if not plan or not retired_plan(plan):
        return plan
    return {**{key: value for key, value in plan.items() if key != "carrier"},
            "bids": [bid for bid in plan.get("bids", []) if bid.get("role") != "Carrier"],
            "fees": plan.get("fees", [])[:3], "historical_configuration": True}

def product(db, sku):
    row = db.execute("SELECT * FROM products WHERE sku=?", (sku,)).fetchone()
    if not row:
        raise ValueError("Register this SKU in Inventory first.")
    return row

def get_order(db, oid):
    row = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not row:
        raise ValueError("Order not found.")
    return row

def allocate(db, oid, need, offers):
    # Compare in the same units as the original utility model, normalized to this offer set.
    price_max = max(o["cents"] for o in offers)
    days_max = max(o["days"] for o in offers)
    def score(o):
        return (.55 * o["cents"]/price_max + .30 * o["days"]/days_max
                + .15 * (1-o["reliability"]/100), o["id"])
    left = need
    for offer in sorted(offers, key=score):
        qty = min(left, offer["available"])
        db.execute("UPDATE offers SET available=available-? WHERE id=?", (qty, offer["id"]))
        db.execute("INSERT INTO purchases VALUES(?,?,?,?,?,?)",
                   (oid, offer["id"], offer["supplier"], qty, offer["cents"], offer["days"]))
        event(db, oid, "Factory", "Coordinator", f"Allocated from {offer['supplier']}: {qty} material units using price, lead time and reliability.")
        left -= qty
        if not left:
            break
    db.execute("UPDATE orders SET build=? WHERE id=?", (need, oid))


def plan(db, oid):
    order = get_order(db, oid)
    sku = order["sku"]
    remaining = order["qty"] - order["reserved"]
    take = min(product(db, sku)["stock"], remaining)
    if take:
        db.execute("UPDATE products SET stock=stock-? WHERE sku=?", (take, sku))
        db.execute("UPDATE orders SET reserved=reserved+? WHERE id=?", (take, oid))
    need = remaining - take
    event(db, oid, "Warehouse", "Factory", f"Reserved {take} more finished units. Production shortfall: {need}.")
    stage = "Ready to dispatch"
    if need:
        offers = db.execute("SELECT * FROM offers WHERE sku=? AND available>0 ORDER BY id", (sku,)).fetchall()
        event(db, oid, "Factory", "Coordinator", f"Checking supplier offers for {need} units of {sku}.")
        for offer in offers:
            event(db, oid, "Factory", "Coordinator",
                  f"{offer['supplier']} offers {offer['available']} units at ${offer['cents']/100:.2f}, {offer['days']} day lead.")
        if sum(o["available"] for o in offers) < need:
            stage = "Awaiting stock"
            event(db, oid, "Coordinator", "Operator", "Insufficient material. Add warehouse stock or supplier availability, then retry planning.")
        else:
            allocate(db, oid, need, offers)
            stage = "Awaiting materials"
    db.execute("UPDATE orders SET stage=? WHERE id=?", (stage, oid))
    if stage == "Ready to dispatch":
        event(db, oid, "Warehouse", "Coordinator", "All units allocated. Ready for direct retailer handoff.")

def apply(db, data):
    action = string(data, "action")
    if action == "agent_preferences":
        from .routing import update_agent_preferences
        return update_agent_preferences(db,data)
    if action in ("market_start","market_stop"):
        from . import market
        return market.configure(db, action=="market_start")
    if action == "market_demand":
        from .market import record_demand
        return record_demand(db, data)
    if action in ("withdraw_supplier", "confirm_handoff"):
        from .agents import confirm_handoff
        from .recovery import withdraw
        return (withdraw if action == "withdraw_supplier" else confirm_handoff)(db, data)
    if action == "demand_history":
        from .planning import save_history
        return save_history(db, data)
    scheduled_replenishment = (action == "order" and data.get("autonomous") is True
                               and data.get("supervised") is True and data.get("release_on"))
    if action == "replenish" or scheduled_replenishment:
        from .planning import replenish
        return replenish(db, data)
    if action in ("agent_run", "delegate") or (action == "order" and data.get("autonomous") is True):
        from .agents import start
        return start(db, data)
    if action in ("product", "receive", "offer", "order"):
        sku = string(data, "sku", 40).upper()
        if action == "product":
            if db.execute("SELECT 1 FROM products WHERE sku=?", (sku,)).fetchone():
                raise Conflict("This SKU already exists.")
            qty = integer(data, "quantity")
            db.execute("INSERT INTO products VALUES(?,?,?)", (sku, string(data,"name"), qty))
            event(db, None, "Operator", "Warehouse", f"Registered {sku} with {qty} finished units.")
            return {}
        product(db, sku)
        if action == "receive":
            qty = integer(data, "quantity", 1)
            db.execute("UPDATE products SET stock=stock+? WHERE sku=?", (qty, sku))
            event(db, None, "Operator", "Warehouse", f"Received {qty} finished units of {sku}.")
            return {}
        if action == "offer":
            values = (string(data,"supplier"), sku, integer(data,"available"), integer(data,"cents",1,100000000),
                      integer(data,"days",1,1000), integer(data,"reliability",0,100))
            db.execute("""INSERT INTO offers(supplier,sku,available,cents,days,reliability) VALUES(?,?,?,?,?,?)
                       ON CONFLICT(supplier,sku) DO UPDATE SET available=excluded.available,cents=excluded.cents,
                       days=excluded.days,reliability=excluded.reliability""", values)
            event(db, None, "Operator", "Factory", f"Updated {values[0]} offer for {sku}: {values[2]} free material units.")
            return {}
        oid = "SC-" + uuid.uuid4().hex[:12].upper()
        qty = integer(data, "quantity", 1)
        db.execute("INSERT INTO orders(id,customer,sku,qty,stage,created) VALUES(?,?,?,?,?,?)",
                   (oid, string(data,"customer"), sku, qty, STAGES[0], now()))
        order_intake(db,oid,data)
        event(db, oid, "Coordinator", "Warehouse", f"Retailer requested {qty} units of {sku} for {data['customer'].strip()}.")
        plan(db, oid)
        return {"order": oid}
    if action not in ("hold", "release", "advance"):
        raise ValueError("Unknown workspace command. Refresh the app and restart Launch.cmd if necessary.")
    oid = string(data, "order")
    order = get_order(db, oid)
    stage = order["stage"]
    if stage != data.get("expected") or stage in ("Delivered","Unfulfilled"):
        raise Conflict("Order status changed. Refresh and review its current state.")
    if action == "advance" and db.execute("SELECT 1 FROM agent_jobs WHERE order_id=?1 UNION ALL SELECT 1 FROM route_jobs WHERE order_id=?1", (oid,)).fetchone():
        raise Conflict("This order is controlled by its agents.")
    if action == "hold" and not order["hold"]:
        note = string(data, "note", 300)
        db.execute("UPDATE orders SET hold=? WHERE id=?", (note, oid))
        event(db, oid, "Coordinator", "Operator", "Order held: " + note)
    elif action == "release" and order["hold"]:
        note = string(data, "note", 300)
        db.execute("UPDATE orders SET hold='' WHERE id=?", (oid,))
        event(db, oid, "Operator", "Coordinator", "Hold resolved: " + note)
    elif action == "advance" and not order["hold"]:
        if stage == STAGES[0]:
            plan(db, oid)
        else:
            sender, recipient, msg = {
                STAGES[1]: ("Factory","Coordinator","Operator confirmed all allocated material was received."),
                STAGES[2]: ("Factory","Warehouse","Operator confirmed production complete."),
                STAGES[3]: ("Warehouse","Coordinator","Finished goods received and reserved for dispatch."),
                STAGES[4]: ("Warehouse","Retailer","Direct dispatch confirmed."),
                STAGES[5]: ("Retailer","Coordinator","Retailer delivery confirmed.")
            }[stage]
            if stage == STAGES[3]:
                db.execute("UPDATE orders SET reserved=reserved+build WHERE id=?", (oid,))
            if stage == STAGES[4]:
                ref = string(data,"tracking")
                db.execute("UPDATE orders SET tracking=?, reserved=0 WHERE id=?", (ref, oid))
                msg += f" Reference: {ref}."
            if stage == STAGES[5]:
                record_delivery(db,oid)
            db.execute("UPDATE orders SET stage=? WHERE id=?", (STAGES[STAGES.index(stage)+1], oid))
            event(db, oid, sender, recipient, msg)
    else:
        raise Conflict("This action is unavailable in the current order state.")
    return {"order": oid}

def command(path, data):
    token = string(data, "request_id", 100)
    payload = json.dumps(data, sort_keys=True)
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT * FROM requests WHERE id=?", (token,)).fetchone()
        if previous:
            if previous["payload"] != payload:
                raise Conflict("Request reference already used.")
            return json.loads(previous["result"])
        result = apply(db, data)
        db.execute("INSERT INTO requests VALUES(?,?,?)", (token, payload, json.dumps(result)))
        return result

def snapshot(path):
    queries = {"products":"SELECT * FROM products ORDER BY sku",
               "offers":"SELECT * FROM offers ORDER BY supplier,sku",
               "orders":"""SELECT o.*, COALESCE(r.phase,j.phase) AS agent_phase,
                           COALESCE(c.origin_role,'Retailer') AS origin_role, COALESCE(c.supervised,0) AS supervised,
                           c.release_at,c.first_due,c.current_due,c.dispatch_due,c.delivered_at,
                           intake.buyer_due_at, COALESCE(intake.replenishment,0) AS replenishment
                           FROM orders o LEFT JOIN agent_jobs j ON o.id=j.order_id
                           LEFT JOIN route_jobs r ON o.id=r.order_id LEFT JOIN order_controls c ON c.order_id=o.id
                           LEFT JOIN order_intake intake ON intake.order_id=o.id
                           ORDER BY o.rowid DESC""",
               "purchases":"SELECT purchases.*,offer_id AS id FROM purchases ORDER BY rowid",
               "events":"SELECT * FROM events WHERE " + CURRENT_EVENT + " ORDER BY seq DESC"}
    with closing(connect(path)) as db, db:
        db.execute("BEGIN")
        result = {name:[dict(r) for r in db.execute(sql)] for name, sql in queries.items()}
        for order in result["orders"]:
            order.pop("carrier", None)  # compatibility with existing SQLite files
        from . import market
        result["market"] = market.state(db)
        result["profiles"] = {r["customer"]:json.loads(r["weights"]) for r in db.execute("SELECT * FROM retailer_profiles")}
        result["decisions"] = {r["order_id"]:{"weights":json.loads(r["weights"]), "ranked":json.loads(r["ranking"] or "[]")}
                               for r in db.execute("SELECT * FROM route_decisions")}
        for decision in result["decisions"].values():
            if any(retired_plan(plan) for plan in decision["ranked"]):
                decision.update(ranked=[], historical_configuration=True)
        from .routing import FACTORIES, WAREHOUSES, agent_policy
        result["agent_preferences"] = agent_policy(db)
        result["services"] = {role:[dict(name=name,rate=rate,days=days,batch=batch,reliability=round(rel*100,5))
                                    for name,rate,days,batch,rel in options]
                              for role,options in (("Factory",FACTORIES),("Warehouse",WAREHOUSES))}
        result["network_options"] = {
            "Factory":[bid[0] for bid in FACTORIES],"Warehouse":[bid[0] for bid in WAREHOUSES],
        }
        from .recovery import attach_history
        attach_history(db, result)
        result["reviews"]={r["order_id"]:json.loads(r["review"]) for r in db.execute("SELECT * FROM comparison_reviews")
                           if not result["decisions"].get(r["order_id"],{}).get("historical_configuration")}
        result["delivery_kpis"] = delivery_kpis(result["orders"])
        from .evaluation import model_info
        result["model_info"] = model_info()
        return result


def delivery_kpis(orders):
    stamp = now()
    counts = dict(on_time=0,late=0,overdue=0,unfulfilled=0,open=0,unconfirmed=0,without_deadline=0)
    for order in orders:
        deadline = order["buyer_due_at"]
        delivered = order["delivered_at"]
        if not deadline:
            status = "without_deadline"
        elif order["stage"] == "Delivered":
            status = ("on_time" if delivered <= deadline else "late") if delivered else "unconfirmed"
        elif order["stage"] == "Unfulfilled":
            status = "unfulfilled"
        else:
            status = "overdue" if deadline < stamp else "open"
        order["buyer_delivery_status"] = status
        counts[status] += 1
    confirmed = counts["on_time"] + counts["late"]
    return dict(counts,confirmed_with_deadline=confirmed,
                on_time_rate=round(100*counts["on_time"]/confirmed,1) if confirmed else None)
