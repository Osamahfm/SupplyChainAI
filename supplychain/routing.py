"""Compare feasible routes using balanced stakeholder utility."""
import json
from itertools import product

from .operations import event
from .participants import service_bid, supplier_bid

DEFAULT = {"cost": 40, "speed": 35, "reliability": 25}
# Modeled bids: cents per unit, days per batch, batch size, service reliability.
FACTORIES = (("Factory A", 160, 3, 80, .95), ("Factory B", 315, 1, 120, .99))
WAREHOUSES = (("Warehouse A", 35, 2, 150, .965), ("Warehouse B", 85, 1, 250, .995))
STOCK = ("From stock", 0, 0, 1, 1.0)

DEFAULT_POLICY = {"Coordinator":30,"Supplier":25,"Factory":25,"Warehouse":1}


def agent_policy(db):
    return {**DEFAULT_POLICY, **{r["role"]:r["value"] for r in db.execute("SELECT role,value FROM agent_policy")}}


def validate_weights(weights):
    if (not isinstance(weights, dict) or set(weights) != set(DEFAULT)
            or any(type(n) is not int or not 0 <= n <= 100 for n in weights.values())
            or sum(weights.values()) != 100):
        raise ValueError("Use whole-number weights for cost, speed and reliability that total 100%.")
    return weights


def store_retailer_weights(db,customer,weights):
    encoded=json.dumps(validate_weights(weights))
    db.execute("INSERT INTO retailer_profiles VALUES(?,?) ON CONFLICT(customer) DO UPDATE SET weights=excluded.weights",(customer,encoded))
    return encoded


def update_agent_preferences(db,data):
    from .operations import string
    role=string(data,"role")
    if role=="Retailer":
        store_retailer_weights(db,string(data,"customer"),data.get("preferences"))
    else:
        value=data.get("value")
        valid=type(value) is int and (0 <= value <= 100 if role=="Coordinator" else value in (0,10,25) if role in ("Supplier","Factory") else value in (0,1) if role=="Warehouse" else False)
        if not valid:
            raise ValueError("Invalid preference for this agent role.")
        db.execute("INSERT INTO agent_policy VALUES(?,?) ON CONFLICT(role) DO UPDATE SET value=excluded.value",(role,value))
    return {"saved":True}


def save_preferences(db, oid, customer, weights):
    row = db.execute("SELECT weights FROM retailer_profiles WHERE customer=? COLLATE NOCASE", (customer,)).fetchone()
    if weights is None:
        weights = json.loads(row[0]) if row else DEFAULT
    encoded=store_retailer_weights(db,customer,weights)
    db.execute("INSERT INTO route_decisions(order_id,weights) VALUES(?,?)", (oid, encoded))

def supply_options(offers, need):
    if not need:
        return [([], 0, 0, 1.0)]
    priced = sorted((o for o in offers if o["available"]>0),key=lambda o:(o["cents"],o["days"],-o["reliability"],o["id"]))
    mixes = {}
    # Include both cost and revenue extremes plus each supplier-first allocation
    # under each service limit; this is a bounded candidate set, not exhaustive.
    for lead in sorted({o["days"] for o in priced}):
        for reliability in sorted({o["reliability"] for o in priced}):
            eligible = [o for o in priced if o["days"] <= lead and o["reliability"] >= reliability]
            for sequence in [eligible, list(reversed(eligible))] + [[o]+[x for x in eligible if x is not o] for o in eligible]:
                parts, left = [], need
                for offer in sequence:
                    units = min(left, offer["available"])
                    parts.append((offer, units))
                    left -= units
                    if not left:
                        break
                if not left:
                    parts.sort(key=lambda pair: pair[0]["id"])
                    mixes[tuple((o["id"],q) for o,q in parts)] = parts
    # Include feasible single-source bids even when another offer dominates them.
    for o in priced:
        if o["available"]>=need:
            mixes[((o["id"],need),)] = [(o,need)]
    return [([{"id":o["id"],"supplier":o["supplier"],"qty":q,"cents":o["cents"],"days":o["days"]} for o,q in parts],
             sum(o["cents"]*q for o,q in parts),max(o["days"] for o,q in parts),
             min(o["reliability"] for o,q in parts)/100) for parts in mixes.values()]

