from test_pdv import client,sale
from pdv import db,main,cash
from fastapi.testclient import TestClient

def test_required_identification(client):
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    data=sale()
    for field in ('customer_id','seller_id'):
        assert client.post('/api/sales',json={k:v for k,v in data.items() if k!=field}).status_code==422
    assert client.post('/api/sales',json=data|{'customer_id':999}).status_code==404
    assert client.post('/api/sales',json=data|{'seller_id':999}).status_code==422
    assert client.post('/api/users',json={'username':'vendedor','password':'Vend9!test','role':'Operador'}).status_code==200
    sellers=client.get('/api/sellers').json(); sid=next(s['id'] for s in sellers if s['username']=='vendedor')
    assert client.get('/api/checkout/customers?q=').status_code==422
    r=client.post('/api/checkout/customers',json={'name':'Cliente sem CPF','phone':'86999990000','email':'teste@example.com'})
    assert r.status_code==200,r.text
    cid=r.json()['id'];rows=client.get('/api/checkout/customers?q=Cliente sem CPF').json();assert rows==[{'id':cid,'name':'Cliente sem CPF','phone_end':'0000'}]
    assert client.post('/api/checkout/customers',json={'name':'  '}).status_code==422
    assert client.post('/api/checkout/customers',json={'name':'Teste','email':'invalido'}).status_code==422
    r=client.post('/api/sales',json=data|{'customer_id':cid,'seller_id':sid});assert r.status_code==200,r.text
    assert r.json()['seller_name']=='vendedor' and r.json()['operator_name']=='admin'
    assert client.post('/api/sales',json=data|{'customer_id':cid,'seller_id':sid}).status_code==200
    assert client.post('/api/sales',json=data|{'customer_id':cid,'seller_id':1}).status_code==409
    row=client.get('/api/sales').json()[0];assert row['seller_name']=='vendedor' and row['customer_name']=='Cliente sem CPF'
    assert cash.run_audit()==0

def test_sales_scoped_customers(client):
    client.post('/api/users',json={'username':'caixa','password':'Oper9!test','role':'Operador'})
    r=client.post('/api/login',json={'username':'caixa','password':'Oper9!test'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.get('/api/customers').status_code==403
    assert client.get('/api/sellers').status_code==200
    r=client.post('/api/checkout/customers',json={'name':'Cliente balcão'});assert r.status_code==200
    assert client.get('/api/checkout/customers?q=Cliente balcão').json()[0]['id']==r.json()['id']
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale()|{'customer_id':r.json()['id']}).status_code==200

def test_initial_real_catalog(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'real.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'real.sqlite3')
    monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia');monkeypatch.setenv('PDV_INITIAL_CATALOG','1')
    with TestClient(main.app) as c:
        token=c.post('/api/login',json={'username':'admin','password':'Test9!admin'}).json()['token'];c.headers['Authorization']='Bearer '+token
        report=c.get('/api/catalog/snapshot').json();assert report['summary']['rows']==1803 and report['summary']['quantity_net']==4707
        assert len(report['consignment'])==8
        products=c.get('/api/products').json();assert len(products)==1795
        assert all(not p['active'] for p in products if p['sku'] in {h['sku'] for h in report['holds']})
        product=next(p for p in products if p['active'] and p['stock']>0 and p['price']>0)
        cid=c.post('/api/customers',json={'name':'Teste de homologação'}).json()['id']
        assert c.post('/api/cash/open',json={'amount':0}).status_code==200
        payload={'id':'test_real_snapshot_sale','customer_id':cid,'seller_id':1,'lines':[{'sku':product['sku'],'quantity':1}],'payments':[{'method':'pix','amount':product['price']}]}
        result=c.post('/api/sales',json=payload);assert result.status_code==200,result.text;assert result.json()['sync']=='pending_manual'
        db.initialize()
        assert next(p for p in c.get('/api/products').json() if p['sku']==product['sku'])['stock']==product['stock']-1
        assert cash.run_audit()==0

def test_seeded_marketup_template(tmp_path,monkeypatch):
    import base64, io, json
    from pathlib import Path
    from openpyxl import Workbook,load_workbook
    monkeypatch.setattr(db,'DB',tmp_path/'real.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'real.sqlite3')
    monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia');monkeypatch.setenv('PDV_INITIAL_CATALOG','1')
    data=json.loads((Path(db.__file__).parent/'data'/'marketup_snapshot.json').read_text())['records']
    with TestClient(main.app) as c:
        token=c.post('/api/login',json={'username':'admin','password':'Test9!admin'}).json()['token'];c.headers['Authorization']='Bearer '+token
        product=next(p for p in c.get('/api/products').json() if p['active'] and p['stock']>0 and p['price']>0)
        cid=c.post('/api/customers',json={'name':'Teste de homologação'}).json()['id']
        c.post('/api/cash/open',json={'amount':0})
        assert c.post('/api/sales',json={'id':'test_template_snapshot_sale','customer_id':cid,'seller_id':1,'lines':[{'sku':product['sku'],'quantity':1}],'payments':[{'method':'pix','amount':product['price']}]}).status_code==200
        w=Workbook();ws=w.active;ws.append(['LOCAL DE ESTOQUE','CÓDIGO DE BARRAS','QUANTIDADE – ATUAL','QUANTIDADE – AJUSTE'])
        for p in data:
            if p['location']=='Estoque Padrão':ws.append([p['location'],p['barcode'],p['quantity'],None])
        def payload():
            b=io.BytesIO();w.save(b);return {'filename':'modelo.xlsx','content':base64.b64encode(b.getvalue()).decode()}
        f=payload();r=c.post('/api/exports/stock-template',json=f);assert r.status_code==200,r.text
        info=r.json();assert info['count']==1 and len(info['held_unchanged'])==4
        r=c.post('/api/exports/stock-template',json=f|{'confirm':True,'acknowledge_stock_only':True,'preview_hash':info['preview_hash']});assert r.status_code==200,r.text
        result=load_workbook(io.BytesIO(base64.b64decode(r.json()['content'])));rows=list(result.active.values);result.close()
        assert all(x[3] is None for x in rows[1:] if x[2]<0)
        assert [x[3] for x in rows[1:] if x[1]==product['barcode']]==[product['stock']-1]
        for row in ws.iter_rows(min_row=2):row[0].value='Consignação'
        assert c.post('/api/exports/stock-template',json=payload()).status_code==422
