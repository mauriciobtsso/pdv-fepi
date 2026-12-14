"""One-time, explicit initial MarketUP report load. No writes to external ERP."""
import hashlib, json, os
from pathlib import Path
from .stock import record

SCHEMA='''CREATE TABLE IF NOT EXISTS marketup_snapshot(barcode TEXT NOT NULL,location TEXT NOT NULL,name TEXT NOT NULL,quantity INTEGER NOT NULL,price_cents INTEGER NOT NULL,cost_cents INTEGER NOT NULL, PRIMARY KEY(barcode,location));
CREATE TABLE IF NOT EXISTS catalog_holds(sku TEXT PRIMARY KEY REFERENCES products(sku), reason TEXT NOT NULL);'''

def load(c):
    if os.environ.get('PDV_INITIAL_CATALOG')!='1': return
    if c.execute("SELECT 1 FROM settings WHERE key='initial_marketup_snapshot'").fetchone(): return
    if c.execute('SELECT 1 FROM products LIMIT 1').fetchone() or c.execute('SELECT 1 FROM sales LIMIT 1').fetchone():
        raise RuntimeError('Carga inicial exige banco novo sem produtos ou vendas. Não substitua um estoque em operação.')
    if c.execute("SELECT value FROM settings WHERE key='mode'").fetchone()[0]!='contingencia':
        raise RuntimeError('Use banco separado em modo contingencia para o acervo real.')
    path=Path(__file__).parent/'data'/'marketup_snapshot.json'
    if not path.exists():
        raise RuntimeError('Snapshot comercial não está incluído nesta distribuição pública. Importe um arquivo privado localmente antes da carga inicial.')
    raw=path.read_bytes(); doc=json.loads(raw); data=doc['records']; summary=doc['summary']
    if len(data)!=summary['rows'] or sum(p['quantity'] for p in data)!=summary['quantity_net'] or sum(p['sale_total_cents'] for p in data)!=summary['sale_total_cents']:
        raise RuntimeError('Acervo inicial inconsistente')
    for p in data:
        k=p['barcode']; loc=p['location']; qty=p['quantity']; price=p['price_cents']
        c.execute('INSERT INTO marketup_snapshot VALUES (?,?,?,?,?,?)',(k,loc,p['name'],qty,price,p['cost_cents']))
        if loc!='Estoque Padrão':continue
        hold='Saldo negativo no relatório MarketUP' if qty<0 else 'Preço de venda zerado no relatório MarketUP' if price<=0 else None
        c.execute('INSERT INTO products(sku,barcode,name,price,stock,source,active) VALUES (?,?,?,?,?,?,?)',(k,k,p['name'],price,max(0,qty),'marketup_export',int(hold is None)))
        if hold:c.execute('INSERT INTO catalog_holds VALUES (?,?)',(k,hold))
        # On a new database initialize_ledger records baseline after this import.
    summary['snapshot_sha256']=hashlib.sha256(raw).hexdigest()
    c.execute('INSERT INTO settings VALUES (?,?)',('initial_marketup_snapshot',json.dumps(summary,ensure_ascii=False)))
    c.execute("INSERT INTO settings VALUES ('catalog_import',CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value")
    c.execute('INSERT INTO audit(user_id,event,detail) VALUES (NULL,?,?)',('marketup_initial_snapshot',json.dumps(summary,ensure_ascii=False)))
