import base64
from test_pdv import client, sale
from pdv import db, cash

def f(text): return {'filename':'catalog.csv','content':base64.b64encode(text.encode()).decode()}

def test_preview_import_and_barcode(client):
    data=f('SKU;Nome;EAN;Preço;Estoque\nL1;Livro;001234;39,90;7\n')|{'mapping':{'sku':'SKU','name':'Nome','barcode':'EAN','price':'Preço','stock':'Estoque'}}
    r=client.post('/api/marketup/import',json=data);assert r.status_code==200,r.text
    assert r.json()['sample'][0]['barcode']=='001234' and r.json()['sample'][0]['price']==3990
    assert not any(p['sku']=='L1' for p in client.get('/api/products').json())
    assert client.post('/api/marketup/import',json=data|{'confirm':True}).status_code==200
    assert next(p for p in client.get('/api/products').json() if p['sku']=='L1')['stock']==7

def test_two_exports(client):
    data=f('SKU;Nome;EAN;Preço\nL1;Livro;001234;39,90\n')|{'mapping':{'sku':'SKU','name':'Nome','barcode':'EAN','price':'Preço','stock_key':'EAN'},'stock_file':f('EAN;Qtd;Local\n001234;8;Livraria\n001234;12;Depósito\n'),'stock_mapping':{'sku':'EAN','stock':'Qtd','location':'Local'},'stock_location':'Livraria'}
    r=client.post('/api/marketup/import',json=data);assert r.status_code==200,r.text;assert r.json()['units']==8
    assert client.post('/api/marketup/import',json=data|{'stock_location':'Inexistente'}).status_code==422

def test_customer_and_sale(client):
    cid=client.post('/api/customers',json={'name':'Cliente de teste'}).json()['id']
    assert client.get('/api/customers?q=teste').json()[0]['id']==cid
    client.post('/api/cash/open',json={'amount':0})
    assert client.post('/api/sales',json=sale()|{'customer_id':cid}).status_code==200
    with db.connection() as c: assert c.execute('SELECT customer_id FROM sales').fetchone()[0]==cid

def test_dues_cash_and_idempotency(client):
    due={'id':'D1','member_ref':'M1','member_name':'Pessoa de teste','period':'2026-12','amount':5000}
    assert client.post('/api/members/import',json={'dues':[due]}).status_code==200
    assert client.post('/api/members/import',json={'dues':[due|{'amount':6000}]}).status_code==409
    pay={'id':'receipt_test_123456','due_id':'D1','payment':{'method':'dinheiro','amount':5000}}
    assert client.post('/api/members/receive',json=pay).status_code==409
    client.post('/api/cash/open',json={'amount':10000})
    assert client.post('/api/members/receive',json=pay).status_code==200
    assert client.post('/api/members/receive',json=pay).status_code==200
    assert client.post('/api/members/receive',json=pay|{'id':'receipt_test_654321'}).status_code==409
    assert client.get('/api/cash').json()['expected']==15000
    assert client.get('/api/products').json()[0]['stock']==20
    assert cash.run_audit()==0
    assert client.post('/api/cash/close',json={'amount':15000}).json()['difference']==0

def test_member_restricted(client):
    client.post('/api/users',json={'username':'operator','password':'Oper9!test','role':'Operador'})
    r=client.post('/api/login',json={'username':'operator','password':'Oper9!test'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.get('/api/members/dues?q=teste').status_code==403
    assert client.get('/api/customers').status_code==403


def test_marketup_xlsx_accepts_trailing_empty_column_and_negative_stock(client):
    from io import BytesIO
    from openpyxl import Workbook
    headers=['Código de Barras','Tipo de Produto','Descrição','Preço de Custo','Preço Venda Varejo','Quantidade em Estoque','']
    wb=Workbook(); ws=wb.active; ws.append(headers); ws.append(['001234','Produto','Livro de teste',10,25,-1,'']); raw=BytesIO(); wb.save(raw)
    import base64
    data={'filename':'Produtos3.xlsx','content':base64.b64encode(raw.getvalue()).decode()}
    assert client.post('/api/marketup/headers',json=data).json()['headers'][-1]=='Quantidade em Estoque'
    mapped=data|{'mapping':{'sku':'Código de Barras','name':'Descrição','barcode':'Código de Barras','price':'Preço Venda Varejo','stock':'Quantidade em Estoque','unit_cost':'Preço de Custo'}}
    preview=client.post('/api/marketup/import',json=mapped);assert preview.status_code==200,preview.text
    assert preview.json()['sample'][0]['stock']==0

def test_manual_catalog_product(client):
    r=client.post('/api/catalog/product',json={'sku':'MANUAL-01','barcode':'001999','name':'Produto manual','price':1250,'stock':3,'unit_cost':500})
    assert r.status_code==200,r.text
    product=next(p for p in client.get('/api/products').json() if p['sku']=='MANUAL-01')
    assert product['price']==1250 and product['stock']==3
    assert client.post('/api/catalog/product',json={'sku':'MANUAL-01','name':'Duplicado','price':1,'stock':0}).status_code==409
