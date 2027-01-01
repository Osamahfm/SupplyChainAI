"""Transactional replacement awards for unreceived supplier commitments."""
import json
import time

from . import routing
from .operations import STAGES, Conflict, event, get_order, integer, now, product, string, historical_plan_view

WINDOW_SECONDS = 120


def deadline(stamp, days):
    return now(stamp + days * 86400)


def active(db, oid):
    row = db.execute("SELECT * FROM supplier_withdrawals WHERE order_id=? ORDER BY version DESC LIMIT 1", (oid,)).fetchone()
    if row:
        details = json.loads(row["details"])
        if details["committedAt"] is None and "timedOutAt" not in details:
            return row["version"], details
    return None


def save(db, oid, version, details):
    db.execute("UPDATE supplier_withdrawals SET details=? WHERE order_id=? AND version=?",
               (json.dumps(details), oid, version))


def award_version(db, oid):
    return db.execute("SELECT COALESCE(MAX(version),0) FROM route_awards WHERE order_id=?", (oid,)).fetchone()[0]


def withdraw(db, data):
    oid = string(data, "order")
    order = get_order(db, oid)
    job = db.execute("SELECT phase FROM route_jobs WHERE order_id=?", (oid,)).fetchone()
    version = award_version(db, oid)
    if not job or job["phase"] != "materials" or version != integer(data, "expected_award"):
        raise Conflict("The award has changed or the factory has already confirmed material receipt.")
    if order["hold"]:
        raise Conflict("Resolve the order hold before reopening sourcing.")
    offer_id = integer(data,"offer_id",1,2**63-1)
    commitments = db.execute("""SELECT p.*, o.available FROM purchases p JOIN offers o ON o.id=p.offer_id
                                WHERE p.order_id=? ORDER BY p.rowid""", (oid,)).fetchall()
    chosen = next((row for row in commitments if row["offer_id"] == offer_id), None)
    before = routing.selected(db, oid)
    if chosen is None or before is None:
        raise Conflict("Select a supplier with an active material commitment.")
    stamp = time.time()
    prior = db.execute("SELECT first_due,current_due,dispatch_due FROM order_controls WHERE order_id=?", (oid,)).fetchone()
    details = dict(offerId=offer_id, supplier=chosen["supplier"], before=before,
                   withdrawnAt=round(stamp*1000), requestedAt=None, after=None, committedAt=None,
                   finishedReserved=order["reserved"], freeStock=product(db,order["sku"])["stock"],
                   beforeDue=prior["current_due"] if prior else None, originalDue=prior["first_due"] if prior else None,
                   beforeDispatch=prior["dispatch_due"] if prior else None, released=[])
    event(db,oid,"Supplier","Coordinator",f"WITHDRAWAL: {chosen['supplier']} canceled {chosen['qty']} accepted units before material receipt.")
    for part in commitments:
        free = part["available"] + part["qty"]
        db.execute("UPDATE offers SET available=available+? WHERE id=?", (part["qty"],part["offer_id"]))
        details["released"].append(dict(supplier=part["supplier"],qty=part["qty"],before=part["available"],after=free))
        event(db,oid,"Factory","Supplier",f"Released {part['qty']} obsolete units from {part['supplier']}. Free material: {part['available']} → {free}.")
    db.execute("INSERT INTO supplier_withdrawals VALUES(?,?,?,?)",(oid,version,offer_id,json.dumps(details)))
    db.execute("DELETE FROM purchases WHERE order_id=?", (oid,))
    db.execute("DELETE FROM comparison_reviews WHERE order_id=?", (oid,))
    db.execute("UPDATE route_decisions SET ranking=NULL WHERE order_id=?", (oid,))
    db.execute("UPDATE order_controls SET current_due=NULL, dispatch_due=NULL WHERE order_id=?", (oid,))
    db.execute("UPDATE orders SET build=0,stage=? WHERE id=?", (STAGES[0],oid))
    db.execute("UPDATE route_jobs SET phase='rebid_open',due=? WHERE order_id=?", (stamp,oid))
    event(db,oid,"Warehouse","Coordinator",f"Retained {order['reserved']} finished units for this order. Free stock: {details['freeStock']}.")
    event(db,oid,"Coordinator","Retailer","Suspended the prior shipment promise and reopened sourcing.")
    return {"order":oid}


