import sqlite3, zipfile, json
from test_pdv import client,sale
from pdv import db,durability,connectivity

def test_sale_backup_once_and_close(client):
    client.post('/api/cash/open',json={'amount':0})
    r=client.post('/api/sales',json=sale());assert r.status_code==200,r.text
    assert r.json()['protection']['state']=='done'
    files=list(durability.root().glob('*.sqlite3'));assert len(files)==1
    with sqlite3.connect(files[0]) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert c.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1
        assert c.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==0
    digest=durability.sha(files[0]);assert client.post('/api/sales',json=sale()).status_code==200
    assert len(list(durability.root().glob('*.sqlite3')))==1 and durability.sha(files[0])==digest
    r=client.post('/api/cash/close',json={'amount':0});assert r.status_code==200,r.text
    p=r.json()['protection'];assert p['state']=='done',p
    with zipfile.ZipFile(durability.root()/p['report']) as z:
        assert z.testzip() is None;assert json.loads(z.read('fechamento.json'))['register_id']==r.json()['register_id']
    assert durability.health()['daily_report_verified']

def test_backup_failure_preserves_sale_and_retry(client,monkeypatch):
    client.post('/api/cash/open',json={'amount':0})
    original=durability.snapshot
    def broken(*a):raise OSError('simulated full disk')
    monkeypatch.setattr(durability,'snapshot',broken)
    r=client.post('/api/sales',json=sale());assert r.status_code==200 and r.json()['protection']['state']=='pending'
    with db.connection() as c:assert c.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1
    monkeypatch.setattr(durability,'snapshot',original);durability.retry()
    assert durability.health()['backup_pending']==0
    assert client.post('/api/sales',json=sale()).status_code==200
    with db.connection() as c:assert c.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1

def test_connectivity_outage_and_recovery(client,monkeypatch,tmp_path):
    monkeypatch.delenv('PDV_CONNECTIVITY_DISABLED',raising=False)
    monkeypatch.setenv('PDV_REPORTS_DRIVE_DIR',str(tmp_path))
    monkeypatch.setenv('PDV_MARKETUP_HOST','fepi.marketup.com')
    with db.connection(True) as c:c.execute("UPDATE settings SET value='contingencia' WHERE key='mode'")
    monkeypatch.setattr(connectivity,'probe',lambda u:{'reachable':False,'responded':False,'http_status':None})
    a=connectivity.check(force=True);assert a['internet'] is False and a['retry_after_seconds']==60 and a['alerts']
    monkeypatch.setattr(connectivity,'probe',lambda u:{'reachable':True,'responded':True,'http_status':200})
    b=connectivity.check(force=True);assert b['recovery_detected'] and b['retry_after_seconds']==3600
    assert b['cloud_sync_confirmed'] is False and b['erp_authenticated'] is False
    assert not connectivity.check()['recovery_detected']

def test_encrypted_copy_idempotent(tmp_path,monkeypatch):
    from cryptography.fernet import Fernet
    key=tmp_path/'key';key.write_bytes(Fernet.generate_key());monkeypatch.setenv('PDV_BACKUP_KEY_FILE',str(key))
    folder=tmp_path/'drive';folder.mkdir();p=tmp_path/'sample.sqlite3';p.write_bytes(b'local private backup')
    assert durability.encrypted_backup_copy(p,durability.sha(p),folder)=='copied_local_cloud_unverified'
    target=folder/(p.name+'.fernet');before=target.read_bytes();assert before!=p.read_bytes()
    assert durability.encrypted_backup_copy(p,durability.sha(p),folder)=='copied_local_cloud_unverified' and target.read_bytes()==before
    assert Fernet(key.read_bytes()).decrypt(before)==p.read_bytes()

def test_receipt_identity_snapshot(client):
    r=client.put('/api/users/1/identity',json={'full_name':'Operador Teste','cpf':'52998224725'});assert r.status_code==200,r.text
    client.post('/api/cash/open',json={'amount':0})
    r=client.post('/api/sales',json=sale());assert r.status_code==200,r.text
    r=r.json();assert r['operator_name']=='Operador Teste' and r['seller_name']=='Operador Teste' and r['seller_cpf_masked']=='***.***.***-25' and r['created']
