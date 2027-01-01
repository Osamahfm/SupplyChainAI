"""Durable, order-scoped agent turns for the local supply network."""
import logging
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import date, datetime, time as midnight, timezone

from . import routing
from .knowledge import retrieve
from .operations import STAGES, Conflict, allocate, connect, event, get_order, integer, now, order_intake, product, record_delivery, string

TURN_SECONDS = 2.2
SUPPLIERS = (("Delta Components", 800, 2, 98, 5), ("Nile Materials", 900, 2, 95, 15),
             ("Atlas Priority", 1200, 1, 99, 8))
BY_STAGE = dict(zip(STAGES, ("inventory","materials","produce","receive","dispatch","deliver","done")))

def virtual_catalog(db):
    # Record ownership explicitly to avoid changing a user's identically named product.
    db.execute("CREATE TABLE IF NOT EXISTS agent_catalog(sku TEXT PRIMARY KEY REFERENCES products)")
    row = db.execute("SELECT sku FROM agent_catalog LIMIT 1").fetchone()
    if row:
        sku=row["sku"]
        # Existing virtual catalogs gain new partners once. Preserve edited terms and depleted stock.
        for name,cents,days,reliability,capacity in SUPPLIERS:
            db.execute("INSERT OR IGNORE INTO offers(supplier,sku,available,cents,days,reliability) VALUES(?,?,?,?,?,?)",
                       (name,sku,capacity,cents,days,reliability))
        return sku
    sku = "AGENT-LAMP"
    while db.execute("SELECT 1 FROM products WHERE sku=?", (sku,)).fetchone():
        sku = "AGENT-" + uuid.uuid4().hex[:8].upper()
    db.execute("INSERT INTO products VALUES(?,?,?)", (sku,"Desk lamp · agent network",4))
    db.execute("INSERT INTO agent_catalog VALUES(?)", (sku,))
    for name, cents, days, reliability, capacity in SUPPLIERS:
        db.execute("INSERT INTO offers(supplier,sku,available,cents,days,reliability) VALUES(?,?,?,?,?,?)",
                   (name,sku,capacity,cents,days,reliability))
    return sku

def start(db, data, replenishment=False):
    action = data["action"]
    origin_role = data.get("origin_role", "Retailer")
    if origin_role not in ("Retailer","Factory","Supplier","Warehouse"):
        raise ValueError("Choose a valid requesting role.")
    supervised = data.get("supervised") is True
    release_at = None
    due = time.time()+TURN_SECONDS
    if data.get("release_on"):
        release_day = date.fromisoformat(string(data,"release_on",10))
        release_stamp = datetime.combine(release_day,midnight.min,timezone.utc).timestamp()
        if release_stamp > due:
            due, release_at = release_stamp, now(release_stamp)
    if action == "delegate":
        order = get_order(db, string(data,"order"))
        if order["stage"] != data.get("expected") or order["stage"] not in BY_STAGE or order["stage"] == "Delivered":
            raise Conflict("Refresh the order and review its stage.")
        oid = order["id"]
        if db.execute("SELECT 1 FROM agent_jobs WHERE order_id=?1 UNION ALL SELECT 1 FROM route_jobs WHERE order_id=?1", (oid,)).fetchone():
            raise Conflict("Agents already manage this order.")
        phase, managed = BY_STAGE[order["stage"]], False
        event(db,oid,"Coordinator","Warehouse","Delegation accepted. Agents will coordinate the remaining fulfillment stages.")
    else:
        managed = action == "agent_run"
        if managed:
            sku = virtual_catalog(db)
            stock = product(db,sku)["stock"]
            # Retailer policy: cover a 12-unit target with at least one production batch.
            quantity = integer(data,"quantity",1) if "quantity" in data else max(12,stock+8)
            customer = string(data,"customer") if "customer" in data else "City Lights"
        else:
            sku = string(data,"sku",40).upper()
            product(db,sku)
            quantity, customer = integer(data,"quantity",1), string(data,"customer")
        if managed and "quantity" in data:
            quantity = integer(data,"quantity",1)
        if managed and "customer" in data:
            customer = string(data,"customer")
        oid = "SC-" + uuid.uuid4().hex[:12].upper()
        db.execute("INSERT INTO orders(id,customer,sku,qty,stage,created) VALUES(?,?,?,?,?,?)",
                   (oid,customer,sku,quantity,STAGES[0],now()))
        order_intake(db,oid,data,replenishment)
        event(db,oid,origin_role,"Coordinator",f"REQUEST: {customer} ordered {quantity} units of {sku}."+
              (f" Scheduled release {release_at}." if release_at else ""))
        phase = "inventory"
    if phase=="inventory":
        customer=get_order(db,oid)["customer"]
        routing.save_preferences(db,oid,customer,data.get("preferences"))
    db.execute("INSERT INTO route_jobs(order_id,phase,due,managed) VALUES(?,?,?,?)",
               (oid,phase,due,int(managed)))
    db.execute("INSERT INTO order_controls(order_id,origin_role,supervised,release_at) VALUES(?,?,?,?)",
               (oid,origin_role,int(supervised),release_at))
    return {"order":oid}

