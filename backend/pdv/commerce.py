"""Authorized local customer, membership and file-import services."""
import base64, csv, io, json, re, hashlib
from decimal import Decimal, InvalidOperation
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from fastapi import APIRouter, Depends
from .db import connection
from .service import audit, fail, mode, import_catalog
from .domain import Catalog, Payment
from . import cash

SCHEMA = '''
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', external_ref TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS member_dues(id TEXT PRIMARY KEY, member_ref TEXT NOT NULL, member_name TEXT NOT NULL, period TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0), UNIQUE(member_ref,period));
CREATE TABLE IF NOT EXISTS dues_receipts(id TEXT PRIMARY KEY, due_id TEXT UNIQUE NOT NULL REFERENCES member_dues(id), user_id INTEGER NOT NULL REFERENCES users(id), register_id INTEGER NOT NULL REFERENCES registers(id), amount INTEGER NOT NULL CHECK(amount>0), method TEXT NOT NULL, installments INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, fingerprint TEXT NOT NULL, mode TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS dues_no_update BEFORE UPDATE ON dues_receipts BEGIN SELECT RAISE(ABORT,'Recebimento imutável'); END;
CREATE TRIGGER IF NOT EXISTS dues_no_delete BEFORE DELETE ON dues_receipts BEGIN SELECT RAISE(ABORT,'Recebimento imutável'); END;
'''
class Customer(BaseModel):
    name: str = Field(min_length=2,max_length=200)
    phone: str = Field(default='',max_length=40)
    email: str = Field(default='',max_length=200)
    cpf: str|None = Field(default=None,max_length=20)
    @field_validator('cpf')
    @classmethod
    def valid_cpf(cls, value):
        if value is None or not value.strip(): return None
        if not re.fullmatch(r'[0-9.\- ]+', value): raise ValueError('CPF inválido')
        digits=re.sub(r'[^0-9]','',value)
        if len(digits)!=11 or len(set(digits))==1: raise ValueError('CPF inválido')
        for n in (9,10):
            check=(sum(int(digits[i])*(n+1-i) for i in range(n))*10)%11%10
            if check!=int(digits[n]): raise ValueError('CPF inválido')
        return digits
class FileData(BaseModel):
    filename: str = Field(max_length=255)
    content: str = Field(max_length=14000000)
class ImportData(FileData):
    mapping: dict[str,str]
    stock_file: FileData|None=None
    stock_mapping: dict[str,str]|None=None
    stock_location: str|None=None
    confirm: bool=False
class Due(BaseModel):
    id: str=Field(min_length=1,max_length=100)
    member_ref: str=Field(min_length=1,max_length=100)
    member_name: str=Field(min_length=2,max_length=200)
    period: str=Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    amount: int=Field(gt=0,le=100000000)
class Dues(BaseModel):
    dues: list[Due]=Field(min_length=1,max_length=50000)
class Receipt(BaseModel):
    id: str=Field(min_length=16,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    due_id: str
    payment: Payment

def table(f):
    try:
        raw=base64.b64decode(f.content,validate=True)
        if len(raw)>10_000_000: raise ValueError('Arquivo superior a 10 MB')
        if f.filename.lower().endswith('.xlsx'):
            import zipfile
            from openpyxl import load_workbook
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist())>100_000_000: raise ValueError('Planilha descompactada muito grande')
            w=load_workbook(io.BytesIO(raw),read_only=True,data_only=True); it=w.active.iter_rows(values_only=True)
            try: rows=list(it)
            finally: w.close()
        elif f.filename.lower().endswith('.csv'):
            try: text=raw.decode('utf-8-sig')
            except UnicodeDecodeError: text=raw.decode('cp1252')
            try: dialect=csv.Sniffer().sniff(text[:4096],delimiters=';,\t')
            except csv.Error: dialect='excel'
            rows=list(csv.reader(io.StringIO(text),dialect))
        else: raise ValueError('Use CSV ou XLSX (converta XLS no Excel)')
        if not rows or len(rows)>50001: raise ValueError('Arquivo vazio ou superior a 50 mil linhas')
        headers=[str(x or '').strip() for x in rows[0]]
        while headers and not headers[-1]: headers.pop()
        if not headers or len(set(headers))!=len(headers): raise ValueError('Cabeçalhos vazios ou duplicados')
        width=len(headers)
        clean_rows=[list(r[:width])+[None]*max(0,width-len(r)) for r in rows[1:]]
        return headers,[dict(zip(headers,r)) for r in clean_rows if any(x is not None and str(x).strip() for x in r)]
    except Exception as e: fail('Arquivo inválido: '+str(e),422)

