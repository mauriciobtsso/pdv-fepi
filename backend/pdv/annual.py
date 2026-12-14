"""Annual DRE reference: one active revision per exercise; immutable snapshots.
Only approved normalized records in an explicitly configured trusted folder are applied.
"""
import hashlib,json,os
from functools import lru_cache
from datetime import date,datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from pydantic import BaseModel,Field,model_validator
from .db import connection
TZ=ZoneInfo('America/Fortaleza')
SCHEMA='''CREATE TABLE IF NOT EXISTS annual_basis(id TEXT PRIMARY KEY,exercise INTEGER NOT NULL,doc_hash TEXT NOT NULL UNIQUE,payload TEXT NOT NULL,applied TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,supersedes TEXT UNIQUE REFERENCES annual_basis(id));
CREATE TRIGGER IF NOT EXISTS annual_basis_no_update BEFORE UPDATE ON annual_basis BEGIN SELECT RAISE(ABORT,'Base DRE imutável'); END;
CREATE TRIGGER IF NOT EXISTS annual_basis_no_delete BEFORE DELETE ON annual_basis BEGIN SELECT RAISE(ABORT,'Base DRE imutável'); END;
CREATE TABLE IF NOT EXISTS overhead_ledger(sale_id TEXT PRIMARY KEY REFERENCES sales(id),basis_id TEXT NOT NULL REFERENCES annual_basis(id),book_units INTEGER NOT NULL CHECK(book_units>=0),amount INTEGER NOT NULL CHECK(amount>=0));
CREATE TRIGGER IF NOT EXISTS overhead_no_update BEFORE UPDATE ON overhead_ledger BEGIN SELECT RAISE(ABORT,'Rateio imutável'); END;
CREATE TRIGGER IF NOT EXISTS overhead_no_delete BEFORE DELETE ON overhead_ledger BEGIN SELECT RAISE(ABORT,'Rateio imutável'); END;'''
class Basis(BaseModel):
    exercise:int=Field(ge=2000,le=2100)
    operating_cents:int=Field(ge=0,le=100000000000)
    excluded:dict[str,int]=Field(default_factory=dict)
    cmv_cents:int=Field(ge=0)
    volumes:int=Field(gt=0,le=100000000)
    stock_reference:str=Field(min_length=5,max_length=1000)
    source:str=Field(min_length=5,max_length=1000)
    source_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    approval_reference:str=Field(min_length=5,max_length=1000)
    supersedes:str|None=None
    @model_validator(mode='after')
    def valid(self):
        if any(x<0 for x in self.excluded.values()) or sum(self.excluded.values())>self.operating_cents:raise ValueError('Exclusões inválidas')
        return self
    @property
    def amount(self):return self.operating_cents-sum(self.excluded.values())

def today():return datetime.now(TZ).date()
def round_div(n,d):return (2*n+d)//(2*d)
def target(d=None):
    d=d or today();return d.year-1 if d.month>=4 else d.year-2

def current(c,d=None):
    row=c.execute('''SELECT * FROM annual_basis a WHERE exercise<=? AND NOT EXISTS(SELECT 1 FROM annual_basis b WHERE b.supersedes=a.id) ORDER BY exercise DESC LIMIT 1''',(target(d),)).fetchone()
    if not row:return None
    b=json.loads(row['payload']);return b|{'id':row['id'],'annual_cents':b['operating_cents']-sum(b['excluded'].values()),'applied':row['applied']}

def apply(c,b:Basis,user=None,d=None,initial=False):
    from .service import audit
    prior=c.execute('SELECT id FROM annual_basis WHERE doc_hash=?',(b.source_sha256,)).fetchone()
    if prior:return {'status':'duplicate','id':prior[0]}
    if not initial and b.exercise!=target(d):raise ValueError('Apenas o exercício de referência, a partir de abril; DRE futura aguarda abril')
    active=c.execute('SELECT id,payload FROM annual_basis a WHERE exercise=? AND NOT EXISTS(SELECT 1 FROM annual_basis b WHERE b.supersedes=a.id)',(b.exercise,)).fetchone()
    fields=('exercise','operating_cents','excluded','cmv_cents','volumes')
    v=b.model_dump()
    if active:
        old=json.loads(active['payload'])
        if all(old[k]==v[k] for k in fields):return {'status':'duplicate_values','id':active['id']}
        if b.supersedes!=active['id']:raise ValueError('Retificação exige identificar a base anterior; não somar DREs')
    elif b.supersedes is not None:raise ValueError('Base anterior inexistente')
    key=hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    c.execute('INSERT INTO annual_basis(id,exercise,doc_hash,payload,supersedes) VALUES (?,?,?,?,?)',(key,b.exercise,b.source_sha256,json.dumps(v,ensure_ascii=False),b.supersedes))
    audit(c,user,'annual_basis',{'id':key,'exercise':b.exercise,'annual_cents':b.amount,'volumes':b.volumes,'supersedes':b.supersedes,'source':b.source})
    return {'status':'applied','id':key}

def initialize(c):
    if c.execute("SELECT 1 FROM settings WHERE key='initial_marketup_snapshot'").fetchone():
        b=Basis.model_validate_json((Path(__file__).parent/'data/dre_2025.json').read_text())
        apply(c,b,initial=True)

