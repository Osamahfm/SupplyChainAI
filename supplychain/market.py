"""Virtual supermarket shelves, simulated demand and retailer replenishment."""
import random
import time
from .operations import event, integer, string

STORE = "Freshway Market"
# Product, aisle, initial shelf count, reorder point, target, supplier unit cost.
CATALOG = [
    ("Milk 1 L", "Dairy", 5, 4, 16, 90),
    ("Rice 1 kg", "Pantry", 7, 6, 22, 120),
    ("Pasta 500 g", "Pantry", 6, 5, 18, 70),
    ("Orange juice 1 L", "Beverages", 5, 4, 14, 110),
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS market_sim(id INTEGER PRIMARY KEY, running INTEGER DEFAULT 0, due REAL DEFAULT 0);
INSERT OR IGNORE INTO market_sim(id) VALUES(1);
CREATE TABLE IF NOT EXISTS market_shelves(sku TEXT PRIMARY KEY REFERENCES products, aisle TEXT, shelf INTEGER CHECK(shelf>=0), reorder_at INTEGER, target INTEGER, sold INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS market_orders(order_id TEXT PRIMARY KEY REFERENCES orders, received INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS market_activity(seq INTEGER PRIMARY KEY REFERENCES events);
"""
OUTSTANDING = """SELECT COALESCE(SUM(o.qty),0) FROM orders o JOIN market_orders m ON m.order_id=o.id
                 WHERE o.sku=? AND m.received=0"""

def log(db, oid, sender, recipient, message):
    event(db, oid, sender, recipient, message)
    db.execute("INSERT INTO market_activity VALUES(last_insert_rowid())")

def configure(db, running):
    from .agents import SUPPLIERS
    if not db.execute("SELECT 1 FROM market_shelves LIMIT 1").fetchone():
        for index,(name,aisle,shelf,point,target,cost) in enumerate(CATALOG,1):
            sku = f"MARKET-{index}"
            while db.execute("SELECT 1 FROM products WHERE sku=?", (sku,)).fetchone():
                sku += "X"
            db.execute("INSERT INTO products VALUES(?,?,?)",(sku,name,4))
            db.execute("INSERT INTO market_shelves VALUES(?,?,?,?,?,0)",(sku,aisle,shelf,point,target))
            for supplier,price,days,reliability,capacity in SUPPLIERS:
                db.execute("INSERT INTO offers(supplier,sku,available,cents,days,reliability) VALUES(?,?,?,?,?,?)",
                           (supplier,sku,capacity,cost*price//800,days,reliability))
    db.execute("UPDATE market_sim SET running=?,due=? WHERE running<>?",(running,time.time(),running))
    return {}

def sell_if_due(db, stamp):
    if not db.execute("SELECT 1 FROM market_sim WHERE running=1 AND due<=?",(stamp,)).fetchone():
        return False
    db.execute("UPDATE market_sim SET due=?",(stamp+10,))
    item=db.execute("""SELECT s.*,p.name FROM market_shelves s JOIN products p USING(sku)
                       WHERE shelf>0 ORDER BY random() LIMIT 1""").fetchone()
    if not item:
        return False
    purchase(db,item,random.randint(1,3))
    return True


def record_demand(db, data):
    sku = string(data, "sku", 40).upper()
    quantity = integer(data, "quantity", 1, 10000)
    item = db.execute("""SELECT s.*, p.name FROM market_shelves s JOIN products p USING(sku)
                        WHERE sku=?""",(sku,)).fetchone()
    if item is None:
        raise ValueError("Start the virtual market to initialize its shelves.")
    return purchase(db,item,quantity)


def purchase(db, item, requested):
    from .agents import start
    sku=item["sku"]
    qty=min(requested,item["shelf"])
    left=item["shelf"]-qty
    db.execute("UPDATE market_shelves SET shelf=?,sold=sold+? WHERE sku=?",(left,qty,sku))
    log(db,None,"Customer","Retailer",f"Demand: {requested} × {item['name']}. Sold {qty}; unmet {requested-qty}. Shelf stock: {item['shelf']} → {left}.")
    pending=db.execute(OUTSTANDING,(sku,)).fetchone()[0]
    if left+pending<=item["reorder_at"] and left+pending<item["target"]:
        needed=item["target"]-left-pending
        result=start(db,dict(action="order",sku=sku,quantity=needed,customer=STORE))
        oid=result["order"]
        db.execute("INSERT INTO market_orders(order_id) VALUES(?)",(oid,))
        db.execute("UPDATE route_jobs SET managed=1 WHERE order_id=?",(oid,))
        log(db,oid,"Retailer","Coordinator",f"{item['name']}: {left} on shelf + {pending} incoming ≤ reorder point {item['reorder_at']}. Ordered {needed} to reach {item['target']}.")
        return {"order":oid,"sold":qty,"unmet":requested-qty}
    log(db,None,"Retailer","Coordinator",f"{item['name']}: inventory position {left+pending}; reorder point {item['reorder_at']}. No additional order.")
    return {"sold":qty,"unmet":requested-qty}

def receive(db, order):
    if db.execute("UPDATE market_orders SET received=1 WHERE order_id=? AND received=0",(order["id"],)).rowcount:
        db.execute("UPDATE market_shelves SET shelf=shelf+? WHERE sku=?",(order["qty"],order["sku"]))
        log(db,order["id"],"Warehouse","Retailer",f"Restocked {order['qty']} units of {order['sku']} on supermarket shelves.")

def state(db):
    shelves=[dict(r) for r in db.execute("SELECT s.*,p.name FROM market_shelves s JOIN products p USING(sku) ORDER BY s.rowid")]
    for row in shelves:
        row["pending"]=db.execute(OUTSTANDING,(row["sku"],)).fetchone()[0]
    activity=[dict(r) for r in db.execute("SELECT e.* FROM events e JOIN market_activity m USING(seq) ORDER BY seq DESC LIMIT 12")]
    return dict(store=STORE,running=bool(db.execute("SELECT running FROM market_sim").fetchone()[0]),
                shelves=shelves,activity=activity,orders=[r[0] for r in db.execute("SELECT order_id FROM market_orders")])
