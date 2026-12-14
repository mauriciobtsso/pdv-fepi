import base64,io,zipfile,json
from datetime import datetime,timedelta,date
from xml.etree import ElementTree as ET
from openpyxl import Workbook,load_workbook
from fastapi.testclient import TestClient
from test_pdv import client,sale
from pdv import db,main
from pdv.exports import TZ,automatic_weekly

def decode(r):return base64.b64decode(r.json()['content'])
def test_cpf(client):
    d={'name':'Cliente Teste','cpf':'529.982.247-25'}
    r=client.post('/api/customers',json=d);assert r.status_code==200,r.text
    cid=r.json()['id'];assert client.get('/api/customers?q=52998224725').json()[0]['cpf']=='52998224725'
    assert client.post('/api/customers',json=d).status_code==409
    assert client.post('/api/customers',json=d|{'cpf':'11111111111'}).status_code==422
    assert client.put(f'/api/customers/{cid}',json=d|{'name':'Nome alterado'}).status_code==200

def test_weekly_and_ofx(client):
    today=datetime.now(TZ).date().isoformat();q=f'?start={today}&end={today}'
    client.post('/api/cash/open',json={'amount':0})
    s=sale();s['payments']=[{'method':'dinheiro','amount':1000},{'method':'credito','amount':2500,'installments':3}]
    assert client.post('/api/sales',json=s).status_code==200
    r=client.get('/api/exports/ofx'+q);assert r.status_code==200,r.text
    root=ET.fromstring(decode(r));items=root.findall('.//STMTTRN');assert len(items)==2
    assert {x.findtext('TRNAMT') for x in items}=={'10.00','25.00'}
    root2=ET.fromstring(decode(client.get('/api/exports/ofx'+q)));assert [x.findtext('FITID') for x in items]==[x.findtext('FITID') for x in root2.findall('.//STMTTRN')]
    r=client.get('/api/exports/weekly'+q);assert r.status_code==200,r.text
    with zipfile.ZipFile(io.BytesIO(decode(r))) as z:
        m=json.loads(z.read('manifesto.json'));assert m['sales_total_cents']==3500 and m['units_sold']==1
        assert 'movimentacoes.csv' in z.namelist();w=load_workbook(io.BytesIO(z.read('vendas_reconciliacao.xlsx')));assert w['Itens']['C2'].value=='9780000000001';w.close()
    assert client.get('/api/exports/ofx?start=2026-12-31&end=2026-01-01').status_code==422

def model(current=5):
    w=Workbook();ws=w.active;ws.title='Estoque';ws.append(['Relatório']);ws.append(['LOCAL DE ESTOQUE','CÓDIGO DE BARRAS','QUANTIDADE – ATUAL','QUANTIDADE – AJUSTE','Preço']);ws.append(['Livraria','001234',current,None,35]);b=io.BytesIO();w.save(b);return {'filename':'modelo.xlsx','content':base64.b64encode(b.getvalue()).decode()}