@lru_cache(maxsize=1)
def categories():return json.loads((Path(__file__).parent/'data/book_categories.json').read_text())

def is_book(c,sku):
    r=c.execute('SELECT barcode,source FROM products WHERE sku=?',(sku,)).fetchone()
    if not r:return False
    if r['source']=='demo':return sku.startswith('DEMO-0') and sku!='DEMO-03'
    cat=categories().get(sku,'')
    return cat.lower().startswith('livro')

def scan():
    """Drive for desktop mirrored folder or explicitly selected local inbox.
    PDF discovery is logged; only normalized approved JSON is actionable.
    """
    folder=Path(os.environ.get('PDV_DRE_FOLDER',str(__import__('pdv.db',fromlist=['DB']).DB.parent/'dre'/'entrada'))).expanduser()
    folder.mkdir(parents=True,exist_ok=True)
    status=[]
    for p in sorted(folder.glob('*.json')):
        if p.name.endswith('.aprovacao.json'):continue
        try:
            if p.stat().st_size>100000:raise ValueError('Arquivo demasiado grande')
            b=Basis.model_validate_json(p.read_text(encoding='utf-8'))
            with connection(True) as c:r=apply(c,b)
            status.append({'file':p.name,'status':r['status']})
        except Exception as e:status.append({'file':p.name,'status':'review','detail':str(e)[:300]})
    for p in sorted(folder.glob('*.pdf')):
        try:
            from .dre_pdf import parse_pdf,approved_pdf
            doc=parse_pdf(p); companion=p.with_suffix('.aprovacao.json')
            if not companion.exists():
                status.append({'file':p.name,'status':'Aguardando evidência de aprovação','exercise':doc['exercise'],'operating_cents':doc['operating_cents']});continue
            approval=json.loads(companion.read_text(encoding='utf-8'))
            with connection(True) as c:
                b=approved_pdf(p,approval,c); r=apply(c,b)
            status.append({'file':p.name,'status':r['status']})
        except Exception as e:status.append({'file':p.name,'status':'review','detail':str(e)[:300]})
    with connection(True) as c:
        cur=current(c); doc={'folder':str(folder),'checked':datetime.now(TZ).isoformat(),'target_exercise':target(),'current_exercise':cur['exercise'] if cur else None,'pending':not cur or cur['exercise']!=target(),'files':status}
        c.execute("INSERT INTO settings VALUES ('dre_scan',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(doc,ensure_ascii=False),))
    return doc

def verify(c,sale_id,detail):
    """Independent computation from actual lines, reference, and immutable ledger."""
    cfg=detail['config']; basis=cfg.get('annual_basis'); ledger=c.execute('SELECT * FROM overhead_ledger WHERE sale_id=?',(sale_id,)).fetchone()
    if not basis:return ledger is None
    ref=c.execute('SELECT payload FROM annual_basis WHERE id=?',(basis['id'],)).fetchone()
    if not ref or not ledger or ledger['basis_id']!=basis['id']:return False
    b=Basis.model_validate_json(ref[0]); actual={r['sku']:r['quantity'] for r in c.execute('SELECT sku,quantity FROM lines WHERE sale_id=?',(sale_id,))}
    rows=detail['items']; expected=sum(q for sku,q in actual.items() if is_book(c,sku)); amount=round_div(b.amount*expected,b.volumes)
    # Largest remainder independently recomputed without the allocation helper.
    weights=[actual.get(r['sku'],0) if is_book(c,r['sku']) else 0 for r in rows]
    shares=[amount*w//expected if expected else 0 for w in weights]
    if expected:
        for i in sorted(range(len(weights)),key=lambda i:(-(amount*weights[i]%expected),i))[:amount-sum(shares)]:shares[i]+=1
    return (len(rows)==len(actual) and {r['sku']:r['qty'] for r in rows}==actual and ledger['book_units']==expected and ledger['amount']==amount and detail['totals']['overhead']==amount and [r['overhead'] for r in rows]==shares and all(r['result']==(r['contribution']-r['overhead'] if r['contribution'] is not None else None) for r in rows))

def inspect(c,flag):
    for r in c.execute('''SELECT exercise,COUNT(*) n FROM annual_basis a WHERE NOT EXISTS(SELECT 1 FROM annual_basis b WHERE b.supersedes=a.id) GROUP BY exercise HAVING COUNT(*)>1'''):
        flag('dre:'+str(r['exercise']),'DRE: bases simultâneas no mesmo exercício',dict(r))
    for r in c.execute('SELECT sale_id,detail FROM sale_profit'):
        try:ok=verify(c,r['sale_id'],json.loads(r['detail']))
        except Exception:ok=False
        if not ok:flag('overhead:'+r['sale_id'],'Custeio anual: divergência ou repetição',{'id':r['sale_id']})
    for r in c.execute('SELECT l.sale_id FROM overhead_ledger l LEFT JOIN sale_profit p ON p.sale_id=l.sale_id WHERE p.sale_id IS NULL'):
        flag('overhead:'+r[0],'Custeio anual sem demonstrativo',{'id':r[0]})
