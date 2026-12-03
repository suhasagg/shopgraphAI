from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
import re

Category = Literal['cpu','motherboard','ram','gpu','psu','case','cooler','storage']
REQUIRED = ('cpu','motherboard','ram','gpu','psu','case','cooler','storage')
class Product(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku: str
    name: str
    category: Category
    price: int = Field(ge=0, description='INR whole rupees')
    stock: int = Field(ge=0)
    description: str
    specs: dict[str, str | int]
    source: str

class ShoppingRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(min_length=1,max_length=1500)
    mode: Literal['auto','search','check','build'] = 'auto'
    budget: int | None = Field(default=None,gt=0,le=10000000)
    selected_skus: list[str] = Field(default_factory=list,max_length=8)
    @model_validator(mode="after")
    def infer_budget(self):
        if self.budget is None:
            m=re.search(r"\b(?:under|below|budget(?: of)?|up to|max(?:imum)?)\s*(?:₹|INR\s*|Rs\.?\s*)?([0-9][0-9,]*)(?:\s*(k)\b)?(?![0-9.,])",self.query,re.I)
            if m:
                n=int(m[1].replace(",",""))*(1000 if m[2] else 1)
                if not 0<n<=10000000: raise ValueError("inferred budget out of range")
                self.budget=n
        return self
    @field_validator('selected_skus')
    @classmethod
    def unique(cls,v):
        if len(set(v)) != len(v): raise ValueError('duplicate SKU')
        if any(not s or len(s)>80 for s in v): raise ValueError('invalid SKU')
        return v

class Plan(BaseModel):
    mode: Literal['search','check','build']
    category: Category | None = None
    keywords: str = Field(max_length=250)

class Evidence(BaseModel):
    id: str
    rule: str
    status: Literal['pass','fail','unknown']
    detail: str
    skus: list[str]
    sources: list[str]

class Hit(BaseModel):
    product: Product
    score: float
    paths: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)

class Bundle(BaseModel):
    products: list[Product]
    total: int
    evidence: list[Evidence]

class ShoppingResponse(BaseModel):
    mode: Literal['search','check','build']
    status: Literal['ok','incompatible','insufficient_evidence','no_match']
    answer: str
    products: list[Hit] = Field(default_factory=list)
    bundles: list[Bundle] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    attempts: int = 1
    trace_id: str
