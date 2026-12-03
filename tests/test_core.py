from app.catalog import MemoryCatalog, load_catalog, fuse
from app.compatibility import validate,status
from app.solver import solve
from app.ai import AI
from app.config import Settings
from app.models import ShoppingRequest
import pytest

@pytest.fixture
def catalog(): return MemoryCatalog()
def test_catalog(catalog):
    assert len(catalog.all())==27
    assert len({p.sku for p in catalog.all()})==27

def test_socket(catalog):
    ev=validate(catalog.get(['CPU-A5','MB-I'])); assert status(ev)=='incompatible'; assert any(e.rule=='cpu_socket' and e.status=='fail' for e in ev)
def test_memory(catalog): assert status(validate(catalog.get(['MB-A','RAM-4'])))=='incompatible'
def test_good_pair(catalog): assert status(validate(catalog.get(['MB-A','RAM-5'])))=='ok'
def test_unknown(catalog):
    p,q=catalog.get(['MB-A','RAM-5']); q=q.model_copy(update={'specs':{}}); assert status(validate([p,q]))=='insufficient_evidence'
def test_power(catalog):
    ev=validate(catalog.get(['CPU-I7','GPU-H','PSU-450'])); assert any(e.rule=='power_headroom' and e.status=='fail' for e in ev)
def test_clearance(catalog): assert status(validate(catalog.get(['GPU-H','CASE-M'])))=='incompatible'
def test_duplicate_category(catalog): assert status(validate(catalog.get(['CPU-A5','CPU-A7'])))=='incompatible'
def test_no_rule(catalog): assert status(validate(catalog.get(['CPU-A5','SSD-1'])))=='insufficient_evidence'
def test_graph_expansion(catalog):
    hits=catalog.search('nonsense','ram',['MB-A']); assert hits and all(h.product.specs['memory']=='DDR5' for h in hits); assert all(h.paths for h in hits)
def test_solver(catalog):
    bundles,truncated=solve(catalog.all(),catalog.get(['CPU-A5']),85000)
    assert bundles and not truncated
    assert all(len(b.products)==8 and b.total<=85000 and status(b.evidence)=='ok' for b in bundles)
    assert all('CPU-A5' in [p.sku for p in b.products] for b in bundles)
    assert [b.total for b in bundles]==sorted(b.total for b in bundles)
def test_low_budget(catalog): assert solve(catalog.all(),[],10000)[0]==[]
def test_bounded(catalog): assert solve(catalog.all(),[],100000,max_nodes=1)==([],True)
def test_stock(catalog):
    p=catalog.get(['CPU-A5'])[0].model_copy(update={'stock':0}); assert status(validate([p]))=='incompatible'
def test_plan():
    ai=AI(Settings()); assert ai.plan(ShoppingRequest(query='Build a gaming PC')).mode=='build'; assert ai.plan(ShoppingRequest(query='DDR5 RAM')).category=='ram'
def test_fuse(): assert fuse(['A','B'],['B','C'])[0]=='B'
def test_request_validation():
    with pytest.raises(ValueError): ShoppingRequest(query='x',selected_skus=['A','A'])
def test_complete(catalog): assert status(validate(catalog.get(['CPU-A5','MB-A']),complete=True))=='insufficient_evidence'
def test_budget_inference():
    assert ShoppingRequest(query='Build under ₹85,000').budget==85000
    assert ShoppingRequest(query='Build under 85k').budget==85000
    assert ShoppingRequest(query='Build under ₹85,000',budget=50000).budget==50000
