"""Native LangGraph with isolated specialist subgraphs, barrier join, bounded retry."""
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from .models import ShoppingRequest, Plan, Hit, Product, Evidence, Bundle, ShoppingResponse
from .compatibility import validate, status
from .solver import solve

class State(TypedDict,total=False):
    request: ShoppingRequest
    trace_id: str
    plan: Plan
    attempts: int
    hits: list[Hit]
    selected: list[Product]
    missing: list[str]
    evidence: list[Evidence]
    bundles: list[Bundle]
    truncated: bool
    result: ShoppingResponse
    retry: bool
class Retrieval(TypedDict,total=False):
    request: ShoppingRequest
    plan: Plan
    attempts: int
    hits: list[Hit]
class Selection(TypedDict,total=False):
    request: ShoppingRequest
    selected: list[Product]
    missing: list[str]
    evidence: list[Evidence]

def build_graph(catalog,ai):
    def supervisor(s): return {'plan':ai.plan(s['request']),'attempts':1}
    def retrieve(s):
        r,p=s['request'],s['plan']
        return {'hits':catalog.search(p.keywords,p.category,r.selected_skus,limit=18,wide=s['attempts']>1)}
    def filter_hits(s):
        r=s['request']; return {'hits':[h for h in s['hits'] if h.product.stock and (r.budget is None or h.product.price<=r.budget)]}
    rb=StateGraph(Retrieval); rb.add_node('graph_retrieval',retrieve); rb.add_node('availability_filter',filter_hits); rb.add_edge(START,'graph_retrieval'); rb.add_edge('graph_retrieval','availability_filter'); rb.add_edge('availability_filter',END); rg=rb.compile()
    def resolve(s):
        r=s['request']; products=catalog.get(r.selected_skus); found={p.sku for p in products}; return {'selected':products,'missing':[sku for sku in r.selected_skus if sku not in found]}
    def rules(s): return {'evidence':validate(s['selected'],budget=s['request'].budget)}
    cb=StateGraph(Selection); cb.add_node('resolve_skus',resolve); cb.add_node('compatibility_rules',rules); cb.add_edge(START,'resolve_skus'); cb.add_edge('resolve_skus','compatibility_rules'); cb.add_edge('compatibility_rules',END); cg=cb.compile()
    # Explicit output mapping prevents parallel branches from rewriting shared inputs.
    def search_worker(s):
        out=rg.invoke({k:s[k] for k in ('request','plan','attempts')}); return {'hits':out['hits']}
    def compatibility_worker(s):
        out=cg.invoke({'request':s['request']}); return {k:out[k] for k in ('selected','missing','evidence')}
    def synthesize(s):
        r,p=s['request'],s['plan']; warnings=['Synthetic catalog; prices, stock and specs are illustrative, not live merchant data.']; hits=s['hits']; ev=s['evidence']; bundles=[]; truncated=False
        if s['missing']:
            st='insufficient_evidence'; answer='Unknown SKUs: '+', '.join(s['missing']); hits=[]
        elif p.mode=='build':
            warnings.append('Builds optimize total cost, not benchmark performance; only budget and selected SKUs are hard user constraints.')
            if any(e.status=='fail' for e in ev): st='incompatible'; answer='Selected components violate a compatibility, stock or budget rule.'
            else:
                bundles,truncated=solve(catalog.all(),s['selected'],r.budget); st='ok' if bundles else 'insufficient_evidence' if truncated else 'no_match'; answer=f'Found {len(bundles)} verified demo configurations, sorted by total price.' if bundles else 'No verified configuration found within the supplied constraints.'
                if truncated: warnings.append('Search bound reached; cheaper or additional builds may exist.')
            hits=[]
        elif p.mode=='check':
            st=status(ev); answer={'ok':'All applicable modeled checks passed for the selected components. This is not a complete-build guarantee.','incompatible':'One or more modeled checks failed. Review the evidence.','insufficient_evidence':'Not enough applicable specification evidence to confirm compatibility.'}[st]; hits=[]
        else:
            if s['selected']:
                verified=[]
                for h in hits:
                    checks=validate(s['selected']+[h.product],budget=r.budget)
                    if h.product.sku not in r.selected_skus and status(checks)=='ok' and any(h.product.sku in e.skus and len(e.skus)>1 and e.rule!='budget' for e in checks):
                        verified.append(h.model_copy(update={'evidence':checks}))
                hits=verified
            st='ok' if hits else 'no_match'; answer=f'Found {len(hits)} catalog matches.' if hits else 'No matching products found.'
            if s['attempts']>1: warnings.append('Search was broadened; results may be less relevant to the query.')
        result=ShoppingResponse(mode=p.mode,status=st,answer=answer,products=hits,bundles=bundles,evidence=ev,warnings=warnings,attempts=s['attempts'],trace_id=s['trace_id'])
        return {'result':result,'bundles':bundles,'truncated':truncated}
    def evaluator(s):
        result=s['result']; r=s['request']; known={p.sku:p for p in catalog.all()}
        for b in result.bundles:
            if not all(known.get(p.sku)==p for p in b.products): raise ValueError('unverified product')
            if not set(r.selected_skus)<={p.sku for p in b.products}: raise ValueError('missing fixed component')
            if b.total!=sum(p.price for p in b.products) or status(validate(b.products,True,r.budget))!='ok': raise ValueError('invalid bundle')
        for h in result.products:
            if known.get(h.product.sku)!=h.product or h.product.stock<=0: raise ValueError('invalid product')
            if r.budget is not None and h.product.price>r.budget: raise ValueError('budget violation')
            if r.selected_skus and status(validate(s['selected']+[h.product],budget=r.budget))!='ok': raise ValueError('invalid candidate compatibility')
        return {'retry':result.mode=='search' and result.status=='no_match' and not s['missing'] and s['attempts']<2}
    def replan(s): return {'attempts':s['attempts']+1}
    g=StateGraph(State)
    for name,fn in [('supervisor',supervisor),('search_agent',search_worker),('compatibility_agent',compatibility_worker),('synthesizer',synthesize),('evaluator',evaluator),('replan',replan)]: g.add_node(name,fn)
    g.add_edge(START,'supervisor'); g.add_edge('supervisor','search_agent'); g.add_edge('supervisor','compatibility_agent'); g.add_edge(['search_agent','compatibility_agent'],'synthesizer'); g.add_edge('synthesizer','evaluator'); g.add_conditional_edges('evaluator',lambda s:'replan' if s['retry'] else 'done',{'replan':'replan','done':END}); g.add_edge('replan','search_agent'); g.add_edge('replan','compatibility_agent')
    return g.compile()
