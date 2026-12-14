from datetime import date
from test_pdv import client
from test_consignment import contract,product
from pdv import db

def lookup(client):
    r=client.get('/api/products/consignment-locations',params={'sku':'DEMO-01'});assert r.status_code==200,r.text;return r.json()

def test_locations_multiple_centers_and_stock(client):
    one=contract(quantity=8);two=contract('contract_demo_54321',12);two['center']='Centro Dois'
    assert client.post('/api/consignments',json=one).status_code==200
    assert client.post('/api/consignments',json=two).status_code==200
    assert client.post(f'/api/consignments/{one["id"]}/deliver',json={}).status_code==200
    before=product(client)
    result=lookup(client);assert result['reserved']==20 and result['available']==0
    assert len(result['locations'])==2
    a,b=result['locations'];assert a['center']=='Centro Exemplo' and a['quantity']==8 and a['elapsed_days']==0 and a['days_left']==90
    assert b['center']=='Centro Dois' and b['status']=='reserved' and b['delivered_on'] is None and b['due_on'] is None
    assert 'center_rep' not in a and 'cnpj' not in a and 'contact' not in a
    assert product(client)==before
    assert client.post(f'/api/consignments/{one["id"]}/movement',json={'id':'location_test_return_1','sku':'DEMO-01','kind':'return','quantity':8}).status_code==200
    assert len(lookup(client)['locations'])==1 and lookup(client)['available']==8

def test_due_date_and_legacy(client):
    from pdv.consignment import locations
    f=contract(quantity=2);assert client.post('/api/consignments',json=f).status_code==200
    with db.connection(True) as c:
        c.execute('UPDATE consignments SET delivered=?,created=? WHERE id=?',('2026-09-01 12:00:00','2026-09-01 12:00:00',f['id']))
        c.execute('INSERT INTO marketup_snapshot VALUES (?,?,?,?,?,?)',('DEMO-01','Consignação','Livro demo',3,3500,1000))
    assert product(client)['legacy_consignment']==3 and product(client)['available']==18
    with db.connection() as c:
        x=locations(c,'DEMO-01',today=date(2026,11,30));assert x['locations'][0]['status']=='due_today' and x['locations'][0]['elapsed_days']==90
        x=locations(c,'DEMO-01',today=date(2026,12,1));assert x['locations'][0]['status']=='overdue' and x['locations'][0]['days_left']==-1 and x['legacy_consignment']==3
    assert client.get('/api/products/consignment-locations',params={'sku':'nope'}).status_code==404

def test_operator_read_only(client):
    assert client.post('/api/consignments',json=contract()).status_code==200
    assert client.get('/api/products/consignment-locations?sku=DEMO-01',headers={'Authorization':''}).status_code==401
    assert client.post('/api/users',json={'username':'operator','password':'Oper9!test','role':'Operador'}).status_code==200
    token=client.post('/api/login',json={'username':'operator','password':'Oper9!test'}).json()['token'];client.headers['Authorization']='Bearer '+token
    assert lookup(client)['locations'][0]['center']=='Centro Exemplo'
    assert client.get('/api/consignments').status_code==403
    assert client.post('/api/consignments',json=contract('contract_demo_54321',1)).status_code==403