def ident(v):
    if isinstance(v,float) and v.is_integer(): return str(int(v))
    return str(v if v is not None else '').strip()
def number(v,scale=1,allow_negative=False):
    s=ident(v).replace('R$','').replace(' ','')
    if ',' in s: s=s.replace('.','').replace(',','.')
    n=Decimal(s)*scale
    if not n.is_finite() or (not allow_negative and n<0) or n!=n.to_integral_value(): raise ValueError('Valor inválido ou fracionário')
    return int(n)
def normalize(f):
    _,rows=table(f); m=f.mapping; stock={}
    try:
        if f.stock_file:
            _,srows=table(f.stock_file); sm=f.stock_mapping or {}
            for r in srows:
                if sm.get('location') and ident(r[sm['location']])!=f.stock_location: continue
                k=ident(r[sm['sku']]); qty=max(0,number(r[sm['stock']],allow_negative=True));
                if not k or k in stock: raise ValueError('Estoque: chave vazia ou repetida; selecione um único local e uma linha por produto')
                stock[k]=qty
        out=[]
        for i,r in enumerate(rows,2):
            k=ident(r[m['sku']]); b=ident(r[m['barcode']]) if m.get('barcode') else ''
            if not k: raise ValueError(f'Linha {i}: código vazio')
            lookup=ident(r[m.get('stock_key') or m['sku']])
            if f.stock_file and lookup not in stock: raise ValueError(f'Linha {i}: produto sem correspondência no estoque ({lookup})')
            def text(key,default=''):
                return ident(r[m[key]]) if m.get(key) else default
            def optional_number(key,scale=1):
                return number(r[m[key]],scale) if m.get(key) and ident(r[m[key]]) else None
            out.append(dict(sku=k,name=ident(r[m['name']]),barcode=b,subtitle=text('subtitle'),author=text('author'),publisher=text('publisher'),edition=text('edition'),publication_year=optional_number('publication_year'),language=text('language','Português'),format=text('format'),pages=optional_number('pages'),category=text('category'),keywords=text('keywords'),description=text('description'),supplier=text('supplier'),location=text('location'),min_stock=optional_number('min_stock') or 0,price=number(r[m['price']],100),stock=stock[lookup] if f.stock_file else max(0,number(r[m['stock']],allow_negative=True)),unit_cost=number(r[m['unit_cost']],100) if m.get('unit_cost') else None))
        if len({p['sku'] for p in out})!=len(out): raise ValueError('SKU repetido')
        bs=[p['barcode'] for p in out if p['barcode']]
        if len(set(bs))!=len(bs): raise ValueError('Código de barras duplicado; corrija a exportação')
        return out
    except (KeyError,ValueError,InvalidOperation) as e: fail('Conferência: '+str(e),422)

