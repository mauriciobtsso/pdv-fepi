"""Managerial contribution: immutable sale snapshots, never accounting entries."""
import json
from typing import Literal
from pathlib import Path
from pydantic import BaseModel, Field, model_validator
from fastapi import APIRouter, Depends
from .db import connection, columns, payment_order

SCHEMA='''
CREATE TABLE IF NOT EXISTS product_costs(sku TEXT PRIMARY KEY REFERENCES products(sku),unit_cost INTEGER CHECK(unit_cost>=0),origin TEXT NOT NULL,reference TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sale_profit(sale_id TEXT PRIMARY KEY REFERENCES sales(id),detail TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS profit_no_update BEFORE UPDATE ON sale_profit BEGIN SELECT RAISE(ABORT,'Resultado histórico imutável'); END;
CREATE TRIGGER IF NOT EXISTS profit_no_delete BEFORE DELETE ON sale_profit BEGIN SELECT RAISE(ABORT,'Resultado histórico imutável'); END;
'''
DEFAULT={'monthly_cost':None,'monthly_units':None,'period':'','rates':{},'settlement':{}}
ORIGINS={'purchase':'Aquisição / custo informado','donation':'Doação / sebo — referência interna passivo FEPI (sem dívida)','zero_unverified':'Custo zero — referência interna passivo FEPI; origem a conferir','other_zero':'Sem desembolso — referência interna passivo FEPI (sem dívida)','unknown':'Custo não informado'}
METHODS=['dinheiro','pix','debito','outro']+[f'credito:{n}' for n in range(1,13)]
class Fee(BaseModel):
    bps:int=Field(ge=0,le=10000)
    fixed:int=Field(ge=0,le=10000000)
    cap:int|None=Field(default=None,ge=0)
    status:Literal['estimated','confirmed']='confirmed'
class Config(BaseModel):
    monthly_cost:int|None=Field(default=None,ge=0,le=100000000000)
    monthly_units:int|None=Field(default=None,gt=0,le=100000000)
    period:str=Field(default='',max_length=100)
    rates:dict[str,Fee]=Field(default_factory=dict)
    settlement:dict=Field(default_factory=dict)
    @model_validator(mode='after')
    def validate_config(self):
        if not set(self.rates)<=set(METHODS):raise ValueError('Modalidade inválida')
        if (self.monthly_cost is None)!=(self.monthly_units is None):raise ValueError('Informe custeio e quantidade juntos')
        if self.monthly_cost is not None and not self.period.strip():raise ValueError('Informe período de referência')
        from .receivables import validate_rules
        validate_rules(self.settlement)
        return self
class Cost(BaseModel):
    unit_cost:int|None=Field(default=None,ge=0,le=100000000)
    origin:Literal['purchase','donation','zero_unverified','other_zero','unknown']
    reference:str=Field(default='',max_length=400)
    @model_validator(mode='after')
    def validate_cost(self):
        if self.origin in ('donation','zero_unverified','other_zero') and self.unit_cost!=0:raise ValueError('Origem sem desembolso exige custo zero')
        if self.origin=='purchase' and (self.unit_cost is None or self.unit_cost<=0):raise ValueError('Aquisição exige custo positivo')
        if self.origin=='unknown' and self.unit_cost is not None:raise ValueError('Custo desconhecido deve ficar vazio')
        if not self.reference.strip():raise ValueError('Informe a fonte ou justificativa')
        return self

