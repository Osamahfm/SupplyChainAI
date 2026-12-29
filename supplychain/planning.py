"""Observed retailer demand used by the operational replenishment forecast."""
from contextlib import closing
from datetime import date, datetime, timezone

from .operations import connect, event, product, string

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
        product(db,sku)
        rows = db.execute("""SELECT day,quantity FROM demand_history
                          WHERE sku=? AND customer=? ORDER BY day DESC LIMIT 84""",(sku,customer)).fetchall()
        return {"rows":[dict(row) for row in reversed(rows)]}