def record_award(db, oid, plan, stamp=None):
    stamp = time.time() if stamp is None else stamp
    due = deadline(stamp, plan["speed"])
    # The warehouse hands the order directly to the retailer; no separate leg is modeled.
    dispatch = due
    db.execute("""UPDATE order_controls SET first_due=COALESCE(first_due,?),current_due=?,dispatch_due=?
                  WHERE order_id=?""",(due,due,dispatch,oid))
    record = active(db, oid)
    if not record:
        return
    version, details = record
    awarded = []
    for part in plan["parts"]:
        free = db.execute("SELECT available FROM offers WHERE id=?", (part["id"],)).fetchone()[0]
        awarded.append(dict(supplier=part["supplier"],qty=part["qty"],before=free+part["qty"],after=free))
    quotes = db.execute("SELECT quotes FROM route_awards WHERE order_id=? ORDER BY version DESC LIMIT 1", (oid,)).fetchone()
    details.update(after=plan, committedAt=max(details["withdrawnAt"],round(stamp*1000)),
                   afterDue=due, afterDispatch=dispatch, recommitted=awarded,
                   rebidCount=sum(b["accepted"] for b in json.loads(quotes[0])))
    save(db, oid, version, details)
    elapsed = (details["committedAt"]-details["withdrawnAt"])/1000
    event(db,oid,"Coordinator","Retailer",f"Replacement commitment in {elapsed:.2f} s. Planned dispatch {dispatch}; delivery {due}.")


def turn(db, order, phase, stamp):
    from .agents import reserve_stock
    oid = order["id"]
    version, details = active(db, oid)
    if stamp*1000 >= details["withdrawnAt"] + WINDOW_SECONDS*1000:
        available = product(db, order["sku"])["stock"]
        db.execute("UPDATE products SET stock=stock+? WHERE sku=?", (order["reserved"],order["sku"]))
        db.execute("UPDATE orders SET stage='Unfulfilled',reserved=0 WHERE id=?", (oid,))
        details.update(timedOutAt=round(stamp*1000), unmet=order["qty"], releasedFinished=order["reserved"])
        save(db,oid,version,details)
        event(db,oid,"Warehouse","Coordinator",f"Released {order['reserved']} finished units. Free stock: {available} → {available+order['reserved']}.")
        event(db,oid,"Coordinator","Retailer",f"Recovery timed out after {WINDOW_SECONDS} s without a replacement. {order['qty']} units unfulfilled.")
        return "unfulfilled"
    reserve_stock(db,order,report=False)
    order = get_order(db,oid)
    need = order["qty"]-order["reserved"]
    if phase == "rebid_open":
        details["requestedAt"] = round(stamp*1000)
        save(db,oid,version,details)
        event(db,oid,"Factory","Coordinator",f"NEW CFP: {need} replacement material units for {order['sku']}.")
        return "rebid_collect"
    offers = db.execute("""SELECT * FROM offers WHERE sku=? AND available>0 AND id NOT IN
                         (SELECT offer_id FROM supplier_withdrawals WHERE order_id=?) ORDER BY id""",
                        (order["sku"],oid)).fetchall()
    capacity = sum(row["available"] for row in offers)
    if capacity >= need and routing.award(db,order,offers,need,stamp) is not None:
        db.execute("UPDATE orders SET stage=? WHERE id=?", (STAGES[1 if need else 4],oid))
        return "materials" if need else "dispatch"
    pending = dict(need=need,capacity=capacity,shortage=max(0,need-capacity))
    if details.get("pending") != pending:
        details["pending"] = pending
        save(db,oid,version,details)
        reason = f"{pending['shortage']} more eligible material units needed." if pending["shortage"] else "No compatible service route covers the order."
        event(db,oid,"Coordinator","Retailer","Recovery pending: "+reason)
    return "recovery_wait"


def attach_history(db, state):
    state["bid_history"] = {}
    orders = {row["id"]:row for row in state["orders"]}
    for row in db.execute("SELECT * FROM route_awards ORDER BY version"):
        order = orders[row["order_id"]]
        order["awardVersion"] = row["version"]
        state["bid_history"][row["order_id"]] = [quote for quote in json.loads(row["quotes"]) if quote.get("role") != "Carrier"]
    for row in db.execute("SELECT * FROM supplier_withdrawals ORDER BY version"):
        order = orders[row["order_id"]]
        details = json.loads(row["details"])
        details["before"] = historical_plan_view(details["before"])
        details["after"] = historical_plan_view(details.get("after"))
        order.setdefault("promisedDays",details["before"]["speed"])
        order.setdefault("recoveryRounds",[]).append(details)
        if details["committedAt"] is None:
            state["bid_history"].pop(row["order_id"],None)