def reserve_stock(db, order, report=True):
    oid, sku = order["id"],order["sku"]
    remaining = order["qty"]-order["reserved"]
    free = product(db,sku)["stock"]
    take = min(remaining,free)
    if take:
        db.execute("UPDATE products SET stock=stock-? WHERE sku=?", (take,sku))
        db.execute("UPDATE orders SET reserved=reserved+? WHERE id=?", (take,oid))
    if take or report:
        event(db,oid,"Warehouse","Factory",f"Reserved {take} finished units. Free stock: {free} → {free-take}. Production shortfall: {remaining-take}.")
    return remaining-take


def inventory(db, order, stamp):
    oid = order["id"]
    need = reserve_stock(db,order)
    if need == 0:
        if db.execute("SELECT 1 FROM route_decisions WHERE order_id=?", (oid,)).fetchone():
            chosen=routing.award(db,order,[],0,stamp)
            if chosen is None:
                event(db,oid,"Coordinator","Warehouse","Finished stock is reserved. No service route can cover this order yet.")
                return "route_wait"
            event(db,oid,"Coordinator","Warehouse",f"Stock-only route selected via {chosen['warehouse']}.")
        db.execute("UPDATE orders SET stage=? WHERE id=?", (STAGES[4],oid))
        event(db,oid,"Warehouse","Coordinator",f"All {order['qty']} units reserved. Requesting dispatch.")
        return "dispatch"
    event(db,oid,"Factory","Coordinator",f"CFP request: source {need} material units for {order['sku']}.")
    return "award"

def sourcing(db, order, job, stamp):
    oid, sku = order["id"],order["sku"]
    need = order["qty"]-order["reserved"]
    rows = db.execute("SELECT * FROM offers WHERE sku=? ORDER BY id", (sku,)).fetchall()
    phase = job["phase"]
    if phase in ("invite", "quote"):
        # Resume the old sourcing phases using current offers.
        return "award"
    if sum(r["available"] for r in rows) >= need:
        if db.execute("SELECT 1 FROM route_decisions WHERE order_id=?", (oid,)).fetchone():
            if routing.award(db,order,rows,need,stamp) is None:
                if phase != "route_wait":
                    event(db,oid,"Coordinator","Retailer","Sourcing pending. No compatible service route can cover the planned quantity.")
                return "route_wait"
        elif need:
            allocate(db,oid,need,[r for r in rows if r["available"]])
        db.execute("UPDATE orders SET stage=? WHERE id=?", (STAGES[1 if need else 4],oid))
        return "materials" if need else "dispatch"
    event(db,oid,"Factory","Coordinator",f"Material shortage for {sku}. Requesting recovery guidance.")
    return "guidance"

def handoff(db,order,phase,confirmation=None):
    oid=order["id"]
    batch=order["build"]
    tracking="VIRTUAL-"+oid[3:]
    plan=routing.selected(db,oid) or {}
    factory,warehouse=(plan.get("factory","Factory"),plan.get("warehouse","Warehouse"))
    if phase=="materials":
        event(db,oid,"Factory","Coordinator",f"{factory} recorded receipt for {batch} material units. Release the production batch.")
        stage=STAGES[2]
    elif phase=="produce":
        event(db,oid,"Factory","Warehouse",f"{factory} production batch complete in the local network. Receive {batch} finished units.")
        stage=STAGES[3]
    elif phase=="receive":
        db.execute("UPDATE orders SET reserved=reserved+build WHERE id=?", (oid,))
        event(db,oid,"Warehouse","Coordinator",f"{warehouse} received {batch} finished units. Order reserve: {order['reserved']} → {order['reserved']+batch}.")
        stage=STAGES[4]
    elif phase=="dispatch":
        if order["reserved"]!=order["qty"]:
            raise Conflict("Dispatch requires a fully reserved order.")
        if confirmation is not None:
            tracking = string(confirmation,"tracking")
        db.execute("UPDATE orders SET reserved=0,tracking=? WHERE id=?", (tracking,oid))
        event(db,oid,"Warehouse","Retailer",f"Dispatched directly to retailer: {order['qty']} units. Order reserve: {order['reserved']} → 0. Shipment reference {tracking}.")
        stage=STAGES[5]
    else:
        prefix = "Delivery confirmed" if confirmation is not None else "Simulated delivery confirmed"
        sender, recipient = ("Retailer","Coordinator") if confirmation is not None else ("Retailer","Coordinator")
        event(db,oid,sender,recipient,f"{prefix} for {order['qty']} units. Order fulfilled.")
        if confirmation is not None:
            record_delivery(db,oid)
        from .market import receive
        receive(db,order)
        stage=STAGES[6]
    db.execute("UPDATE orders SET stage=? WHERE id=?", (stage,oid))
    return BY_STAGE[stage]


