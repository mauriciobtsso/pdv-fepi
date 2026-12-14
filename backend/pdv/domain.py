from typing import Literal
from pydantic import BaseModel, Field, model_validator, field_validator

class Login(BaseModel):
    device_id: str | None = Field(default=None, min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    username: str = Field(min_length=1,max_length=100)
    password: str = Field(min_length=1,max_length=256)
    terminal_code: str = Field(default="SEDE-01",min_length=2,max_length=30,pattern=r"^[A-Z0-9_-]+$")
    takeover: bool = False
class Line(BaseModel):
    sku: str
    quantity: int = Field(gt=0,le=10000)
    unit_price: int | None = Field(default=None,ge=0,le=100000000)
    discount: int = Field(default=0,ge=0)
    manual_discount: int | None = Field(default=None,ge=0)
class Payment(BaseModel):
    method: Literal['dinheiro','pix','debito','credito','outro']
    amount: int = Field(gt=0)
    installments: int = Field(default=1,ge=1,le=12)
    @model_validator(mode="after")
    def validate_installments(self):
        if self.method != "credito" and self.installments != 1: raise ValueError("Parcelamento somente no crédito")
        if self.installments > self.amount: raise ValueError("Valor insuficiente para as parcelas")
        return self
class Sale(BaseModel):
    coupon: str = Field(default="",max_length=40)
    customer_id: int = Field(gt=0)
    seller_id: int = Field(gt=0)
    id: str = Field(min_length=16,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    lines: list[Line] = Field(min_length=1,max_length=200)
    payments: list[Payment] = Field(min_length=1,max_length=10)
    @model_validator(mode='after')
    def unique(self):
        if len({l.sku for l in self.lines})!=len(self.lines): raise ValueError('SKU duplicado')
        return self
class Amount(BaseModel):
    amount: int = Field(ge=0,le=1000000000)
class Product(BaseModel):
    sku: str = Field(min_length=1,max_length=100)
    barcode: str = Field(default='',max_length=100)
    name: str = Field(min_length=1,max_length=300)
    subtitle: str = Field(default='',max_length=300)
    author: str = Field(default='',max_length=300)
    publisher: str = Field(default='',max_length=200)
    edition: str = Field(default='',max_length=100)
    publication_year: int | None = Field(default=None,ge=1000,le=2200)
    language: str = Field(default='Português',max_length=80)
    format: str = Field(default='',max_length=100)
    pages: int | None = Field(default=None,ge=1,le=100000)
    category: str = Field(default='',max_length=160)
    keywords: str = Field(default='',max_length=500)
    description: str = Field(default='',max_length=5000)
    supplier: str = Field(default='',max_length=200)
    location: str = Field(default='',max_length=160)
    min_stock: int = Field(default=0,ge=0,le=100000000)
    price: int = Field(ge=0,le=100000000)
    stock: int = Field(ge=0,le=100000000)
    unit_cost: int | None = Field(default=None,ge=0,le=100000000)
class Catalog(BaseModel):
    products: list[Product] = Field(min_length=1,max_length=50000)
    source: Literal['marketup_export','demo']
class ProductEdit(BaseModel):
    barcode: str = Field(default='',max_length=100)
    name: str = Field(min_length=1,max_length=300)
    subtitle: str = Field(default='',max_length=300)
    author: str = Field(default='',max_length=300)
    publisher: str = Field(default='',max_length=200)
    edition: str = Field(default='',max_length=100)
    publication_year: int | None = Field(default=None,ge=1000,le=2200)
    language: str = Field(default='Português',max_length=80)
    format: str = Field(default='',max_length=100)
    pages: int | None = Field(default=None,ge=1,le=100000)
    category: str = Field(default='',max_length=160)
    keywords: str = Field(default='',max_length=500)
    description: str = Field(default='',max_length=5000)
    supplier: str = Field(default='',max_length=200)
    location: str = Field(default='',max_length=160)
    min_stock: int = Field(default=0,ge=0,le=100000000)
    price: int = Field(ge=0,le=100000000)
    unit_cost: int | None = Field(default=None,ge=0,le=100000000)
class Role(BaseModel):
    name: str = Field(min_length=1,max_length=80)
    permissions: list[str]
from .passwords import validate_password

class User(BaseModel):
    username: str = Field(min_length=3,max_length=100)
    password: str
    @field_validator("password")
    @classmethod
    def password_policy(cls, value): return validate_password(value)
    role: str
class UserUpdate(BaseModel):
    role: str
    active: bool = True
    password: str | None = None
    @field_validator("password")
    @classmethod
    def password_policy(cls, value): return validate_password(value) if value is not None else None
class Reconcile(BaseModel):
    external_ref: str = Field(min_length=1,max_length=120)

class CashCount(Amount):
    reason: str = Field(default='',max_length=500)
class CashMovement(BaseModel):
    id: str = Field(min_length=16,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    kind: Literal['withdrawal','reinforcement']
    amount: int = Field(gt=0,le=1000000000)
    reason: str = Field(min_length=5,max_length=500)
    @model_validator(mode='after')
    def nonblank(self):
        if len(self.reason.strip())<5: raise ValueError('Informe o motivo do movimento')
        return self
