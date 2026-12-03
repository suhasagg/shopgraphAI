"""Graph retrieval: lexical + optional semantic seeds, typed attribute expansion."""
import json, re, math, hashlib
from pathlib import Path
from collections import defaultdict
from .models import Product, Hit
from .compatibility import pair

def load_catalog():
    return [Product.model_validate(r) for r in json.loads(Path(__file__).resolve().parents[1].joinpath('data/catalog.json').read_text())]

def words(s): return re.findall(r'[a-z0-9]+',s.lower())
def attributes(p):
    # Normalize semantically equivalent fields into shared graph attributes.
    mapping={'socket':'socket','sockets':'socket','memory':'memory','form':'form','forms':'form','connector':'connector','connectors':'connector','interface':'interface','storage':'interface','slot':'gpu_interface','gpu_slot':'gpu_interface'}
    return sorted({(mapping[k],x) for k,v in p.specs.items() if k in mapping and isinstance(v,str) for x in v.split('|')})
def text(p): return f'{p.sku} {p.name} {p.category} {p.description} {p.specs}'

def fuse(lex, vec):
    scores=defaultdict(float)
    for ranked in (lex,vec):
        for i,sku in enumerate(ranked): scores[sku]+=1/(60+i+1)
    return sorted(scores,key=lambda sku:(-scores[sku],sku))

class MemoryCatalog:
    def __init__(self, products=None): self.products={p.sku:p for p in (load_catalog() if products is None else products)}
    def all(self): return list(self.products.values())
    def get(self,skus): return [self.products[s] for s in skus if s in self.products]
    def health(self): return True
    def close(self): pass
    def search(self,q,category=None,anchors=(),limit=12,wide=False):
        terms=set(words(q)); anchors=list(anchors); candidates={}; paths=defaultdict(list)
        for p in self.all():
            if category and p.category!=category: continue
            score=len(terms & set(words(text(p))))
            for a in self.get(anchors):
                for k,v in sorted(set(attributes(a)) & set(attributes(p))):
                    if a.sku!=p.sku: paths[p.sku].append(f'{a.sku} -[:HAS_ATTRIBUTE]-> {k}:{v} <-[:HAS_ATTRIBUTE]- {p.sku}')
                checks=pair(a,p)
                for e in checks:
                    if all(c.status=='pass' for c in checks): paths[p.sku].append(f'{a.sku} -[:RULE_PASS {e.rule}]- {p.sku}')
            if score or paths[p.sku] or not terms or wide: candidates[p.sku]=score+0.25*len(paths[p.sku])
        return [Hit(product=self.products[s],score=candidates[s],paths=paths[s][:8]) for s in sorted(candidates,key=lambda s:(-candidates[s],s))[:limit]]

class Neo4jCatalog:
    def __init__(self,settings,ai):
        from neo4j import GraphDatabase
        self.driver=GraphDatabase.driver(settings.neo4j_uri,auth=(settings.neo4j_user,settings.neo4j_password),connection_timeout=5,max_transaction_retry_time=5)
        self.db=settings.neo4j_database; self.ai=ai
    def query(self,q,**params):
        from neo4j import Query
        with self.driver.session(database=self.db) as session:
            return [dict(r) for r in session.run(Query(q,timeout=15),**params)]
    def health(self): self.driver.verify_connectivity(); return bool(self.query('MATCH (p:Product) RETURN count(p) AS n')[0]['n'])
    def close(self): self.driver.close()
    @staticmethod
    def decode(row): return Product.model_validate_json(row['payload'])
    def all(self): return [self.decode(r) for r in self.query('MATCH (p:Product) RETURN p.payload AS payload ORDER BY p.sku')]
    def get(self,skus):
        rows=self.query('UNWIND $skus AS sku MATCH (p:Product {sku:sku}) RETURN p.payload AS payload',skus=list(skus)); return [self.decode(r) for r in rows]
    def search(self,q,category=None,anchors=(),limit=12,wide=False):
        safe=' OR '.join(words(q)[:30]); lex=[]; vec=[]
        if safe:
            lex=[r['sku'] for r in self.query('CALL db.index.fulltext.queryNodes("product_text", $q) YIELD node,score WHERE $category IS NULL OR node.category=$category RETURN node.sku AS sku ORDER BY score DESC, sku LIMIT 60',q=safe,category=category)]
        vector=self.ai.embed(q) if safe else None
        if vector:
            vec=[r['sku'] for r in self.query('CALL db.index.vector.queryNodes("product_vector", 60, $vector) YIELD node,score WHERE node.embedding_model=$model AND ($category IS NULL OR node.category=$category) RETURN node.sku AS sku ORDER BY score DESC,sku',vector=vector,category=category,model=self.ai.settings.embedding_model)]
        seeds=fuse(lex,vec); anchor_ids=list(dict.fromkeys([*anchors,*seeds[:8]]))
        rows=self.query('''UNWIND $seeds AS sku MATCH (a:Product {sku:sku})-[:HAS_ATTRIBUTE]->(t:Attribute)<-[:HAS_ATTRIBUTE]-(p:Product) WHERE a<>p AND ($category IS NULL OR p.category=$category) RETURN p.sku AS sku, collect(DISTINCT a.sku + ' -[:HAS_ATTRIBUTE]-> ' + t.key + ' <-[:HAS_ATTRIBUTE]- ' + p.sku)[..8] AS paths LIMIT 200''',seeds=anchor_ids,category=category)
        paths={r['sku']:r['paths'] for r in rows}
        relations=self.query('''UNWIND $seeds AS sku MATCH (a:Product {sku:sku})-[r:PAIR_RULES_PASS]-(p:Product) WHERE ($category IS NULL OR p.category=$category) RETURN p.sku AS sku, collect(DISTINCT a.sku + ' -[:PAIR_RULES_PASS]- ' + p.sku)[..8] AS paths LIMIT 200''',seeds=anchor_ids,category=category)
        for r in relations: paths[r['sku']]=list(dict.fromkeys(paths.get(r['sku'],[])+r['paths']))[:8]
        ids=list(dict.fromkeys([*seeds,*sorted(paths)]))
        if wide or not safe:
            ids=list(dict.fromkeys([*ids,*[r['sku'] for r in self.query('MATCH (p:Product) WHERE $category IS NULL OR p.category=$category RETURN p.sku AS sku ORDER BY p.sku LIMIT 100',category=category)]]))
        products={p.sku:p for p in self.get(ids[:limit])}
        return [Hit(product=products[s],score=1/(1+i),paths=paths.get(s,[])) for i,s in enumerate(ids[:limit]) if s in products]
