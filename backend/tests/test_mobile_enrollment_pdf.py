import io
from test_pdv import client,sale
from pdv import db, main, connectivity
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from pypdf import PdfReader

def test_enrollment_is_single_use_and_operator_only(client):
    assert client.post('/api/terminals',json={'code':'FEIRA-M1','name':'Feira mobile','mobile_only':True}).status_code==200
    r=client.post('/api/enrollment/invite',json={'terminal_code':'FEIRA-M1'});assert r.status_code==200,r.text
    data={'code':r.json()['code'],'username':'voluntario','full_name':'Operador Teste','cpf':'52998224725','password':'Test9!Ab'}
    public={'Authorization':''}
    assert client.post('/api/enrollment/register',json=data|{'role':'Administrador'},headers=public).status_code==422
    assert client.post('/api/enrollment/register',json=data,headers=public).status_code==200
    assert client.post('/api/enrollment/register',json=data|{'username':'outro'},headers=public).status_code==403
    assert client.post('/api/login',json={'username':'voluntario','password':'Test9!Ab','terminal_code':'SEDE-01'}).status_code==403
    r=client.post('/api/login',json={'username':'voluntario','password':'Test9!Ab','terminal_code':'FEIRA-M1'});assert r.status_code==200,r.text
    client.headers['Authorization']='Bearer '+r.json()['token']
    me=client.get('/api/me').json();assert me['mobile'] and set(me['permissions'])=={'sell','cash'}
    assert client.get('/api/users').status_code==403
    assert client.post('/api/enrollment/invite',json={'terminal_code':'FEIRA-M1'}).status_code==403
    assert client.get('/api/recovery/contacts').status_code==403

def test_receipt_pdf_persisted_and_protected(client):
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    assert client.post('/api/sales',json=sale(discount=500)).status_code==200
    r=client.get('/api/sales/'+sale()['id']+'/receipt.pdf');assert r.status_code==200,r.text[:500]
    assert r.headers['content-type']=='application/pdf' and r.headers['cache-control']=='no-store'
    text='\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert 'R$ 30,00' in text and 'R$ 5,00' in text and '09.590.068/0001-42' in text and 'DEMONSTRAÇÃO' in text
    assert client.get('/api/sales/'+sale()['id']+'/receipt.pdf',headers={'Authorization':''}).status_code==401
    assert client.post('/api/users',json={'username':'other','password':'Test9!Ab','role':'Operador'}).status_code==200
    r=client.post('/api/login',json={'username':'other','password':'Test9!Ab'});client.headers['Authorization']='Bearer '+r.json()['token']
    assert client.get('/api/sales/'+sale()['id']+'/receipt.pdf').status_code==404

def test_mobile_offline_blocks_new_sales_but_preserves_replay(tmp_path,monkeypatch):
    path=tmp_path/'db.sqlite3';folder=tmp_path/'drive';folder.mkdir();key=tmp_path/'key';key.write_bytes(Fernet.generate_key())
    monkeypatch.setattr(db,'DB',path);monkeypatch.setattr(main,'DB',path)
    monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia');monkeypatch.setenv('PDV_CONNECTIVITY_DISABLED','1');monkeypatch.setenv('PDV_REPORTS_DRIVE_DIR',str(folder));monkeypatch.setenv('PDV_BACKUP_KEY_FILE',str(key))
    reachable=False
    monkeypatch.setattr(connectivity,'probe',lambda url:{'reachable':reachable,'responded':reachable,'http_status':200 if reachable else None})
    with TestClient(main.app,headers={'User-Agent':'Android Mobile'}) as c:
        r=c.post('/api/login',json={'username':'admin','password':'Test9!admin'});assert r.status_code==200;c.headers['Authorization']='Bearer '+r.json()['token']
        assert c.post('/api/customers',json={'name':'Cliente teste'}).status_code==200
        assert c.post('/api/catalog/import',json={'source':'marketup_export','products':[{'sku':'TEST-M','name':'Livro de teste','price':3500,'stock':2}]}).status_code==200
        assert c.post('/api/cash/open',json={'amount':0}).status_code==200
        d=sale();d['lines'][0]['sku']='TEST-M'
        assert c.post('/api/mobile/preflight',json={}).status_code==503
        assert c.post('/api/sales',json=d).status_code==503
        with db.connection() as x:assert x.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==0 and x.execute("SELECT stock FROM products WHERE sku='TEST-M'").fetchone()[0]==2
        reachable=True
        assert c.post('/api/mobile/preflight',json={}).status_code==200
        result=c.post('/api/sales',json=d);assert result.status_code==200,result.text
        assert result.json()['protection']['backup_drive']=='copied_local_cloud_unverified'
        assert list(folder.glob('*.fernet'))
        reachable=False
        assert c.post('/api/sales',json=d).status_code==200
        assert c.post('/api/sales',json=d|{'id':'sale_test_new_mobile123'}).status_code==503
        with db.connection() as x:assert x.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1 and x.execute("SELECT stock FROM products WHERE sku='TEST-M'").fetchone()[0]==1
