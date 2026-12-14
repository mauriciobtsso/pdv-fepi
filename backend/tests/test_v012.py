from test_pdv import client,sale
from pdv import db,recovery,durability
from pdv.catalog_metadata import metadata,catalog
import zipfile,io
from openpyxl import load_workbook

def test_recovery_email_once(client,monkeypatch):
    sent=[]
    monkeypatch.setattr(recovery,'smtp_config',lambda:('smtp.test','sender','secret','sender'))
    monkeypatch.setattr(recovery,'send_email',lambda email,token:sent.append((email,token)))
    assert client.put('/api/recovery/contacts/1',json={'email':'user@example.org','admin_password':'wrong'}).status_code==403
    assert client.put('/api/recovery/contacts/1',json={'email':'user@example.org','admin_password':'Test9!admin'}).status_code==200
    assert client.post('/api/recovery/request',json={'username':'admin'}).status_code==200
    assert len(sent)==1 and sent[0][0]=='user@example.org'
    token=sent[0][1]
    with db.connection() as c:assert c.execute('SELECT digest FROM recovery_tokens').fetchone()[0]!=token
    assert client.post('/api/recovery/reset',json={'username':'admin','code':token,'password':'New9!pass'}).status_code==200
    assert client.post('/api/recovery/reset',json={'username':'admin','code':token,'password':'New9!pass'}).status_code==400
    assert client.get('/api/me').status_code==401
    assert client.post('/api/login',json={'username':'admin','password':'New9!pass'}).status_code==200

def test_recovery_generic_and_expiry(client,monkeypatch):
    sent=[];monkeypatch.setattr(recovery,'smtp_config',lambda:True);monkeypatch.setattr(recovery,'send_email',lambda e,t:sent.append(t))
    client.put('/api/recovery/contacts/1',json={'email':'user@example.org','admin_password':'Test9!admin'})
    a=client.post('/api/recovery/request',json={'username':'unknown'}).json();b=client.post('/api/recovery/request',json={'username':'admin'}).json();assert a==b and len(sent)==1
    with db.connection(True) as c:c.execute('UPDATE recovery_tokens SET expires=0')
    assert client.post('/api/recovery/reset',json={'username':'admin','code':sent[0],'password':'New9!pass'}).status_code==400

def test_product_metadata(client):
    assert metadata('DEMO-01','DEMO-01')['publisher']=='Editora demonstrativa'
    assert metadata('unknown','')['category']=='Sem categoria'
    assert all('publisher' in p and 'category' in p for p in client.get('/api/products').json())

def test_close_separate_formats(client):
    client.post('/api/cash/open',json={'amount':0});client.post('/api/sales',json=sale())
    res=client.post('/api/cash/close',json={'amount':0});assert res.status_code==200,res.text
    r=res.json()['protection'];assert r['state']=='done'
    path=durability.root()/r['report'];files=durability.closing_files(path);assert len(files)==3
    for name,raw in files.items():
        assert (durability.root()/name).read_bytes()==raw
        if name.endswith('.xlsx'):assert load_workbook(io.BytesIO(raw)).sheetnames
        else:assert b'<OFX>' in raw
    durability.process('close',res.json()['register_id']);assert len(list(durability.root().glob('*.ofx')))==1
