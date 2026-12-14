from test_pdv import client,sale
from pdv import db,durability,exports
import zipfile,io,json
from openpyxl import load_workbook
from datetime import datetime,timezone,timedelta
from xml.etree import ElementTree as ET

def test_multi_till(client):
    admin=client.headers['Authorization']
    assert client.post('/api/terminals',json={'code':'FEIRA-01','name':'Feira caixa 1','event':'Feira teste','discount_bps':1000,'mac':'00:11:22:33:44:55'}).status_code==200
    assert client.post('/api/users',json={'username':'feirante','password':'Oper9!test','role':'Operador'}).status_code==200
    a=client.post('/api/cash/open',json={'amount':0});assert a.status_code==200,a.text
    assert client.post('/api/sales',json=sale()).status_code==200
    login=client.post('/api/login',json={'username':'feirante','password':'Oper9!test','terminal_code':'FEIRA-01'});assert login.status_code==200,login.text
    client.headers['Authorization']='Bearer '+login.json()['token']
    b=client.post('/api/cash/open',json={'amount':0});assert b.status_code==200,b.text
    assert b.json()['event_discount_bps']==1000
    d=sale('sale_feira_123456789',discount=350)
    assert client.post('/api/sales',json=d).status_code==200
    assert client.post('/api/sales',json=d).status_code==200
    assert client.post('/api/sales',json=sale('sale_feira_987654321')).status_code==403
    close=client.post('/api/cash/close',json={'amount':0});assert close.status_code==200,close.text
    protection=close.json()['protection'];assert protection['state']=='done',protection
    path=durability.root()/protection['report']
    with zipfile.ZipFile(path) as outer:
        assert json.loads(outer.read('fechamento.json'))['terminal_code']=='FEIRA-01'
        with zipfile.ZipFile(io.BytesIO(outer.read('relatorio-diario.zip'))) as inner:
            manifest=json.loads(inner.read('manifesto.json'));assert manifest['sales_count']==1 and manifest['sales_total_cents']==3150
            wb=load_workbook(io.BytesIO(inner.read('vendas_reconciliacao.xlsx')));assert wb['Vendas'].max_row==2 and 'Fechamento' in wb.sheetnames
            assert b'sale_feira_123456789' in inner.read('vendas_brutas.ofx') and b'sale_test_123456789' not in inner.read('vendas_brutas.ofx')
    client.headers['Authorization']=admin
    assert client.post('/api/cash/close',json={'amount':0}).status_code==200
    day=datetime.now(timezone(timedelta(hours=-3))).date()
    with db.connection() as c:
        _,manifest=exports.weekly(c,day,day);assert manifest['sales_count']==2 and manifest['sales_total_cents']==6650
        assert c.execute('SELECT stock FROM products WHERE sku="DEMO-01"').fetchone()[0]==18
