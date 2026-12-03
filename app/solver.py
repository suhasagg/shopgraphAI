"""Bounded branch-and-bound bundle search. Pair constraints prune early."""
from .models import REQUIRED, Bundle
from .compatibility import validate,status

def solve(products,selected,budget,limit=3,max_nodes=25000):
    selected=list(selected); fixed={p.category:p for p in selected}
    if len(fixed)!=len(selected): return [],False
    groups={c:sorted([p for p in products if p.category==c and p.stock>0],key=lambda p:(p.price,p.sku)) for c in REQUIRED}
    for c,p in fixed.items(): groups[c]=[p] if p.stock else []
    if any(not v for v in groups.values()): return [],False
    order=sorted(REQUIRED,key=lambda c:len(groups[c])); results=[]; visits=0; truncated=False
    def dfs(items,i,total):
        nonlocal visits,truncated
        if visits>=max_nodes: truncated=True; return
        visits+=1
        lower=total+sum(groups[c][0].price for c in order[i:])
        if budget is not None and lower>budget: return
        if len(results)>=limit and lower>results[-1].total: return
        evidence=validate(items)
        if any(e.status in ('fail','unknown') for e in evidence): return
        if i==len(order):
            e=validate(items,complete=True,budget=budget)
            if status(e)=='ok':
                results.append(Bundle(products=sorted(items,key=lambda p:REQUIRED.index(p.category)),total=total,evidence=e)); results.sort(key=lambda b:(b.total,[p.sku for p in b.products])); del results[limit:]
            return
        for p in groups[order[i]]: dfs(items+[p],i+1,total+p.price)
    dfs([],0,0)
    return results,truncated
