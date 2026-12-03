import os
from dataclasses import dataclass
@dataclass(frozen=True)
class Settings:
    backend: str = 'memory'
    neo4j_uri: str = 'bolt://localhost:7687'
    neo4j_user: str = 'neo4j'
    neo4j_password: str = ''
    neo4j_database: str = 'neo4j'
    openai_key: str = ''
    model: str = 'gpt-4.1-mini'
    embedding_model: str = 'text-embedding-3-small'
    api_key: str = ''
    max_concurrent: int = 8
    @classmethod
    def from_env(cls):
        s=cls(os.getenv('CATALOG_BACKEND','memory'),os.getenv('NEO4J_URI','bolt://localhost:7687'),os.getenv('NEO4J_USER','neo4j'),os.getenv('NEO4J_PASSWORD',''),os.getenv('NEO4J_DATABASE','neo4j'),os.getenv('OPENAI_API_KEY',''),os.getenv('OPENAI_MODEL','gpt-4.1-mini'),os.getenv('EMBEDDING_MODEL','text-embedding-3-small'),os.getenv('SHOP_API_KEY',''),int(os.getenv('MAX_CONCURRENT','8')))
        if s.backend not in ('memory','neo4j') or not 1<=s.max_concurrent<=100: raise ValueError('Invalid configuration')
        if s.backend=='neo4j' and (not s.neo4j_password or not s.api_key): raise ValueError('Neo4j mode requires password and SHOP_API_KEY')
        return s
