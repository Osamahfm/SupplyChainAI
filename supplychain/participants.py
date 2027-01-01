"""Local economic policies. Prices and costs are integer cents; all are simulated."""
from math import ceil


def service_bid(role, bid, qty, max_markup=25):
    if role not in ("Factory", "Warehouse"):
        raise ValueError("Unknown service role")
    name, rate, days, batch, reliability = bid
    if not qty:
        return dict(name=name, role=role, price=0, cost=0, profit=0, days=0, accepted=True)
    # Each provider chooses its own offer, not the retailer's weighted score.
    # A higher price reduces estimated award probability. Warehouse additionally
    # minimizes holding exposure by offering a faster clearance option.
    unit_cost = rate * (65 if role == 'Factory' else 55) // 100
    choices=[]
    for markup, probability in ((0, .95), (10, .80), (25, .45)):
        if markup > max_markup:
            continue
        price=qty*(rate*(100+markup)//100)
        cost=qty*unit_cost
        eta=ceil(qty/batch)*days
        if role=='Warehouse':
            # Premium funds expedited handling; choose lowest holding expense.
            eta=max(1,eta-(1 if markup>=10 else 0))
            cost += qty*eta*2
            objective=-cost
        else:
            objective=(price-cost)*probability
        if price>=cost:
            choices.append((objective, -price, dict(name=name,role=role,price=price,cost=cost,profit=price-cost,days=eta,accepted=True,markup=markup,award_probability=probability,objective_value=objective)))
    return max(choices,key=lambda x:x[:2])[2] if choices else dict(name=name,role=role,accepted=False)


def supplier_bid(offer, need, max_markup=25):
    o=dict(offer)
    qty=min(need,o['available'])
    # Revenue maximization under a modeled price/award probability trade-off.
    price, probability, markup=max(((o['cents']*(100+m)//100, probability, m) for m,probability in ((0,.95),(10,.90),(25,.60)) if m<=max_markup), key=lambda x:x[0]*qty*x[1])
    o.update(cents=price, award_probability=probability, markup=markup, objective_value=price*qty*probability)
    return o
