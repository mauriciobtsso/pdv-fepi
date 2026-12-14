import os, tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from pdv import db
from pdv import main

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'pdv.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'pdv.sqlite3');monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','demo')
    with TestClient(main.app) as c:
        r=c.post('/api/login',json={'username':'admin','password':'Test9!admin'});assert r.status_code==200
        c.headers['Authorization']='Bearer '+r.json()['token'];assert c.post('/api/customers',json={'name':'Cliente padrão'}).status_code==200;yield c

def sale(id='sale_test_123456789',discount=0,price=3500,quantity=1):
    return {'id':id,'customer_id':1,'seller_id':1,'lines':[{'sku':'DEMO-01','quantity':quantity,'unit_price':price,'discount':discount}],'payments':[{'method':'pix','amount':price*quantity-discount}]}

def test_auth(client):
    assert client.get('/api/products',headers={'Authorization':''}).status_code==401
    assert client.post('/api/sales',json=sale()).status_code==409

def test_sale_idempotent_stock(client):
    assert client.post('/api/cash/open',json={'amount':1000}).status_code==200
    r=client.post('/api/sales',json=sale(discount=500));assert r.status_code==200 and r.json()['total']==3000
    assert client.post('/api/sales',json=sale(discount=500)).status_code==200
    assert client.post('/api/sales',json=sale()).status_code==409
    assert next(p for p in client.get('/api/products').json() if p['sku']=='DEMO-01')['stock']==19
    assert client.post('/api/sales',json=sale('sale_test_987654321',quantity=20)).status_code==409
    assert client.post('/api/cash/close',json={'amount':1000}).json()['difference']==0

