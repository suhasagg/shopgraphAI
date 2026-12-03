"""Deterministic, three-valued compatibility. Unknown is never a pass."""
from itertools import combinations
from .models import Product, Evidence, REQUIRED

def tokens(v): return set(v.split('|')) if isinstance(v,str) and v else set()
def eq(a,b): return a==b if a is not None and b is not None else None
def member(a,b): return a in tokens(b) if a is not None and tokens(b) else None
def le(a,b): return a<=b if type(a) is int and type(b) is int else None

def rule(rule_id,detail,products,result):
    return Evidence(id=rule_id+':'+':'.join(p.sku for p in products),rule=rule_id,status='unknown' if result is None else ('pass' if result else 'fail'),detail=detail,skus=[p.sku for p in products],sources=[p.source for p in products])

def pair(a,b):
    d={a.category:a,b.category:b}; out=[]
    def check(x,y,k1,k2,op,label):
        p,q=d[x],d[y]; v,w=p.specs.get(k1),q.specs.get(k2)
        out.append(rule(label,f'{p.name}: {k1}={v}; {q.name}: {k2}={w}',[p,q],op(v,w)))
    cats=set(d)
    if cats=={'cpu','motherboard'}:
        check('cpu','motherboard','socket','socket',eq,'cpu_socket')
        p,q=d['cpu'],d['motherboard']; out.append(rule('cpu_support',f'{p.sku} in supported CPU list {q.specs.get("cpu_support")}',[p,q],member(p.sku,q.specs.get('cpu_support'))))
    if cats=={'ram','motherboard'}:
        check('ram','motherboard','memory','memory',eq,'memory_standard'); check('ram','motherboard','sticks','ram_slots',le,'memory_slots'); check('ram','motherboard','capacity_gb','max_ram_gb',le,'memory_capacity')
    if cats=={'case','motherboard'}: check('motherboard','case','form','forms',member,'board_form_factor')
    if cats=={'gpu','case'}:
        check('gpu','case','length_mm','max_gpu_mm',le,'gpu_clearance'); check('gpu','case','slots','gpu_slots',le,'gpu_slot_clearance')
    if cats=={'gpu','motherboard'}: check('gpu','motherboard','slot','gpu_slot',eq,'gpu_interface')
    if cats=={'gpu','psu'}: check('gpu','psu','connector','connectors',member,'gpu_power_connector')
    if cats=={'cpu','cooler'}:
        check('cpu','cooler','socket','sockets',member,'cooler_socket'); check('cpu','cooler','tdp_w','capacity_w',le,'cooler_capacity')
    if cats=={'case','cooler'}: check('cooler','case','height_mm','max_cooler_mm',le,'cooler_clearance')
    if cats=={'case','psu'}:
        check('psu','case','form','psu_forms',member,'psu_form'); check('psu','case','length_mm','max_psu_mm',le,'psu_clearance')
    if cats=={'storage','motherboard'}: check('storage','motherboard','interface','storage',member,'storage_interface')
    return out

def validate(products, complete=False, budget=None):
    products=list(products); out=[]; d={p.category:p for p in products}
    for p in products:
        out.append(rule('stock',f'{p.name}: {p.stock} units in catalog snapshot',[p],p.stock>0))
    if len(d)!=len(products): out.append(rule('duplicate_category','Only one item per category is supported',products,False))
    for a,b in combinations(products,2): out.extend(pair(a,b))
    if {'cpu','gpu','psu'}<=d.keys():
        p=[d[c] for c in ('cpu','gpu','psu')]; a,b,c=(p[0].specs.get('tdp_w'),p[1].specs.get('tdp_w'),p[2].specs.get('wattage'))
        required=((a+b+75)*125+99)//100 if type(a) is int and type(b) is int else None
        out.append(rule('power_headroom',f'Estimated minimum {required} W (CPU + GPU + 75 W, 25% margin); PSU {c} W',p,le(required,c)))
    if complete:
        missing=set(REQUIRED)-d.keys(); out.append(rule('complete_build','Missing categories: '+', '.join(sorted(missing)) if missing else 'All eight component categories present',products,None if missing else True))
    if budget is not None: out.append(rule('budget',f'Total ₹{sum(p.price for p in products):,}; budget ₹{budget:,}',products,sum(p.price for p in products)<=budget))
    return out

def status(evidence):
    if any(e.status=='fail' for e in evidence): return 'incompatible'
    if not evidence or any(e.status=='unknown' for e in evidence): return 'insufficient_evidence'
    if not any(e.rule not in ('stock','budget','complete_build') for e in evidence): return 'insufficient_evidence'
    return 'ok'