def init(c):
    if 'fiscal_mills' not in columns(c, 'product_costs'):
        c.execute('ALTER TABLE product_costs ADD COLUMN fiscal_mills INTEGER CHECK(fiscal_mills>=0)')
    # Snapshot is historical; do not overwrite manually confirmed cost on restart.
    c.execute('''INSERT INTO product_costs(sku,unit_cost,origin,reference) SELECT p.sku,m.cost_cents,CASE WHEN m.cost_cents=0 THEN 'zero_unverified' ELSE 'purchase' END,'Relatório inicial MarketUP — Estoque Padrão' FROM products p JOIN marketup_snapshot m ON m.barcode=p.barcode AND m.location='Estoque Padrão' WHERE p.sku=m.barcode AND m.cost_cents>=0 AND p.source='marketup_export' ON CONFLICT(sku) DO NOTHING ''')

    if not c.execute("SELECT 1 FROM settings WHERE key='boa_nova_costs_1043012'").fetchone() and c.execute("SELECT 1 FROM settings WHERE key='initial_marketup_snapshot'").fetchone():
        doc=json.loads((Path(__file__).parent/'data'/'boa_nova_costs.json').read_text())
        updated=0; conflicts=[]
        for row in doc['records']:
            sku=row['sku']; mills=row['fiscal_mills']; old=c.execute('SELECT * FROM product_costs WHERE sku=?',(sku,)).fetchone()
            if not old or old['unit_cost']!=row['previous_cents'] or old['reference']!='Relatório inicial MarketUP — Estoque Padrão':
                conflicts.append(sku); continue
            c.execute('UPDATE product_costs SET unit_cost=?,fiscal_mills=?,origin=?,reference=? WHERE sku=?',(round_div(mills,10),mills,'purchase',doc['source'],sku));updated+=1
        result={'updated':updated,'conflicts':conflicts,'source':doc['source'],'sha256':doc['source_sha256']}
        c.execute("INSERT INTO settings VALUES ('boa_nova_costs_1043012',?)",(json.dumps(result,ensure_ascii=False),))
        c.execute("INSERT INTO audit(user_id,event,detail) VALUES (NULL,'product_cost_migration',?)",(json.dumps(result,ensure_ascii=False),))

def config(c):
    row=c.execute("SELECT value FROM settings WHERE key='profit_config'").fetchone()
    from .annual import current
    from .receivables import defaults
    v=json.loads(row[0]) if row else DEFAULT.copy()
    b=current(c)
    if c.execute("SELECT 1 FROM settings WHERE key='mode' AND value<>'demo'").fetchone():v.update(monthly_cost=None,monthly_units=None,period='DRE anual pendente')
    if b:
        v.update(monthly_cost=None,monthly_units=None,period=f'DRE {b["exercise"]} — base anual de {b["volumes"]} livros',annual_basis=b)
        if not row:v['rates']=defaults()['rates']
    v.setdefault('settlement',{})
    v['settlement']=defaults()['settlement']|v['settlement']
    return v

