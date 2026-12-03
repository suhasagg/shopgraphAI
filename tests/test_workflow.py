import pytest
pytest.importorskip('langgraph')
from app.workflow import build_graph
from app.catalog import MemoryCatalog
from app.ai import AI
from app.config import Settings
from app.models import ShoppingRequest
@pytest.fixture
def graph(): return build_graph(MemoryCatalog(),AI(Settings()))
def invoke(graph,**kw): return graph.invoke({'request':ShoppingRequest(**kw),'trace_id':'test'},{'recursion_limit':24})['result']
def test_build(graph):
    r=invoke(graph,query='build a gaming PC',budget=85000); assert r.status=='ok' and r.bundles

def test_bad_pair(graph): assert invoke(graph,query='check',mode='check',selected_skus=['CPU-A5','MB-I']).status=='incompatible'
def test_unknown_sku(graph): assert invoke(graph,query='check',mode='check',selected_skus=['not-known']).status=='insufficient_evidence'
def test_retry(graph):
    r=invoke(graph,query='no-match-zzzz',mode='search'); assert r.attempts==2 and r.products

def test_api(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv('CATALOG_BACKEND','memory'); monkeypatch.setenv('SHOP_API_KEY','secret'); monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with TestClient(app) as c:
        assert c.get('/health/ready').status_code==200
        assert c.post('/api/shop',json={'query':'RAM'}).status_code==401
        r=c.post('/api/shop',json={'query':'RAM'},headers={'X-API-Key':'secret'}); assert r.status_code==200 and r.json()['products']
        assert c.post('/api/shop',content='x'*17000,headers={'X-API-Key':'secret'}).status_code==413
