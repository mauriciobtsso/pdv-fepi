import base64,io
from test_pdv import client,sale
from pdv import db,cash
from docx import Document

def contract(id='contract_demo_12345',quantity=8):
    return dict(id=id,center='Centro Exemplo',cnpj='09.590.068/0001-42',address='Rua Teste 123, Teresina',center_rep='Responsável Centro',center_role='Presidente',fepi_rep='Responsável FEPI',fepi_role='Diretor',items=[dict(sku='DEMO-01',quantity=quantity)])
def product(client):return next(p for p in client.get('/api/products').json() if p['sku']=='DEMO-01')
def test_reserve_return_sale_and_reconcile(client):
    f=contract();cid=f['id'];r=client.post('/api/consignments',json=f);assert r.status_code==200,r.text
    assert r.json()['fepi']==19600 and r.json()['commission']==8400
    assert client.post('/api/consignments',json=f).status_code==200
    assert client.post('/api/consignments',json=contract('contract_demo_54321',13)).status_code==409
    assert (product(client)['stock'],product(client)['reserved'],product(client)['available'])==(20,8,12)
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale(quantity=13)).status_code==409
    assert client.post('/api/sales',json=sale(quantity=12)).status_code==200
    assert product(client)['available']==0
    event=dict(id='consignment_event_123',sku='DEMO-01',quantity=2,kind='sold')
    assert client.post(f'/api/consignments/{cid}/movement',json=event).status_code==409
    assert client.post(f'/api/consignments/{cid}/deliver',json={}).status_code==200
    assert client.post(f'/api/consignments/{cid}/movement',json=event).status_code==200
    assert client.post(f'/api/consignments/{cid}/movement',json=event).status_code==200
    assert (product(client)['stock'],product(client)['reserved'],product(client)['available'])==(6,6,0)
    ret=dict(id='consignment_event_456',sku='DEMO-01',quantity=3,kind='return')
    r=client.post(f'/api/consignments/{cid}/movement',json=ret);assert r.status_code==200,r.text
    assert r.json()['receivable']==4900
    assert (product(client)['stock'],product(client)['reserved'],product(client)['available'])==(6,3,3)
    assert client.post('/api/catalog/import',json={'source':'demo','products':[{'sku':'DEMO-01','name':'Livro','price':3500,'stock':20}]}).status_code==409
    assert client.post(f'/api/consignments/events/{event["id"]}/reconcile',json={'reference':'ERP-001'}).status_code==200
    assert cash.run_audit()==0
    db.initialize();assert product(client)['reserved']==3

def test_contract_document_and_permissions(client):
    f=contract();cid=f['id'];assert client.post('/api/consignments',json=f).status_code==200
    r=client.post(f'/api/consignments/{cid}/contract',json={});assert r.status_code==200,r.text
    data=base64.b64decode(r.json()['content']);d=Document(io.BytesIO(data));text='\n'.join(p.text for p in d.paragraphs)
    assert 'Centro Exemplo' in text and '90 dias' in text and 'R$ 196,00' in text
    assert '9780000000001' in ' '.join(c.text for row in d.tables[0].rows for c in row.cells)
    assert client.post(f'/api/consignments/{cid}/contract',json={}).json()['content']==r.json()['content']
    assert product(client)['stock']==20
    assert client.post('/api/users',json={'username':'operator','password':'Oper9!test','role':'Operador'}).status_code==200
    token=client.post('/api/login',json={'username':'operator','password':'Oper9!test'}).json()['token'];client.headers['Authorization']='Bearer '+token
    assert client.get('/api/consignments').status_code==403
    assert product(client)['available']==12

def test_partial_rounding(client):
    assert client.post('/api/catalog/import',json={'source':'demo','products':[{'sku':'DEMO-01','name':'Livro','price':105,'stock':20}]}).status_code==200
    f=contract(quantity=2);cid=f['id'];assert client.post('/api/consignments',json=f).status_code==200
    client.post(f'/api/consignments/{cid}/deliver',json={})
    for i in range(2):
        r=client.post(f'/api/consignments/{cid}/movement',json={'id':f'consignment_partial_{i}','sku':'DEMO-01','quantity':1,'kind':'sold'});assert r.status_code==200,r.text
    assert r.json()['receivable']==147 and r.json()['fepi']==147
    assert cash.run_audit()==0

def test_marketup_template_keeps_reserved_sku(tmp_path,monkeypatch):
    from pdv import main
    from fastapi.testclient import TestClient
    from openpyxl import Workbook,load_workbook
    monkeypatch.setattr(db,'DB',tmp_path/'real.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'real.sqlite3');monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia')
    with TestClient(main.app) as c:
        token=c.post('/api/login',json={'username':'admin','password':'Test9!admin'}).json()['token'];c.headers['Authorization']='Bearer '+token
        assert c.post('/api/catalog/import',json={'source':'marketup_export','products':[{'sku':'DEMO-01','barcode':'001234','name':'Livro A','price':3500,'stock':5},{'sku':'X','barcode':'001235','name':'Livro B','price':3500,'stock':5}]}).status_code==200
        assert c.post('/api/consignments',json=contract(quantity=2)).status_code==200
        c.post('/api/customers',json={'name':'Cliente padrão'});c.post('/api/cash/open',json={'amount':0})
        s=sale();s['lines'][0]['sku']='X';assert c.post('/api/sales',json=s).status_code==200
        w=Workbook();ws=w.active;ws.append(['LOCAL DE ESTOQUE','CÓDIGO DE BARRAS','QUANTIDADE – ATUAL','QUANTIDADE – AJUSTE']);ws.append(['Livraria','001234',5,None]);ws.append(['Livraria','001235',5,None]);b=io.BytesIO();w.save(b)
        f={'filename':'modelo.xlsx','content':base64.b64encode(b.getvalue()).decode()};r=c.post('/api/exports/stock-template',json=f);assert r.status_code==200,r.text
        p=r.json();assert p['count']==1 and p['held_unchanged'][0]['sku']=='DEMO-01'
        r=c.post('/api/exports/stock-template',json=f|{'confirm':True,'acknowledge_stock_only':True,'preview_hash':p['preview_hash']});assert r.status_code==200,r.text
        w=load_workbook(io.BytesIO(base64.b64decode(r.json()['content'])));assert w.active['D2'].value is None and w.active['D3'].value==4
