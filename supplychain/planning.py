"""Observed retailer demand used by the operational replenishment forecast."""
from contextlib import closing
from datetime import date, datetime, timezone

from .operations import Conflict, connect, event, now, product, string

SCHEMA = """
CREATE TABLE IF NOT EXISTS demand_history(
 sku TEXT NOT NULL REFERENCES products, customer TEXT NOT NULL COLLATE NOCASE,
 day TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>=0),
 PRIMARY KEY(sku,customer,day));
"""


def save_history(db, data):
    sku, customer = string(data,"sku",40).upper(), string(data,"customer")
    product(db,sku)
    rows = data.get("rows")
    if not isinstance(rows,list) or not 1 <= len(rows) <= 366:
        raise ValueError("Enter between 1 and 366 daily observations.")
    observations = {}
    today = datetime.now(timezone.utc).date()
    for row in rows:
        if not isinstance(row,dict):
            raise ValueError("Each observation requires a date and units.")
        day = date.fromisoformat(string(row,"day",10))
        units = row.get("quantity")
        if day >= today or type(units) is not int or not 0 <= units <= 1000000:
            raise ValueError("Use completed dates and whole nonnegative daily quantities.")
        if day in observations:
            raise ValueError("Each date can appear once per import.")
        observations[day] = units
    db.executemany("""INSERT INTO demand_history VALUES(?,?,?,?)
                   ON CONFLICT(sku,customer,day) DO UPDATE SET quantity=excluded.quantity""",
                   [(sku,customer,day.isoformat(),units) for day,units in observations.items()])
    event(db,None,"Retailer","Coordinator",f"Recorded {len(observations)} daily demand observations for {customer}, {sku}.")
    return {"saved":len(observations)}


def history(path, sku, customer):
    sku = string({"sku":sku}, "sku", 40).upper()
    customer = string({"customer":customer}, "customer")
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        product(db,sku)
        rows = db.execute("""SELECT day,quantity FROM demand_history
                          WHERE sku=? AND customer=? ORDER BY day DESC LIMIT 84""",(sku,customer)).fetchall()
        return {"rows":[dict(row) for row in reversed(rows)],**replenishment_state(db,sku,customer)}


def replenishment_state(db, sku, customer):
    stamp = now()
    orders = db.execute("""SELECT o.id, o.customer, o.qty, o.hold, c.current_due, c.release_at, c.supervised,
                                  COALESCE(i.replenishment,0) AS replenishment
                           FROM orders o LEFT JOIN order_controls c ON c.order_id=o.id
                           LEFT JOIN order_intake i ON i.order_id=o.id
                           WHERE o.sku=? AND o.stage NOT IN ('Delivered','Unfulfilled')
                           ORDER BY o.created,o.id""",(sku,)).fetchall()
    blocked, receipts = None, []
    for order in orders:
        if order["customer"].casefold() != customer.casefold():
            continue
        expected = not order["hold"] and order["supervised"] and order["current_due"] and order["current_due"] >= stamp
        if expected:
            receipts.append(dict(day=order["current_due"][:10],quantity=order["qty"]))
        if blocked is None:
            if order["replenishment"] or order["release_at"]:
                blocked = dict(order=order["id"],reason="A replenishment or scheduled order is already open")
            elif not expected:
                blocked = dict(order=order["id"],reason="An open order is held, overdue, or has no reliable receipt estimate")
    return dict(blocked_by=blocked,receipts=receipts)


def replenish(db, data):
    from .agents import start
    sku, customer = string(data,"sku",40).upper(), string(data,"customer")
    product(db,sku)
    blocked = replenishment_state(db,sku,customer)["blocked_by"]
    if blocked:
        raise Conflict(f"{blocked['reason']} for this retailer and product ({blocked['order']}).")
    return start(db,{**data,"action":"order","sku":sku,"customer":customer,
                     "origin_role":"Retailer","supervised":True},replenishment=True)
