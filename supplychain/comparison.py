"""Retrieve order-scoped evidence and generate cited route explanations."""
import json
import math
import re
from collections import Counter
from contextlib import closing

from .knowledge import DOCUMENTS, generate
from .operations import connect, retired_plan

# These passages document the actual virtual routing rules.
POLICIES = [
    ("RANK-01","Weighted route score","cost speed reliability score priority weights chosen better why",
     "For balanced-v1 decisions, the coordinator normalizes retailer cost, speed and reliability using retailer weights, plus supplier contract revenue, factory contract margin and warehouse cost efficiency. The score combines mean utility and minimum active-role utility using the recorded fairness weight (default 30% minimum). Earlier decisions used only retailer weights. A criterion shared by all candidates receives equal utility."),
    ("TIE-01","Score ties","equal tied tie same margin uncertainty",
     "Equal scores are settled by lower cost, then shorter lead time, then higher reliability. Remaining ties use stable facility ordering."),
    ("ETA-01","Lead-time assumptions","eta time lead delivery fast speed delay parallel",
     "Material lots arrive in parallel. The slowest lot sets material lead time. Production and warehouse handling then run in sequence, followed by direct retailer handoff, including additional batches when needed."),
    ("REL-01","Reliability assumptions","reliable reliability probability risk confidence guarantee",
     "Route reliability multiplies the lowest active supplier reliability by the modeled factory and warehouse reliability. It is a model estimate rather than an observed delivery probability."),
    ("COST-01","Estimated cost components","cost price cheaper expensive budget fees money",
     "Total estimated cost sums material purchases, factory production, warehouse handling. Finished stock skips new procurement and production fees."),
    ("SENS-01","Preference sensitivity","close uncertain sensitivity robust weights changing priorities",
     "The sensitivity check transfers five percentage points between each eligible pair of priorities, holds bids fixed and reranks every feasible plan. It tests preference changes only.")
]

def passage(ref,title,tags,text):
    return {"id":ref,"title":title,"tags":tags,"text":text}

def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {
        "the","can","how","you","a","an","is","it","and","or","to","of","in","by","for","does","what","this","my","are","i","me","do","which","than","with","on","we","be","was","did","will","please","would","as","from","that","at","us"}

def retrieve_evidence(question, corpus, limit=5):
    query=tokens(question)
    index=[tokens(p["title"]+" "+p["tags"]+" "+p["text"]) for p in corpus]
    counts=Counter(t for terms in index for t in terms)
    ranked=[]
    for i,(p,terms) in enumerate(zip(corpus,index)):
        match=query & terms
        if match:
            tags=tokens(p["tags"])
            score=sum((1+math.log((1+len(index))/(1+counts[t])))*(2 if t in tags else 1) for t in match)
            ranked.append((-score,i,p))
    return [p for _,_,p in sorted(ranked)[:limit]]

def plan_passage(number,plan):
    number=plan.get("plan_number",number)
    lots=", ".join(f"{p['qty']} from {p['supplier']} at ${p['cents']/100:.2f}/unit" for p in plan["parts"]) or "reserved finished stock"
    title=f"Plan {number} · {plan['factory']} / {plan['warehouse']}"
    text=(f"{lots}. Estimated total ${plan['cost']/100:.2f}, ETA {plan['speed']} days, "
          f"modeled reliability {plan['reliability']:.2f}%, score {plan['score']:.2f}/100. "
          "Cost breakdown (materials, production, handling): "
          +", ".join(f"${c/100:.2f}" for c in plan["fees"])+".")
    if plan.get("score_policy")=="balanced-v1":
        text += " Active role utilities: "+", ".join(f"{k} {100*v:.1f}%" for k,v in plan["agent_utilities"].items())+"."
    return passage(f"PLAN-{number}",title,"bid supplier factory warehouse cost eta reliability score",text)