def rank_routes(offers, quantity, need, weights, policy=None):
    policy={**DEFAULT_POLICY,**(policy or {})}
    plans=[]
    offers=[supplier_bid(o,need,policy["Supplier"]) for o in offers]
    for (parts,material,lead,rel),factory,warehouse in product(
            supply_options(offers,need), FACTORIES if need else (STOCK,), WAREHOUSES):
        bids = [service_bid(role,bid,q,policy["Factory"] if role=="Factory" else 25 if policy["Warehouse"] else 0) for role,bid,q in (("Factory",factory,need),("Warehouse",warehouse,quantity))]
        if not all(b["accepted"] for b in bids):
            continue
        fees = [material]+[b["price"] for b in bids]
        days = lead + sum(b["days"] for b in bids)
        plans.append(dict(plan_number=len(plans)+1,factory=factory[0],warehouse=warehouse[0],parts=parts,
                          bids=bids,fees=fees,cost=sum(fees),speed=days,reliability=round(100*rel*factory[4]*warehouse[4],5)))
    if not plans:
        return []
    # Conditional contract economics: once a route is awarded, use actual
    # quoted revenue/margin rather than multiplying by an assumed award chance.
    for p in plans:
        p["stakeholder_values"] = {"warehouse": p["bids"][1]["cost"]}
        if need:
            p["stakeholder_values"].update(supplier=p["fees"][0], factory=p["bids"][0]["profit"])
    roles = list(plans[0]["stakeholder_values"])
    ranges = {k:(min(p["stakeholder_values"][k] for p in plans),max(p["stakeholder_values"][k] for p in plans)) for k in roles}
    for p,factors in zip(plans,score_factors(plans,weights)):
        u = {"retailer":sum(weights[k]*factors[k] for k in weights)/100}
        for k,(lo,hi) in ranges.items():
            v = p["stakeholder_values"][k]
            u[k] = (hi-v if k=="warehouse" else v-lo)/(hi-lo) if hi>lo else 1.0
        p["agent_utilities"] = u
        p["score_policy"] = "balanced-v1"
        p["agent_policy"] = dict(policy)
        p["fairness_weight"] = policy["Coordinator"]
        p["score"] = balanced_score(u,policy["Coordinator"])
    return sorted(plans,key=lambda p:sort_key(p,p["score"]))

def balanced_score(utilities,fairness_weight=30):
    values = list(utilities.values())
    return round((100-fairness_weight)*sum(values)/len(values)+fairness_weight*min(values),8)


def score_with_preferences(plan, factors, weights):
    retailer = sum(weights[k]*factors[k] for k in weights)/100
    if plan.get("score_policy") == "balanced-v1":
        return balanced_score({**plan["agent_utilities"], "retailer": retailer},plan.get("fairness_weight",30))
    return round(100*retailer,8)


def score_factors(plans,weights):
    ranges={k:(min(p[k] for p in plans),max(p[k] for p in plans)) for k in weights}
    result=[]
    for p in plans:
        factors={}
        for k,(low,high) in ranges.items():
            benefit=p[k]-low if k=="reliability" else high-p[k]
            factors[k]=benefit/(high-low) if high>low else 1
        result.append(factors)
    return result

def sort_key(plan,score):
    return (-score,plan["cost"],plan["speed"],-plan["reliability"],plan["factory"],plan["warehouse"])

