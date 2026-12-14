from test_pdv import client,sale
from pdv import db,main
from fastapi.testclient import TestClient

def test_profit_split_and_snapshot(client):
    assert client.put('/api/profit/config',json={'monthly_cost':10000,'monthly_units':20,'period':'Teste','rates':{'pix':{'bps':100,'fixed':0},'credito:3':{'bps':300,'fixed':10}}}).status_code==200
    assert client.put('/api/profit/products/DEMO-01',json={'unit_cost':1000,'origin':'purchase','reference':'NF teste'}).status_code==200
    assert client.put('/api/profit/products/DEMO-02',json={'unit_cost':0,'origin':'donation','reference':'Termo teste'}).status_code==200
    client.post('/api/cash/open',json={'amount':0})
    payload=sale('profit_test_12345678',discount=500)|{'lines':[{'sku':'DEMO-01','quantity':1,'discount':500},{'sku':'DEMO-02','quantity':1}],'payments':[{'method':'pix','amount':2800},{'method':'credito','amount':3000,'installments':3}]}
    assert client.post('/api/sales',json=payload).status_code==200
    report=client.get('/api/profit/sales/'+payload['id']).json()['profit'];t=report['totals'];assert t['net']==5800 and t['cost']==1000 and t['fee']==128 and t['overhead']==1000 and t['result']==3672
    assert report['complete'];assert sum(x['fee'] for x in report['items'])==128
    assert 'passivo FEPI' in report['items'][1]['origin_label']
    assert client.put('/api/profit/products/DEMO-01',json={'unit_cost':2000,'origin':'purchase','reference':'NF posterior'}).status_code==200
    assert client.get('/api/profit/sales/'+payload['id']).json()['profit']==report
    assert client.post('/api/sales',json=payload).status_code==200
    assert client.get('/api/profit/sales/'+payload['id']).json()['profit']==report

def test_unknown_and_access(client):
    client.post('/api/cash/open',json={'amount':0})
    assert client.post('/api/sales',json=sale()).status_code==200
    p=client.get('/api/profit/sales/'+sale()['id']).json()['profit'];assert not p['complete'] and p['totals']['result'] is None
    assert client.put('/api/profit/products/DEMO-01',json={'unit_cost':1,'origin':'donation','reference':'invalid'}).status_code==422
    client.post('/api/users',json={'username':'caixa','password':'Oper9!test','role':'Operador'})
    r=client.post('/api/login',json={'username':'caixa','password':'Oper9!test'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.get('/api/profit/config').status_code==403
    assert client.get('/api/profit/sales/'+sale()['id']).status_code==403
    assert client.get('/api/profit/products?q=DEMO').status_code==403

def test_boa_nova_migration(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'real.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'real.sqlite3');monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia');monkeypatch.setenv('PDV_INITIAL_CATALOG','1')
    with TestClient(main.app) as c:
        c.headers['Authorization']='Bearer '+c.post('/api/login',json={'username':'admin','password':'Test9!admin'}).json()['token']
        assert c.get('/api/profit/migration').json()['updated']==305
        a=c.get('/api/profit/products?q=9788579430480').json()[0];assert a['fiscal_mills']==42965 and a['unit_cost']==4297
        p=next(x for x in c.get('/api/products').json() if x['sku']==a['sku']);assert p['price']==7886 and p['stock']==4
        c.post('/api/customers',json={'name':'Teste'});c.post('/api/cash/open',json={'amount':0})
        assert c.post('/api/sales',json={'id':'test_fiscal_precision','customer_id':1,'seller_id':1,'lines':[{'sku':a['sku'],'quantity':2}],'payments':[{'method':'pix','amount':15772}]}).status_code==200
        assert c.get('/api/profit/sales/test_fiscal_precision').json()['profit']['totals']['cost']==8593
        db.initialize()
        assert c.get('/api/profit/migration').json()['updated']==305
        assert next(x for x in c.get('/api/products').json() if x['sku']==a['sku'])['stock']==2