def test_permissions(client):
    assert client.post('/api/users',json={'username':'operator','password':'Oper9!test','role':'Operador'}).status_code==200
    r=client.post('/api/login',json={'username':'operator','password':'Oper9!test'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale(discount=100)).status_code==403
    assert client.post('/api/sales',json=sale(price=3400)).status_code==403
    assert client.get('/api/users').status_code==403
    assert client.post('/api/backup',json={}).status_code==403

def test_import_and_backup(client):
    assert client.post('/api/catalog/import',json={'source':'marketup_export','products':[{'sku':'X','name':'X','price':100,'stock':5}]}).status_code==409
    assert client.post('/api/catalog/import',json={'source':'demo','products':[{'sku':'X','name':'X','price':100,'stock':5}]}).status_code==200
    assert client.post('/api/backup',json={}).status_code==200

def test_site_adapter(client,monkeypatch):
    from pdv import site
    class Response:
        status_code=200
        def raise_for_status(self): pass
        def json(self): return {'produtos':[{'codigo_barras':'0001','descricao':'Livro','preco_venda':39.9,'quantidade_estoque':2,'editora':'E'}]}
    with monkeypatch.context() as m:
        m.setattr(site.httpx.Client,'get',lambda *a,**k:Response())
        result=site.lookup('0001')
    assert result[0]['price']==3990 and result[0]['barcode']=='0001'
    monkeypatch.setattr(site,'lookup',lambda q:result)
    r=client.get('/api/site/search?q=0001');assert r.status_code==200 and r.json()==result

def test_contingency(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'c.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'c.sqlite3');monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia')
    with TestClient(main.app) as c:
        r=c.post('/api/login',json={'username':'admin','password':'Test9!admin'});c.headers['Authorization']='Bearer '+r.json()['token']
        data={'source':'marketup_export','products':[{'sku':'DEMO-01','name':'Livro','price':3500,'stock':5}]}
        assert c.post('/api/catalog/import',json=data).status_code==200
        assert c.post('/api/customers',json={'name':'Cliente padrão'}).status_code==200
        c.post('/api/cash/open',json={'amount':0})
        assert c.post('/api/sales',json=sale()).json()['sync']=='pending_manual'
        assert c.post('/api/catalog/import',json=data).status_code==409
        assert c.post('/api/sync/sale_test_123456789/reconcile',json={'external_ref':'ERP-100'}).status_code==200
        assert c.get('/api/status').json()['pending']==0

def test_installments_and_deactivation(client):
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    data=sale();data['payments']=[{'method':'credito','amount':3500,'installments':3}]
    assert client.post('/api/sales',json=data).status_code==200
    assert client.post('/api/sales',json=data).status_code==200
    with db.connection() as c:
        assert c.execute('SELECT installments FROM payments').fetchone()[0]==3
    assert client.put('/api/catalog/DEMO-01/active?active=false').status_code==200
    assert client.post('/api/sales',json=sale('sale_deactivated_123')).status_code==409
    assert client.get('/api/sales').json()[0]['total']==3500
    assert client.put('/api/catalog/DEMO-01/active?active=true').status_code==200
    data=sale('sale_invalid_pay_123');data['payments'][0]['installments']=2
    assert client.post('/api/sales',json=data).status_code==422
    data['payments']=[{'method':'credito','amount':3500,'installments':13}]
    assert client.post('/api/sales',json=data).status_code==422

def test_migration_existing_db(client):
    with db.connection(True) as c:
        c.execute('ALTER TABLE products DROP COLUMN active')
        c.execute('ALTER TABLE payments DROP COLUMN installments')
    db.initialize();db.initialize()
    assert client.get('/api/products').json()[0]['active']==1
    with db.connection() as c:
        assert 'installments' in [r[1] for r in c.execute('PRAGMA table_info(payments)')]


def test_cash_handover_and_movements(client):
    assert client.get('/api/cash/context').json()['previous'] is None
    assert client.post('/api/cash/open',json={'amount':15000}).status_code==200
    data=sale();data['payments']=[{'method':'dinheiro','amount':2000},{'method':'pix','amount':1500}]
    assert client.post('/api/sales',json=data).status_code==200
    move={'id':'movement_test_123456','kind':'withdrawal','amount':5000,'reason':'Depósito no cofre'}
    assert client.post('/api/cash/movements',json=move).status_code==200
    assert client.post('/api/cash/movements',json=move).status_code==200
    assert client.post('/api/cash/movements',json=move|{'amount':6000}).status_code==409
    assert client.post('/api/cash/movements',json=move|{'id':'movement_test_999999','amount':999999}).status_code==409
    assert client.post('/api/cash/movements',json=move|{'id':'movement_test_654321','kind':'reinforcement','amount':3000,'reason':'Troco recebido'}).status_code==200
    r=client.get('/api/cash').json();assert r['expected']==15000 and r['cash_sales']==2000 and r['withdrawals']==5000 and r['reinforcements']==3000
    assert client.post('/api/cash/close',json={'amount':14900}).status_code==422
    assert client.post('/api/cash/close',json={'amount':14900,'reason':'Falta de uma moeda'}).json()['difference']==-100
    assert client.post('/api/users',json={'username':'nextoperator','password':'Oper9!test','role':'Operador'}).status_code==200
    token=client.headers['Authorization'];r=client.post('/api/login',json={'username':'nextoperator','password':'Oper9!test'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.get('/api/cash/context').json()['previous']['counted']==14900
    assert client.post('/api/cash/open',json={'amount':14000}).status_code==422
    assert client.post('/api/cash/open',json={'amount':14000,'reason':'Diferença física a verificar'}).status_code==200
    assert client.get('/api/cash/audit').status_code==403
    assert client.get('/api/cash/history').status_code==403
    client.headers['Authorization']=token
    assert client.post('/api/cash/open',json={'amount':14900}).status_code==409
    assert client.get('/api/cash/context').json()['other_operator']=='nextoperator'
    from pdv.cash import run_audit
    assert run_audit()==2
    assert run_audit()==2
    findings=client.get('/api/cash/audit').json();assert findings['count']==2
    assert {x['category'] for x in findings['findings']}=={'Diferença na abertura','Diferença no fechamento'}
    history=client.get('/api/cash/history').json();assert len(history['movements'])==2 and len(history['registers'])==2
    with db.connection() as c:
        assert c.execute("SELECT COUNT(*) FROM audit WHERE event='automatic_cash_audit'").fetchone()[0]==2


def test_recount_required_after_login(client):
    assert client.post('/api/cash/open',json={'amount':10000}).status_code==200
    assert client.post('/api/logout').status_code==200
    r=client.post('/api/login',json={'username':'admin','password':'Test9!admin'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.post('/api/sales',json=sale()).status_code==409
    assert client.post('/api/cash/close',json={'amount':10000}).status_code==409
    assert client.post('/api/cash/recount',json={'amount':9900}).status_code==422
    assert client.post('/api/cash/recount',json={'amount':9900,'reason':'Diferença na retomada'}).json()['difference']==-100
    assert client.post('/api/sales',json=sale()).status_code==200
    assert client.get('/api/cash').json()['expected']==10000
    from pdv.cash import run_audit
    assert run_audit()==1


def test_audit_detects_bad_sale(client):
    from pdv.cash import run_audit
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale()).status_code==200
    with db.connection(True) as c: c.execute('UPDATE payments SET amount=amount+1')
    assert run_audit()==2
    assert {r['category'] for r in client.get('/api/cash/audit').json()['findings']}=={'Venda com valores inconsistentes','Resultado gerencial: divergência de custo, taxa ou valores'}
    with db.connection(True) as c: c.execute('UPDATE payments SET amount=amount-1')
    assert run_audit()==0
    assert client.get('/api/cash/audit').json()['findings'][0]['active']==0


def test_legacy_cash_migration(client):
    # Simulate v0.2 table columns with a completed register and existing sales.
    assert client.post('/api/cash/open',json={'amount':5000}).status_code==200
    assert client.post('/api/sales',json=sale()).status_code==200
    assert client.post('/api/cash/close',json={'amount':5000}).status_code==200
    with db.connection(True) as c:
        for col in ['previous_id','opening_reference','opening_reason','closing_expected','closing_reason']:
            c.execute('ALTER TABLE registers DROP COLUMN '+col)
        c.execute('ALTER TABLE sessions DROP COLUMN verified_register')
    db.initialize();db.initialize()
    assert client.get('/api/cash/context').json()['previous']['counted']==5000
    assert client.post('/api/cash/open',json={'amount':5000}).status_code==200
    assert len(client.get('/api/sales').json())==1


def test_stock_ledger_and_guard(client):
    from pdv.cash import run_audit
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    data=sale(quantity=2)
    assert client.post('/api/sales',json=data).status_code==200
    assert client.post('/api/sales',json=data).status_code==200
    rows=client.get('/api/stock/history?sku=DEMO-01').json()
    assert len(rows)==2 and rows[0]['delta']==-2 and rows[0]['before_qty']==20 and rows[0]['after_qty']==18
    assert rows[0]['sale_id']==data['id'] and rows[0]['username']=='admin'
    assert run_audit()==0
    with db.connection(True) as c: c.execute("UPDATE products SET stock=17 WHERE sku='DEMO-01'")
    assert run_audit()==1
    status=client.get('/api/cash/audit').json()
    assert status['stock_count']==1 and status['findings'][0]['category']=='Estoque: saldo local divergente'
    assert client.post('/api/sales',json=sale('sale_test_stock_123')).status_code==409
    with db.connection(True) as c: c.execute("UPDATE products SET stock=18 WHERE sku='DEMO-01'")
    assert run_audit()==0
    assert client.get('/api/cash/audit').json()['findings'][0]['active']==0


def test_stock_import_and_atomic_failure(client):
    from pdv.cash import run_audit
    data={'source':'demo','products':[{'sku':'DEMO-01','name':'Livro','price':3500,'stock':30},{'sku':'X','name':'Novo','price':500,'stock':7}]}
    assert client.post('/api/catalog/import',json=data).status_code==200
    assert client.get('/api/stock/history?sku=DEMO-01').json()[0]['delta']==10
    assert client.get('/api/stock/history?sku=X').json()[0]['before_qty']==0
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    bad=sale();bad['lines'].append({'sku':'X','quantity':8})
    assert client.post('/api/sales',json=bad).status_code==409
    assert len(client.get('/api/stock/history?sku=DEMO-01').json())==2
    assert run_audit()==0
    with pytest.raises(Exception,match='imutável'):
        with db.connection(True) as c: c.execute('DELETE FROM stock_movements')


def test_stock_audit_mismatched_line_and_outbox(client):
    from pdv.cash import run_audit
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale()).status_code==200
    with db.connection(True) as c:
        c.execute('UPDATE lines SET quantity=2,unit_price=1750')
        c.execute('DELETE FROM outbox')
    assert run_audit()==3
    assert {r['category'] for r in client.get('/api/cash/audit').json()['findings']}=={'Estoque: baixa de venda ausente ou incorreta','Venda: fila de reconciliação inconsistente','Resultado gerencial: divergência de custo, taxa ou valores'}


def test_stock_legacy_migration(client):
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale()).status_code==200
    with db.connection(True) as c:
        c.execute('DROP TABLE stock_movements')
        c.execute('ALTER TABLE sales DROP COLUMN stock_audited')
        c.execute("DELETE FROM settings WHERE key='stock_ledger_initialized'")
    db.initialize(); db.initialize()
    from pdv.cash import run_audit
    assert run_audit()==0
    assert client.get('/api/cash/audit').json()['legacy_sales']==1
    rows=client.get('/api/stock/history?sku=DEMO-01').json()
    assert len(rows)==1 and rows[0]['after_qty']==19 and rows[0]['kind']=='baseline'
    assert client.post('/api/sales',json=sale('sale_test_new_after_migration')).status_code==200
    assert run_audit()==0