def review(weights, ranked):
    from .routing import score_factors, sort_key, score_with_preferences
    numbers=[p.get("plan_number",i) for i,p in enumerate(ranked,1)]
    winner=ranked[0]
    gap=winner["score"]-ranked[1]["score"] if len(ranked)>1 else None
    reasons=["weighted score priority"]
    if gap is None:
        label="Single feasible route"
    elif gap==0:
        label="Equal scores"
        reasons.append("tie")
    elif gap is not None and gap<=2:
        label="Close scores"
    else:
        label="Winning margin"
    rules=retrieve_evidence(" ".join(reasons)+" sensitivity",[passage(*p) for p in POLICIES])
    rules_by_id={p["id"]:p for p in rules}
    factors=score_factors(ranked,weights)
    base={k:weights[k] for k in weights}
    scenarios=[]
    changes=[]
    for source in base:
        for target in base:
            if source==target or base[source]<5:
                continue
            changed=base.copy()
            changed[source]-=5
            changed[target]+=5
            def alternate_key(i):
                score=score_with_preferences(ranked[i],factors[i],changed)
                return sort_key(ranked[i],score)
            best=min(range(len(ranked)),key=alternate_key)
            scenarios.append({"from":source,"to":target,"plan":numbers[best]})
            if best:
                changes.append((source,target,best+1))
    evidence=[passage("PREF","Retailer priorities","preferences weights priorities",
                      ", ".join(f"{k} {v}%" for k,v in weights.items())+"."),plan_passage(1,winner)]
    if gap is None:
        summary=f"Only one feasible route was recorded. [PLAN-{numbers[0]}]"
    else:
        evidence.append(plan_passage(2,ranked[1]))
        summary=f"The leading route scores {winner['score']:.2f}/100; the runner-up scores {ranked[1]['score']:.2f}/100 (gap {gap:.2f}). [PLAN-{numbers[0]}] [PLAN-{numbers[1]}] [PREF]"
        if gap==0:
            summary+=" "+rules_by_id["TIE-01"]["text"]+" [TIE-01]"
        elif winner.get("score_policy")=="balanced-v1":
            utilities=winner["agent_utilities"]
            summary+=" Active role utilities: "+", ".join(f"{k} {100*v:.1f}%" for k,v in utilities.items())+". The recorded fairness weight is "+str(winner.get("fairness_weight",30))+"%. The score balances mean and minimum utility; it is not a promise that every participant wins. [RANK-01]"
        else:
            advantages={k:weights[k]*(factors[0][k]-factors[1][k]) for k in weights}
            driver=max(advantages,key=advantages.get)
            summary+=(f" {driver.capitalize()} contributes {advantages[driver]:.2f} more weighted points "
                      f"to the winner than to the runner-up. [PREF] [PLAN-{numbers[0]}] [PLAN-{numbers[1]}] [RANK-01]")
    if changes:
        a,b,n=changes[0]
        stress=f"Moving 5 points from {a} to {b} selects plan {numbers[n-1]} with the same bids."
        if n>2:
            evidence.append(plan_passage(n,ranked[n-1]))
        if gap is not None and gap>0:
            label="Close and preference-sensitive" if gap<=2 else "Preference-sensitive"
    else:
        stress="The winner stays first for every eligible five-point transfer between priorities."
    evidence.append(passage("SENS","Order sensitivity result","sensitivity uncertain assumptions preferences",stress))
    summary+=" "+stress+" [SENS] [SENS-01]"
    mandatory={"SENS-01","RANK-01"} | ({"TIE-01"} if gap==0 else set())
    rules=[p for p in rules if p["id"] in mandatory]
    evidence+=rules
    return {"label":label,"answer":summary,"citations":evidence,"mode":"local-evidence","scenarios":scenarios}