def routes(require):
    r=APIRouter(prefix='/api')
    @r.post('/marketup/headers')
    def headers(f:FileData,u=Depends(require('catalog'))):
        h,rows=table(f); return {'headers':h,'count':len(rows)}
    @r.post('/marketup/import')
    def marketup(f:ImportData,u=Depends(require('catalog'))):
        products=normalize(f)
        with connection() as c: source='demo' if mode(c)=='demo' else 'marketup_export'
        payload=Catalog(products=products,source=source)
        if not f.confirm: return {'count':len(products),'units':sum(p['stock'] for p in products),'sample':products[:10],'source':source}
        return import_catalog(payload,u)
    @r.get('/customers')
    def customers(q:str='',u=Depends(require('customers'))):
        digits=re.sub(r'[^0-9]','',q) if re.fullmatch(r'[0-9.\- ]+',q) else ''
        with connection() as c: return [dict(x) for x in c.execute('SELECT * FROM customers WHERE name LIKE ? OR phone LIKE ? OR cpf=? ORDER BY name LIMIT 100',('%'+q+'%','%'+q+'%',digits or None))]
    def check_customer(c,d,exclude=0):
        if len(d.name.strip())<2: fail('Informe o nome do cliente',422)
        if d.email.strip() and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',d.email.strip()): fail('E-mail inválido',422)
        if d.cpf and c.execute('SELECT 1 FROM customers WHERE cpf=? AND id<>?',(d.cpf,exclude)).fetchone(): fail('CPF já cadastrado',409)
    @r.post('/customers')
    def create(d:Customer,u=Depends(require('customers'))):
        with connection(True) as c:
            check_customer(c,d)
            rid=c.execute('INSERT INTO customers(name,phone,email,cpf) VALUES (?,?,?,?) RETURNING id',(d.name.strip(),d.phone.strip(),d.email.strip(),d.cpf)).fetchone()[0]
            audit(c,u['id'],'customer_created',{'id':rid}); return {'id':rid}
    @r.get('/checkout/customers')
    def checkout_customers(q:str,u=Depends(require('sell'))):
        q=q.strip()
        if not 2<=len(q)<=200: fail('Digite pelo menos dois caracteres',422)
        digits=re.sub(r'[^0-9]','',q) if re.fullmatch(r'[0-9.\- ]+',q) else ''
        needle=q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        with connection() as c:
            return [dict(x) for x in c.execute("SELECT id,name,substr(phone,-4) AS phone_end FROM customers WHERE name LIKE ? ESCAPE '\\' OR cpf=? OR phone=? ORDER BY name LIMIT 30",('%'+needle+'%',digits or None,q))]
    @r.post('/checkout/customers')
    def checkout_create(d:Customer,u=Depends(require('sell'))):
        return create(d,u)
    @r.put('/customers/{cid}')
    def update_customer(cid:int,d:Customer,u=Depends(require('customers'))):
        with connection(True) as c:
            check_customer(c,d,cid)
            if not c.execute('UPDATE customers SET name=?,phone=?,email=?,cpf=? WHERE id=?',(d.name.strip(),d.phone.strip(),d.email.strip(),d.cpf,cid)).rowcount: fail('Cliente não encontrado',404)
            audit(c,u['id'],'customer_updated',{'id':cid}); return {'id':cid}
    @r.post('/members/import')
    def dues_import(d:Dues,u=Depends(require('members_admin'))):
        with connection(True) as c:
            for x in d.dues:
                old=c.execute('SELECT * FROM member_dues WHERE id=? OR (member_ref=? AND period=?)',(x.id,x.member_ref,x.period)).fetchone()
                if old and dict(old)!=x.model_dump(): fail('Mensalidade já existe com dados diferentes; revise na origem')
                if not old: c.execute('INSERT INTO member_dues VALUES (?,?,?,?,?)',(x.id,x.member_ref,x.member_name,x.period,x.amount))
            audit(c,u['id'],'dues_import',{'count':len(d.dues)})
        return {'imported':len(d.dues)}
    @r.get('/members/dues')
    def dues(q:str='',u=Depends(require('members_receive'))):
        if len(q.strip())<2: return []
        with connection() as c: return [dict(x) for x in c.execute('SELECT d.*,r.id AS receipt_id FROM member_dues d LEFT JOIN dues_receipts r ON d.id=r.due_id WHERE d.member_name LIKE ? OR d.member_ref=? ORDER BY period DESC LIMIT 100',('%'+q+'%',q))]
    @r.post('/members/receive')
    def receive(d:Receipt,u=Depends(require('members_receive'))):
        fp=hashlib.sha256(json.dumps(d.model_dump(),sort_keys=True).encode()).hexdigest()
        with connection(True) as c:
            old=c.execute('SELECT * FROM dues_receipts WHERE id=?',(d.id,)).fetchone()
            if old:
                if old['fingerprint']!=fp or old['user_id']!=u['id']: fail('Identificador já utilizado')
                return dict(old)
            reg=cash.active(c,u['id'])
            if not reg: fail('Abra o caixa')
            cash.require_verified(c,u,reg['id'])
            due=c.execute('SELECT * FROM member_dues WHERE id=?',(d.due_id,)).fetchone()
            if not due: fail('Mensalidade não encontrada',404)
            if c.execute('SELECT 1 FROM dues_receipts WHERE due_id=?',(d.due_id,)).fetchone(): fail('Mensalidade já recebida localmente')
            if due['amount']!=d.payment.amount: fail('Valor não corresponde à mensalidade',422)
            c.execute('INSERT INTO dues_receipts(id,due_id,user_id,register_id,amount,method,installments,fingerprint,mode) VALUES (?,?,?,?,?,?,?,?,?)',(d.id,d.due_id,u['id'],reg['id'],d.payment.amount,d.payment.method,d.payment.installments,fp,mode(c)))
            from .receivables import record_dues
            record_dues(c,d.id)
            audit(c,u['id'],'dues_received',{'id':d.id,'due_id':d.due_id,'amount':d.payment.amount})
            return dict(c.execute('SELECT * FROM dues_receipts WHERE id=?',(d.id,)).fetchone())
    @r.get('/members/receipts')
    def receipts(u=Depends(require('members_admin'))):
        with connection() as c: return [dict(x) for x in c.execute('SELECT r.id,r.due_id,r.amount,r.method,r.installments,r.created,r.mode,d.member_ref,d.period FROM dues_receipts r JOIN member_dues d ON d.id=r.due_id ORDER BY r.created DESC LIMIT 1000')]
    return r
