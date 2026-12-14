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