def round_div(n,d):return (2*n+d)//(2*d)
def allocate(total,weights):
    if not weights:return []
    if not sum(weights):return [0]*len(weights)
    d=sum(weights); base=[total*w//d for w in weights]; rem=total-sum(base)
    order=sorted(range(len(weights)),key=lambda i:(-(total*weights[i]%d),i))
    for i in order[:rem]:base[i]+=1
    return base

def snapshot(c,sale_id,items,payments):
    cfg=config(c); rows=[]; fees=[]
    for product,line,price in items:
        r=c.execute('SELECT * FROM product_costs WHERE sku=?',(line.sku,)).fetchone()
        unit=r['unit_cost'] if r else None; mills=r['fiscal_mills'] if r else None; origin=r['origin'] if r else 'unknown'
        net=price*line.quantity-line.discount
        rows.append({'sku':line.sku,'name':product['name'],'qty':line.quantity,'catalog_unit':product['price'],'unit_price':price,'price_variation':(product['price']-price)*line.quantity,'discount':line.discount,'gross':price*line.quantity,'net':net,'unit_cost':unit,'fiscal_mills':mills,'cost':round_div(mills*line.quantity,10) if mills is not None else unit*line.quantity if unit is not None else None,'origin':origin,'origin_label':ORIGINS[origin],'reference':r['reference'] if r else '', 'fees_by_method':[]})
    weights=[r['net'] for r in rows]
    for p in payments:
        key=f'credito:{p.installments}' if p.method=='credito' else p.method
        rate=cfg['rates'].get(key); fee=round_div(p.amount*rate['bps'],10000)+rate['fixed'] if rate is not None else None
        if fee is not None and rate.get('cap') is not None:fee=min(fee,rate['cap'])
        detail={'method':key,'amount':p.amount,'bps':rate['bps'] if rate else None,'fixed':rate['fixed'] if rate else None,'cap':rate.get('cap') if rate else None,'fee':fee,'rate_status':rate.get('status','confirmed') if rate else 'unknown'}
        fees.append(detail)
        allocated=allocate(fee,weights) if fee is not None else [None]*len(rows)
        for r,f in zip(rows,allocated):r['fees_by_method'].append({'method':key,'fee':f})
    units=sum(r['qty'] for r in rows)
    overhead=cfg['monthly_cost']; volume=cfg['monthly_units']
    apportioned=allocate(round_div(overhead*units,volume),[r['qty'] for r in rows]) if overhead is not None and volume else [None]*len(rows)
    basis=cfg.get('annual_basis')
    if basis:
        from .annual import is_book
        book_weights=[r['qty'] if is_book(c,r['sku']) else 0 for r in rows]
        book_units=sum(book_weights); amount=round_div(basis['annual_cents']*book_units,basis['volumes'])
        apportioned=allocate(amount,book_weights)
        c.execute('INSERT INTO overhead_ledger VALUES (?,?,?,?)',(sale_id,basis['id'],book_units,amount))
    for r,share in zip(rows,apportioned):
        r['overhead']=share
        r['fee']=sum(x['fee'] for x in r['fees_by_method']) if all(x['fee'] is not None for x in r['fees_by_method']) else None
        r['contribution']=r['net']-r['cost']-r['fee'] if r['cost'] is not None and r['fee'] is not None else None
        r['result']=r['contribution']-share if r['contribution'] is not None and share is not None else None
        r['avg_result_per_unit']=r['result']/r['qty'] if r['result'] is not None else None
    totals={k:sum(r[k] for r in rows) if all(r[k] is not None for r in rows) else None for k in ['gross','net','discount','price_variation','cost','fee','overhead','contribution','result']}
    detail={'items':rows,'payments':fees,'totals':totals,'config':cfg,'estimated':True,'complete':totals['result'] is not None and all(r['origin']!='zero_unverified' for r in rows)}
    from .annual import verify
    if basis and not verify(c,sale_id,detail):raise ValueError('Conferência independente do custeio falhou')
    if not verify_financial(c,sale_id,detail):raise ValueError('Conferência independente de custos e taxas falhou')
    c.execute('INSERT INTO sale_profit VALUES (?,?)',(sale_id,json.dumps(detail,ensure_ascii=False)))
    from .receivables import record_sale
    record_sale(c,sale_id,fees,cfg)

def verify_financial(c,sale_id,detail):
    """Reconcile independently against immutable sale lines and payment records.
    Historical cost/tax inputs come from the sale snapshot, not current settings.
    """
    from decimal import Decimal, ROUND_HALF_UP
    def cent(v):return int(Decimal(v).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    def total(values):return sum(values) if all(v is not None for v in values) else None
    rows=detail['items']; payments=detail['payments']; cfg=detail['config']
    actual={r['sku']:r for r in c.execute('SELECT * FROM lines WHERE sale_id=?',(sale_id,))}
    if len(rows)!=len(actual) or set(actual)!={r['sku'] for r in rows}:return False
    stored=list(c.execute(f'SELECT * FROM payments WHERE sale_id=? ORDER BY {payment_order("")}',(sale_id,)))
    if len(stored)!=len(payments):return False
    weights=[r['net'] for r in rows]; denominator=sum(weights)
    if denominator<=0:return False
    for i,(p,dbp) in enumerate(zip(payments,stored)):
        key=f'credito:{dbp["installments"]}' if dbp['method']=='credito' else dbp['method']; rate=cfg['rates'].get(key)
        if p['method']!=key or p['amount']!=dbp['amount']:return False
        fee=None if rate is None else cent(Decimal(dbp['amount'])*rate['bps']/10000)+rate['fixed']
        if fee is not None and rate.get('cap') is not None:fee=min(fee,rate['cap'])
        if p['fee']!=fee:return False
        shares=[None]*len(rows)
        if fee is not None:
            divs=[divmod(fee*w,denominator) for w in weights];shares=[q for q,_ in divs]
            for j in sorted(range(len(rows)),key=lambda j:(-divs[j][1],j))[:fee-sum(shares)]:shares[j]+=1
        if any(len(r['fees_by_method'])!=len(payments) or r['fees_by_method'][i]!={'method':key,'fee':share} for r,share in zip(rows,shares)):return False
    for r in rows:
        l=actual[r['sku']];q=l['quantity']; gross=q*l['unit_price']; net=gross-l['discount']
        if (r['qty'],r['unit_price'],r['discount'],r['gross'],r['net'])!=(q,l['unit_price'],l['discount'],gross,net):return False
        mills=r.get('fiscal_mills');cost=cent(Decimal(mills*q)/10) if mills is not None else r['unit_cost']*q if r['unit_cost'] is not None else None
        fee=total([x['fee'] for x in r['fees_by_method']]); contribution=net-cost-fee if cost is not None and fee is not None else None
        result=contribution-r['overhead'] if contribution is not None and r['overhead'] is not None else None
        if (r['cost'],r['fee'],r['contribution'],r['result'])!=(cost,fee,contribution,result):return False
        if r['price_variation']!=(r['catalog_unit']-r['unit_price'])*q:return False
    return all(detail['totals'][k]==total([r[k] for r in rows]) for k in ('gross','net','discount','price_variation','cost','fee','overhead','contribution','result'))

def inspect_financial(c,flag):
    for row in c.execute('SELECT sale_id,detail FROM sale_profit'):
        try:ok=verify_financial(c,row['sale_id'],json.loads(row['detail']))
        except Exception:ok=False
        if not ok:flag('profit:'+row['sale_id'],'Resultado gerencial: divergência de custo, taxa ou valores',{'id':row['sale_id']})

def routes(require):
    from .service import audit,fail
    router=APIRouter()
    @router.get('/api/profit/config')
    def get_config(u=Depends(require('profit_admin'))):
        with connection() as c:return config(c)
    @router.put('/api/profit/config')
    def set_config(data:Config,u=Depends(require('profit_admin'))):
        with connection(True) as c:
            v=data.model_dump();old=config(c)
            if c.execute("SELECT 1 FROM settings WHERE key='mode' AND value<>'demo'").fetchone() and v['monthly_cost'] is not None:fail('Use exclusivamente a DRE anual para custeio',422)
            if old.get('annual_basis') and v['monthly_cost'] is not None:fail('Custeio anual já ativo; não acumular custeio mensal',422)
            c.execute("INSERT INTO settings VALUES ('profit_config',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(v),));audit(c,u['id'],'profit_config',{'before':old,'after':v})
        return {'ok':True}
    from .annual import Basis,apply,current,target,scan
    @router.get('/api/profit/dre')
    def dre(u=Depends(require('profit_admin'))):
        with connection() as c:
            r=c.execute("SELECT value FROM settings WHERE key='dre_scan'").fetchone()
            return {'basis':current(c),'target_exercise':target(),'scan':json.loads(r[0]) if r else None}
    @router.post('/api/profit/dre')
    def set_dre(data:Basis,u=Depends(require('profit_admin'))):
        with connection(True) as c:
            try:return apply(c,data,u['id'])
            except ValueError as e:fail(str(e),422)
    @router.post('/api/profit/dre/scan')
    def scan_dre(u=Depends(require('profit_admin'))):return scan()
    @router.get('/api/profit/migration')
    def migration(u=Depends(require('profit_admin'))):
        with connection() as c:
            r=c.execute("SELECT value FROM settings WHERE key='boa_nova_costs_1043012'").fetchone()
            return json.loads(r[0]) if r else None
    @router.get('/api/profit/products')
    def search(q:str='',u=Depends(require('profit_admin'))):
        with connection() as c:
            return [dict(r) for r in c.execute('''SELECT p.sku,p.name,p.price,k.unit_cost,k.fiscal_mills,COALESCE(k.origin,'unknown') origin,COALESCE(k.reference,'') reference FROM products p LEFT JOIN product_costs k ON p.sku=k.sku WHERE (?<>'' AND (p.name LIKE ? OR p.sku LIKE ? OR p.barcode LIKE ?)) ORDER BY p.name LIMIT 80''',(q,'%'+q+'%','%'+q+'%','%'+q+'%'))]
    @router.put('/api/profit/products/{sku}')
    def update(sku:str,data:Cost,u=Depends(require('profit_admin'))):
        with connection(True) as c:
            if not c.execute('SELECT 1 FROM products WHERE sku=?',(sku,)).fetchone():fail('Produto inexistente',404)
            prior=c.execute('SELECT * FROM product_costs WHERE sku=?',(sku,)).fetchone()
            c.execute('INSERT INTO product_costs(sku,unit_cost,origin,reference) VALUES (?,?,?,?) ON CONFLICT(sku) DO UPDATE SET unit_cost=excluded.unit_cost,origin=excluded.origin,reference=excluded.reference,fiscal_mills=NULL',(sku,data.unit_cost,data.origin,data.reference))
            audit(c,u['id'],'product_cost',{'sku':sku,'before':dict(prior) if prior else None,'after':data.model_dump()})
        return {'ok':True}
    @router.get('/api/profit/sales/{sale_id}')
    def get_sale(sale_id:str,u=Depends(require('profit_view'))):
        with connection() as c:
            sale=c.execute('SELECT id,created,total,mode FROM sales WHERE id=?',(sale_id,)).fetchone()
            if not sale:fail('Venda inexistente',404)
            row=c.execute('SELECT detail FROM sale_profit WHERE sale_id=?',(sale_id,)).fetchone()
            return dict(sale)|{'profit':json.loads(row[0]) if row else None}
    return router
