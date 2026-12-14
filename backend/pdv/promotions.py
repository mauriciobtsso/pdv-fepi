"""Non-stacking campaign rules; server is the authority for every checkout."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pydantic import BaseModel, Field, model_validator
from fastapi import APIRouter, Depends
from .db import connection
from .service import fail, audit
from .catalog_metadata import metadata
from .domain import Line
import json
SCHEMA='''CREATE TABLE IF NOT EXISTS terminal_products(terminal_code TEXT REFERENCES terminals(code),sku TEXT REFERENCES products(sku),PRIMARY KEY(terminal_code,sku));
CREATE TABLE IF NOT EXISTS promotions(code TEXT PRIMARY KEY,data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sale_promotions(sale_id TEXT REFERENCES sales(id),sku TEXT,rule TEXT,discount INTEGER NOT NULL,PRIMARY KEY(sale_id,sku));'''
def allowed(c,terminal,sku):
    t=c.execute('SELECT active,restricted FROM terminals WHERE code=?',(terminal,)).fetchone()
    return bool(t and t['active'] and (not t['restricted'] or c.execute('SELECT 1 FROM terminal_products WHERE terminal_code=? AND sku=?',(terminal,sku)).fetchone()))
class Promotion(BaseModel):
    code:str=Field(pattern=r'^[A-Z0-9_-]{2,40}$')
    name:str=Field(min_length=2,max_length=120)
    terminal_code:str=''
    publisher:str=''
    category:str=''
    skus:list[str]=Field(default_factory=list,max_length=50000)
    coupon:str=Field(default='',pattern=r'^[A-Z0-9_-]{0,40}$')
    start:datetime|None=None
    end:datetime|None=None
    bps:int=Field(gt=0,lt=10000)
    active:bool=True
    @model_validator(mode='after')
    def dates(self):
        for key in ('start','end'):
            v=getattr(self,key)
            if v and v.tzinfo is None:setattr(self,key,v.replace(tzinfo=ZoneInfo('America/Fortaleza')))
        if self.start and self.end and self.start>=self.end:raise ValueError('Fim deve ser posterior ao início')
        return self
class Quote(BaseModel):
    lines:list[Line]=Field(min_length=1,max_length=200)
    coupon:str=Field(default='',max_length=40)
def candidates(c,terminal,coupon,now=None):
    now=now or datetime.now(timezone.utc)
    result=[]
    for row in c.execute('SELECT data FROM promotions ORDER BY code'):
        p=Promotion.model_validate_json(row[0])
        if not p.active or (p.terminal_code and p.terminal_code!=terminal) or (p.start and now<p.start) or (p.end and now>=p.end):continue
        if p.coupon and p.coupon!=coupon:continue
        result.append(p)
    return result

def best(product,price,quantity,base,rules):
    m=metadata(product['sku'],product['barcode']);bps=base;rule='EVENTO' if base else ''
    for p in rules:
        if (p.skus and product['sku'] not in p.skus) or (p.publisher and p.publisher!=m['publisher']) or (p.category and p.category!=m['category']):continue
        if p.bps>bps:bps=p.bps;rule=p.code
    return (price*quantity*bps+5000)//10000,rule

def quote(c,terminal,lines,coupon,permissions,base):
    coupon=coupon.strip().upper();rules=candidates(c,terminal,coupon)
    coupon_matches=False;out=[]
    for line in lines:
        p=c.execute('SELECT * FROM products WHERE sku=?',(line.sku,)).fetchone()
        if not p:fail('Produto inexistente: '+line.sku,404)
        if not p['active']:fail('Produto desativado: '+line.sku)
        if not allowed(c,terminal,line.sku):fail('Produto não autorizado neste PDV: '+line.sku,403)
        price=p['price'] if line.unit_price is None else line.unit_price
        if price!=p['price'] and 'price_override' not in permissions:fail('Preço não autorizado',403)
        for r in rules:
            if r.coupon and best(p,price,line.quantity,0,[r])[1]:coupon_matches=True
        amount,rule=best(p,price,line.quantity,base,rules)
        manual=line.discount if line.manual_discount is None else line.manual_discount
        applied=max(amount,manual) if 'discount' in permissions else amount
        if applied>price*line.quantity:fail('Desconto acima do subtotal',422)
        out.append({'sku':line.sku,'discount':applied,'minimum':amount,'rule':rule})
    if coupon and not coupon_matches:fail('Cupom inválido, vencido ou não aplicável ao carrinho',422)
    return out

def router(require):
    r=APIRouter(prefix='/api')
    def admin(u):
        if u['role']!='Administrador':fail('Apenas administrador',403)
    @r.get('/promotions')
    def listing(u=Depends(require('users'))):
        admin(u)
        with connection() as c:return [json.loads(x[0]) for x in c.execute('SELECT data FROM promotions ORDER BY code')]
    @r.post('/promotions')
    def save(p:Promotion,u=Depends(require('users'))):
        admin(u)
        with connection(True) as c:
            if p.terminal_code and not c.execute('SELECT 1 FROM terminals WHERE code=?',(p.terminal_code,)).fetchone():fail('PDV inexistente',422)
            if any(not c.execute('SELECT 1 FROM products WHERE sku=?',(sku,)).fetchone() for sku in set(p.skus)):fail('SKU inexistente',422)
            c.execute('INSERT INTO promotions VALUES (?,?) ON CONFLICT(code) DO UPDATE SET data=excluded.data',(p.code,p.model_dump_json()))
            audit(c,u['id'],'promotion_configured',p.model_dump(mode='json'))
        return {'ok':True}
    @r.post('/promotions/quote')
    def pricing(d:Quote,u=Depends(require('sell'))):
        with connection() as c:
            t=c.execute('SELECT discount_bps FROM terminals WHERE code=? AND active=1',(u['terminal_code'],)).fetchone()
            if not t:fail('PDV inativo',403)
            return quote(c,u['terminal_code'],d.lines,d.coupon,u['permissions'],t[0])
    return r