def award(db,order,offers,need,stamp=None):
    oid=order["id"]
    row=db.execute("SELECT weights FROM route_decisions WHERE order_id=?",(oid,)).fetchone()
    weights=json.loads(row[0])
    policy=agent_policy(db)
    ranked=rank_routes(offers,order["qty"],need,weights,policy)
    if not ranked:
        return None
    event(db,oid,"Retailer","Coordinator", "REQUEST: replenish stock while minimizing purchasing cost and stockout risk.")
    for role in ("Supplier","Factory","Warehouse"):
        if need or role not in ("Supplier","Factory"):
            event(db,oid,"Coordinator",role,"CFP: submit independently priced offers for this order.")
    quotes=[]
    for o in offers:
        if o["available"] and need:
            b=supplier_bid(o,need,policy["Supplier"])
            quotes.append(dict(role="Supplier",name=b["supplier"],offer_id=b["id"],qty=min(need,b["available"]),
                               unit=b["cents"],days=b["days"],reliability=b["reliability"],accepted=True,
                               markup=b["markup"],award_probability=b["award_probability"],objective_value=b["objective_value"]))
            event(db,oid,"Supplier","Coordinator",f"PROPOSE: {b['supplier']} offers {min(need,b['available'])} units at ${b['cents']/100:.2f}; maximize expected sales revenue.")
    for role,options,q in (("Factory",FACTORIES,need),("Warehouse",WAREHOUSES,order["qty"])):
        if q:
            for option in options:
                b=service_bid(role,option,q,policy["Factory"] if role=="Factory" else 25 if policy["Warehouse"] else 0)
                quotes.append({**b,"qty":q})
                event(db,oid,role,"Coordinator",f"PROPOSE: {b['name']} {b.get('price',0)/100:.2f} USD; local cost {b.get('cost',0)/100:.2f} USD." if b["accepted"] else f"REFUSE: {option[0]} cannot cover local costs.")
    from .comparison import review
    assessment=review(weights,ranked)
    db.execute("INSERT INTO comparison_reviews VALUES(?,?) ON CONFLICT(order_id) DO UPDATE SET review=excluded.review",
               (oid,json.dumps(assessment)))
    event(db,oid,"Coordinator","Warehouse",assessment["answer"])
    best=ranked[0]
    for quote in quotes:
        if quote["role"] == "Supplier":
            quote["won"] = sum(part["qty"] for part in best["parts"] if part["id"] == quote["offer_id"])
        else:
            quote["won"] = quote["qty"] if quote["name"] == best[quote["role"].lower()] else 0
    db.execute("""INSERT INTO route_awards
                  SELECT ?, COALESCE(MAX(version),0)+1, ? FROM route_awards WHERE order_id=?""",
               (oid,json.dumps(quotes),oid))
    for b in best["bids"]:
        if b["name"]!="From stock":
            event(db,oid,"Coordinator",b["role"],f"ACCEPT_PROPOSAL: {b['name']} at ${b['price']/100:.2f}.")
    for part in best["parts"]:
        available = db.execute("SELECT available FROM offers WHERE id=?", (part["id"],)).fetchone()[0]
        event(db,oid,"Coordinator","Supplier",f"ACCEPT_PROPOSAL: {part['supplier']} for {part['qty']} units.")
    db.execute("UPDATE route_decisions SET ranking=? WHERE order_id=?", (json.dumps(ranked),oid))
    event(db,oid,"Coordinator","Factory" if need else "Warehouse",
          f"Compared {len(ranked)} routes. Selected {best['factory']} / {best['warehouse']}: "
          f"${best['cost']/100:.2f}, {best['speed']} days, modeled reliability {best['reliability']:.1f}%, balanced score {best['score']:.1f}/100. Stakeholder utilities: "
          f"{', '.join(f'{k} {100*v:.0f}%' for k,v in best['agent_utilities'].items())}.")
    for role,options in (("Factory",FACTORIES),("Warehouse",WAREHOUSES)):
        if role=="Factory" and not need:
            continue
        for option in options:
            if option[0]!=best[role.lower()]:
                event(db,oid,"Coordinator",role,f"REJECT_PROPOSAL: {option[0]} not selected.")
    for o in offers:
        if need and o["available"] and not any(p["id"]==o["id"] for p in best["parts"]):
            event(db,oid,"Coordinator","Supplier",f"REJECT_PROPOSAL: {o['supplier']} not selected.")
    for part in best["parts"]:
        db.execute("UPDATE offers SET available=available-? WHERE id=?", (part["qty"],part["id"]))
        db.execute("INSERT INTO purchases VALUES(?,?,?,?,?,?)",(oid,part["id"],part["supplier"],part["qty"],part["cents"],part["days"]))
        event(db,oid,"Supplier","Factory",f"{part['supplier']} committed {part['qty']} units. Free material: {available} → {available-part['qty']}.")
    db.execute("UPDATE orders SET build=? WHERE id=?", (need,oid))
    from .recovery import record_award
    record_award(db,oid,best,stamp)
    return best

def selected(db, oid):
    row=db.execute("SELECT ranking FROM route_decisions WHERE order_id=?", (oid,)).fetchone()
    ranked = json.loads(row[0] or "[]") if row else []
    return ranked[0] if ranked else None
