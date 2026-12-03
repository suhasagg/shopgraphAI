"""Idempotent, parameterized ingestion for the synthetic catalog; run as admin job."""
from .catalog import load_catalog, attributes, text, Neo4jCatalog
from .ai import AI
from .config import Settings
from .compatibility import pair
from itertools import combinations

def ingest(catalog,ai):
    catalog.query('CREATE CONSTRAINT product_sku IF NOT EXISTS FOR (p:Product) REQUIRE p.sku IS UNIQUE')
    catalog.query('CREATE CONSTRAINT attr_key IF NOT EXISTS FOR (a:Attribute) REQUIRE a.key IS UNIQUE')
    catalog.query('CREATE CONSTRAINT category_name IF NOT EXISTS FOR (c:Category) REQUIRE c.name IS UNIQUE')
    catalog.query('CREATE FULLTEXT INDEX product_text IF NOT EXISTS FOR (p:Product) ON EACH [p.name,p.search_text]')
    catalog.query('CREATE VECTOR INDEX product_vector IF NOT EXISTS FOR (p:Product) ON (p.embedding) OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: "cosine"}}')
    products=load_catalog()
    for p in products:
        v=ai.embed(text(p)); attrs=[k+':'+value for k,value in attributes(p)]
        catalog.query('''MERGE (p:Product {sku:$sku}) SET p.name=$name,p.category=$category,p.payload=$payload,p.search_text=$text,p.embedding=$embedding,p.embedding_model=$model WITH p OPTIONAL MATCH (p)-[old:HAS_ATTRIBUTE|IN_CATEGORY]->() DELETE old WITH DISTINCT p MERGE (c:Category {name:$category}) MERGE (p)-[:IN_CATEGORY]->(c) WITH p FOREACH (key IN $attrs | MERGE (a:Attribute {key:key}) MERGE (p)-[:HAS_ATTRIBUTE]->(a))''',sku=p.sku,name=p.name,category=p.category,payload=p.model_dump_json(),text=text(p),embedding=v,model=ai.settings.embedding_model if v else None,attrs=attrs)
    edges=[]
    for a,b in combinations(products,2):
        checks=pair(a,b)
        if checks and all(e.status=='pass' for e in checks): edges.append({'a':a.sku,'b':b.sku,'rules':[e.rule for e in checks]})
    catalog.query('MATCH (:Product)-[r:PAIR_RULES_PASS]->(:Product) DELETE r')
    catalog.query('UNWIND $edges AS row MATCH (a:Product {sku:row.a}), (b:Product {sku:row.b}) MERGE (a)-[r:PAIR_RULES_PASS]->(b) SET r.rules=row.rules',edges=edges)
    catalog.query('CALL db.awaitIndexes(12)')
if __name__=='__main__':
    settings=Settings.from_env(); ai=AI(settings); c=Neo4jCatalog(settings,ai)
    try: ingest(c,ai); print('Catalog ingested')
    finally: c.close(); ai.close()