def answer_order(path,oid,question):
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        row=db.execute("SELECT weights,ranking FROM route_decisions WHERE order_id=?",(oid,)).fetchone()
        if not row:
            raise ValueError("This order has no recorded route comparison.")
        latest=db.execute("SELECT seq,sender,recipient,message FROM events WHERE order_id=? ORDER BY seq DESC LIMIT 1",(oid,)).fetchone()
        stored=db.execute("SELECT review FROM comparison_reviews WHERE order_id=?",(oid,)).fetchone()
    ranked=json.loads(row["ranking"] or "[]")
    if any(retired_plan(plan) for plan in ranked):
        return {"answer":"This historical order used a previous configuration. Create a new order for a current five-agent comparison.","citations":[],"mode":"local-evidence"}
    if not ranked:
        source=passage("STATUS","Latest order event","status",latest["message"] if latest else "Waiting for initial bids.")
        return {"answer":"The coordinator has not recorded a feasible ranking yet. "+source["text"]+" [STATUS]","citations":[source],"mode":"local-evidence"}
    numbers=[p.get("plan_number",i) for i,p in enumerate(ranked,1)]
    weights=json.loads(row["weights"])
    assessment=json.loads(stored[0]) if stored else review(weights,ranked)
    refs=list(dict.fromkeys(int(n) for n in re.findall(r"\b(?:plan|route)[\s#-]*(\d+)\b",question,re.I)))
    if any(n<1 or n>len(ranked) for n in refs):
        return {"answer":f"This comparison contains plans 1 through {len(ranked)}. Select a plan in that range.","citations":[],"mode":"local-evidence"}
    base=[passage(*p) for p in POLICIES]
    base += [passage(d["id"],d["title"]," ".join(d["tags"]),d["text"]) for d in DOCUMENTS]
    terms=tokens(question)
    if terms & {"weather","strike","strikes","flood","flooding","traffic","outage","gps","telemetry"}:
        return {"answer":f"This comparison has virtual bids and modeled lead times. It has no live observation for that condition. The recorded estimate for the selected route is available below. [PLAN-{numbers[0]}]",
                "citations":[plan_passage(1,ranked[0])],"mode":"local-evidence"}
    metrics=(("cost",{"cheapest","lowest-cost","inexpensive","cheaper"},min),
             ("speed",{"fastest","quickest","earliest"},min),
             ("reliability",{"safest","most reliable","highest reliability"},max))
    extremes=[]
    metric_names={"cost":"lowest estimated cost","speed":"shortest estimated lead time","reliability":"highest modeled reliability"}
    findings=[]
    for criterion,phrases,choose in metrics:
        if any(phrase in question.lower() for phrase in phrases) or "lowest "+criterion in question.lower():
            best=choose(range(len(ranked)),key=lambda i:ranked[i][criterion])
            extremes.append(best)
            findings.append(f"Plan {numbers[best]} has the {metric_names[criterion]} among the recorded routes. [PLAN-{numbers[best]}]")
    if terms & {"sensitivity","changing","higher","shift","shifting","increase","priority","uncertainty","priorities","winner"}:
        lookup=question+" sensitivity weights"
    else:
        lookup=question
    matches=retrieve_evidence(lookup,base,2)
    plans=[plan_passage(i,p) for i,p in enumerate(ranked,1)]
    entities=[]
    for plan,document in zip(ranked,plans):
        names=[plan[k] for k in ("factory","warehouse")]
        names.extend(part["supplier"] for part in plan["parts"])
        if any(name.lower() in question.lower() for name in names):
            entities.append(document)
    if not matches and not refs and not entities and not extremes:
        return {"answer":"The order record and procedure index contain no matching evidence for that question.","citations":[],"mode":"local-evidence"}
    comparison=passage("REVIEW","Recorded decision review","score margin sensitivity",assessment["answer"])
    facts=[plans[0]]
    targets=[k for k in weights if k in terms]
    target=targets[0] if len(targets)==1 else None
    change_requested=terms & {"higher","increase","more","shift","shifting","transfer","raise"}
    scenario=None
    if target and change_requested:
        if "scenarios" not in assessment:
            assessment=review(weights,ranked)
        rows=[r for r in assessment["scenarios"] if r["to"]==target]
        explanation=" ".join(f"Moving 5 points from {r['from']} to {target} selects plan {r['plan']}." for r in rows)
        scenario=passage("WHATIF","Five-point priority changes","sensitivity",
                         explanation or f"No other priority has five points available to move to {target}.")
        facts.extend(plans[numbers.index(r["plan"])] for r in rows)
    if scenario:
        facts.insert(0,scenario)
    for n in refs:
        if n!=numbers[0]:
            facts.append(plans[numbers.index(n)])
    if not refs:
        facts += [plans[i] for i in extremes] or entities[:2] or plans[1:2]
    docs=list({p["id"]:p for p in [*facts,*matches,*assessment["citations"],comparison]}.values())
    local="\n".join([f"{p['title']}: {p['text']} [{p['id']}]" for p in {p["id"]:p for p in facts+matches}.values()])
    if findings:
        local=" ".join(findings)+"\n"+local
    if terms & {"why","score","sensitivity","tie","close","uncertain","uncertainty","weights","priorities","priority","winner","chosen","selected"}:
        local+="\n"+assessment["answer"]
    return generate(question,docs,local)
