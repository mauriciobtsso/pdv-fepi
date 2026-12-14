import base64,sqlite3,sys
from pathlib import Path
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'distribution'))
import updates,recover_admin
from test_pdv import client,sale
from pdv import db

major, minor, patch = updates.version_tuple(updates.VERSION)
NEXT_RELEASE = f"{major}.{minor}.{patch+1}"

@pytest.fixture
def channel(tmp_path):
    base=tmp_path/'local';folder=tmp_path/'drive';folder.mkdir();base.mkdir()
    key=Ed25519PrivateKey.generate();pem=tmp_path/'public.pem'
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    updates.configure(base,folder,pem,True)
    return base,folder,key

def publish(folder,key,version=NEXT_RELEASE,contents=b'test-package',name=None):
    name=name or f'PDV_FEPI_{version}_arm64.dmg'
    path=folder/name;path.write_bytes(contents)
    data={'schema':1,'version':version,'platform':'mac-arm64','file':name,'size':len(contents),'sha256':updates.digest(path)}
    envelope={'release':data,'signature':base64.b64encode(key.sign(updates.canonical(data))).decode()}
    updates.atomic_json(folder/'release-mac-arm64.json',envelope)
    return envelope,path

def test_stage_signed(channel):
    base,folder,key=channel;envelope,path=publish(folder,key)
    r=updates.stage(base,'mac-arm64');assert r['state']=='ready'
    item=updates.staged(base,'mac-arm64');assert item[0]==envelope['release'] and item[1].read_bytes()==path.read_bytes()
    assert updates.stage(base,'mac-arm64')['state']=='ready'
    assert updates.staged(base,'mac-arm64',NEXT_RELEASE) is None

def test_reject_unsigned_and_tampered(channel):
    base,folder,key=channel;env,path=publish(folder,key)
    env['signature']='invalid';updates.atomic_json(folder/'release-mac-arm64.json',env)
    with pytest.raises(ValueError,match='Assinatura'):updates.stage(base,'mac-arm64')
    env,path=publish(folder,key);path.write_bytes(b'x'*len(b'test-package'))
    with pytest.raises(ValueError,match='Hash'):updates.stage(base,'mac-arm64')
    assert updates.staged(base,'mac-arm64') is None

def test_no_replay_or_renumber(channel):
    base,folder,key=channel;publish(folder,key,NEXT_RELEASE);updates.stage(base,'mac-arm64')
    publish(folder,key,'0.13.0');assert updates.stage(base,'mac-arm64')['version']==NEXT_RELEASE
    publish(folder,key,NEXT_RELEASE,b'different')
    with pytest.raises(ValueError,match='mesma versão'):updates.stage(base,'mac-arm64')
    assert updates.staged(base,'mac-arm64')[0]['version']==NEXT_RELEASE

def test_no_path_traversal_or_wrong_platform(channel):
    base,folder,key=channel;env,_=publish(folder,key)
    env['release']['file']='../PDV_FEPI_0.13.0_arm64.dmg';env['signature']=base64.b64encode(key.sign(updates.canonical(env['release']))).decode();updates.atomic_json(folder/'release-mac-arm64.json',env)
    with pytest.raises(ValueError,match='Nome'):updates.stage(base,'mac-arm64')
    with pytest.raises(ValueError,match='Plataforma'):updates.verify_manifest(env,updates.config(base)['public_key'],'windows-x64')

def test_update_blocked_with_open_register_and_backup(channel,monkeypatch):
    base,folder,key=channel;publish(folder,key);updates.stage(base,'mac-arm64')
    monkeypatch.setattr(updates,'platform_id',lambda:'mac-arm64')
    database=base/'pdv-marketup.sqlite3'
    with sqlite3.connect(database) as c:c.execute('CREATE TABLE registers(id INTEGER,closed TEXT)');c.execute('INSERT INTO registers VALUES (1,NULL)')
    with pytest.raises(ValueError,match='caixa aberto'):updates.next_application(base)
    with sqlite3.connect(database) as c:c.execute("UPDATE registers SET closed='yes'")
    calls=[]
    monkeypatch.setattr(updates,'prepare_native',lambda *a:Path('/tmp/test-exe'))
    monkeypatch.setattr(updates,'smoke',lambda *a:calls.append(a))
    assert updates.next_application(base)==Path('/tmp/test-exe') and len(calls)==1
    backups=list((base/'updates'/'backups').glob('*.sqlite3'));assert len(backups)==1
    with sqlite3.connect(backups[0]) as c:assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    with sqlite3.connect(database) as c:c.execute('UPDATE registers SET closed=NULL')
    assert updates.next_application(base)==Path('/tmp/test-exe') and len(calls)==1

def test_offline_recovery_preserves_sale(client):
    client.post('/api/cash/open',json={'amount':0});assert client.post('/api/sales',json=sale()).status_code==200
    assert 'admin' in [r['username'] for r in recover_admin.accounts(db.DB)]
    snap=recover_admin.recover(db.DB,'admin','New9!Pass')
    assert client.get('/api/me').status_code==401
    assert client.post('/api/login',json={'username':'admin','password':'Test9!admin'}).status_code==401
    assert client.post('/api/login',json={'username':'admin','password':'New9!Pass'}).status_code==200
    with sqlite3.connect(snap) as c:assert c.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1
    with db.connection() as c:assert c.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1 and c.execute("SELECT COUNT(*) FROM audit WHERE event='offline_admin_recovery'").fetchone()[0]==1

def test_recovery_rejects_non_admin_or_weak_password(client):
    client.post('/api/users',json={'username':'operator','role':'Operador','password':'Pass9!abc'})
    with pytest.raises(ValueError):recover_admin.recover(db.DB,'operator','New9!Pass')
    with pytest.raises(ValueError):recover_admin.recover(db.DB,'admin','bad')
    assert not (db.DB.parent/'recovery-backups').exists()