def test_automatic_template(tmp_path,monkeypatch):
    monkeypatch.setattr(db,'DB',tmp_path/'real.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'real.sqlite3');monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia')
    with TestClient(main.app) as c:
        r=c.post('/api/login',json={'username':'admin','password':'Test9!admin'});c.headers['Authorization']='Bearer '+r.json()['token']
        assert c.post('/api/catalog/import',json={'source':'marketup_export','products':[{'sku':'DEMO-01','barcode':'001234','name':'Livro','price':3500,'stock':5}]}).status_code==200
        assert c.post('/api/customers',json={'name':'Cliente padrão'}).status_code==200
        c.post('/api/cash/open',json={'amount':0});assert c.post('/api/sales',json=sale()).status_code==200
        f=model();r=c.post('/api/exports/stock-template',json=f);assert r.status_code==200,r.text
        p=r.json();assert p['header_row']==2 and p['sample'][0]['ajuste']==4
        assert c.post('/api/exports/stock-template',json=f|{'confirm':True}).status_code==409
        r=c.post('/api/exports/stock-template',json=f|{'confirm':True,'acknowledge_stock_only':True,'preview_hash':p['preview_hash']});assert r.status_code==200,r.text
        w=load_workbook(io.BytesIO(decode(r)));assert w.active['D3'].value==4 and w.active['C3'].value==5 and w.active['B3'].value=='001234' and w.active['E3'].value==35;w.close()
        assert c.post('/api/exports/stock-template',json=model(4)).status_code==422
        assert c.get('/api/status').json()['pending']==1
        today=datetime.now(TZ).date().isoformat();rr=c.get(f'/api/exports/pending-sales?start={today}&end={today}');assert rr.status_code==200,rr.text
        w=load_workbook(io.BytesIO(decode(rr)));assert w['Itens pendentes']['D2'].value=='001234' and w['Itens pendentes']['G2'].value==35;w.close()
        assert c.post('/api/sales',json=sale('sale_test_next_123456')).status_code==200
        assert c.post('/api/exports/stock-template',json=f|{'confirm':True,'acknowledge_stock_only':True,'preview_hash':p['preview_hash']}).status_code==409

def test_archive(client):
    client.post('/api/cash/open',json={'amount':0});assert client.post('/api/sales',json=sale()).status_code==200
    today=datetime.now(TZ).date();next_monday=today+timedelta(days=7-today.weekday())
    name=automatic_weekly(next_monday);assert name and automatic_weekly(next_monday) is None
    assert name in client.get('/api/exports/archives').json();assert client.get('/api/exports/archives/'+name).status_code==200


def test_export_rejects_financial_divergence(client):
    client.post('/api/cash/open',json={'amount':0});assert client.post('/api/sales',json=sale()).status_code==200
    with db.connection(True) as c:c.execute('UPDATE payments SET amount=1')
    today=datetime.now(TZ).date().isoformat();q=f'?start={today}&end={today}'
    assert client.get('/api/exports/ofx'+q).status_code==409
    assert client.get('/api/exports/weekly'+q).status_code==409


def test_inbox_auto(tmp_path,monkeypatch):
    import os,time
    from pdv.marketup_auto import scan,status
    monkeypatch.setattr(db,'DB',tmp_path/'real.sqlite3');monkeypatch.setattr(main,'DB',tmp_path/'real.sqlite3');monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia')
    with TestClient(main.app) as c:
        r=c.post('/api/login',json={'username':'admin','password':'Test9!admin'});c.headers['Authorization']='Bearer '+r.json()['token']
        assert c.post('/api/catalog/import',json={'source':'marketup_export','products':[{'sku':'DEMO-01','barcode':'001234','name':'Livro','price':3500,'stock':5}]}).status_code==200
        assert c.post('/api/customers',json={'name':'Cliente padrão'}).status_code==200
        c.post('/api/cash/open',json={'amount':0});assert c.post('/api/sales',json=sale()).status_code==200
        assert scan()['state']=='aguardando_modelo'
        inbox=tmp_path/'marketup'/'entrada';p=inbox/'oficial.xlsx';p.write_bytes(base64.b64decode(model()['content']));os.utime(p,(time.time()-5,time.time()-5))
        r=scan();assert r['state']=='revisao_necessaria',r
        assert r['preview']['count']==1
        path=tmp_path/'marketup'/'revisao'/r['draft'];assert path.exists()
        w=load_workbook(path);assert w.active['D3'].value==4 and w.active['C3'].value==5;w.close()
        assert scan()['draft']==r['draft']
        assert len(list(path.parent.glob('*.xlsx')))==1
        assert c.get('/api/status').json()['pending']==1
        p.write_bytes(base64.b64decode(model(4)['content']));os.utime(p,(time.time()-5,time.time()-5))
        assert scan()['state']=='bloqueado' and 'draft' not in status()
        os.utime(p,(time.time()-90000,time.time()-90000));assert scan()['state']=='modelo_antigo'
        assert c.get('/api/exports/marketup-auto').json()['state']=='modelo_antigo'