def confirm_handoff(db, data):
    oid = string(data,"order")
    order = get_order(db,oid)
    job = db.execute("""SELECT r.phase,c.supervised FROM route_jobs r JOIN order_controls c USING(order_id)
                        WHERE r.order_id=?""",(oid,)).fetchone()
    if (not job or not job["supervised"] or order["hold"] or order["stage"] != data.get("expected")
            or job["phase"] not in ("materials","produce","receive","dispatch","deliver")
            or BY_STAGE.get(order["stage"]) != job["phase"]):
        raise Conflict("That handoff is unavailable. Review the current order stage and any hold.")
    next_phase = handoff(db,order,job["phase"],data)
    db.execute("UPDATE route_jobs SET phase=? WHERE order_id=?", (next_phase,oid))
    return {"order":oid}


def turn(db,order,job,stamp):
    oid,sku=order["id"],order["sku"]
    phase=job["phase"]
    if phase=="inventory":
        return inventory(db,order,stamp)
    if phase in ("invite","quote","award"):
        return sourcing(db,order,job,stamp)
    if phase=="route_wait":
        reserve_stock(db,order,report=False)
        return sourcing(db,get_order(db,oid),job,stamp)
    if phase in ("rebid_open","rebid_collect","recovery_wait"):
        from . import recovery
        return recovery.turn(db,order,phase,stamp)
    if phase=="guidance":
        doc=retrieve("material shortage inventory")[0]
        event(db,oid,"Coordinator","Factory",f"[{doc['id']}] {doc['text']}")
        return "recover"
    if phase=="recover":
        if job["managed"]:
            for name, _, _, _, capacity in SUPPLIERS:
                db.execute("UPDATE offers SET available=available+? WHERE supplier=? AND sku=?", (capacity,name,sku))
            event(db,oid,"Factory","Coordinator","Released the next virtual supply batch. Rechecking supplier availability.")
            return "award"
        event(db,oid,"Coordinator","Warehouse","Waiting for sufficient stock or supplier capacity. Planning will resume automatically.")
        return "waiting"
    if phase=="waiting":
        available=db.execute("SELECT COALESCE(SUM(available),0) FROM offers WHERE sku=?", (sku,)).fetchone()[0]
        if product(db,sku)["stock"]+available+order["reserved"]>=order["qty"]:
            return inventory(db,order,stamp)
        return "waiting"
    return handoff(db,order,phase)

def tick(path, clock=None):
    stamp=time.time() if clock is None else clock
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        from .market import sell_if_due
        sold=sell_if_due(db,stamp)
        job=db.execute("""SELECT jobs.* FROM (
                       SELECT *, 'route_jobs' AS table_name FROM route_jobs
                       UNION ALL SELECT *, 'agent_jobs' AS table_name FROM agent_jobs) jobs
                       JOIN orders o ON o.id=jobs.order_id LEFT JOIN order_controls c ON c.order_id=o.id
                       WHERE jobs.phase NOT IN ('done','unfulfilled') AND o.hold=''
                       AND (COALESCE(c.supervised,0)=0 OR jobs.phase NOT IN ('materials','produce','receive','dispatch','deliver'))
                       AND jobs.due<=? ORDER BY jobs.due,jobs.order_id LIMIT 1""",(stamp,)).fetchone()
        if not job:
            return sold
        order=get_order(db,job["order_id"])
        phase=turn(db,order,job,stamp)
        db.execute(f"UPDATE {job['table_name']} SET phase=?,due=? WHERE order_id=?",
                   (phase,stamp+(5 if phase in ("waiting","route_wait","recovery_wait") else TURN_SECONDS),order["id"]))
        return True

def run(path, stop):
    while not stop.is_set():
        try:
            worked=tick(path)
        except (sqlite3.Error, ValueError):
            logging.exception("Agent turn rolled back")
            worked=False
        stop.wait(.12 if worked else .45)
