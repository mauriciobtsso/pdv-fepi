from test_pdv import client,sale
from pdv import db,presence
from datetime import datetime,timedelta,timezone

def login(c,username='admin',terminal='SEDE-01',device='device_registered_01'):
    return c.post('/api/login',json={'username':username,'password':'Test9!admin' if username=='admin' else 'Oper9!test','terminal_code':terminal,'device_id':device})
def auth(r):return {'Authorization':'Bearer '+r.json()['token']}

def test_presence_duplicate_and_expiry(client):
    assert client.post('/api/terminals',json={'code':'EVENTO-02','name':'Evento 2'}).status_code==200
    r=login(client);assert r.status_code==200,r.text
    h=auth(r)
    assert login(client,device='device_registered_02').status_code==409
    assert login(client,terminal='EVENTO-02').status_code==409
    assert client.post('/api/presence/heartbeat',json={},headers=h).json()['active']==1
    assert client.post('/api/cash/open',json={'amount':0},headers=h).status_code==200
    with db.connection(True) as c:c.execute('UPDATE terminal_presence SET last_seen=last_seen-121')
    # inspect directly because the legacy admin session on the same terminal is allowed after expiry
    s=client.get('/api/presence').json();assert s['active']==0 and s['open_registers']==1 and s['devices'][0]['status']=='offline'
    assert client.post('/api/sales',json=sale(),headers=h).status_code==409
    new=login(client,device='device_registered_02');assert new.status_code==200,new.text
    assert client.get('/api/me',headers=h).status_code==401
    assert client.post('/api/logout',json={},headers=auth(new)).status_code==200
    assert client.get('/api/presence').json()['active']==0
    assert client.get('/api/presence').json()['open_registers']==1

def test_restricted_terminal_and_promotion(client):
    assert client.post('/api/catalog/import',json={'source':'demo','products':[{'sku':'OTHER','name':'Outro livro','price':5000,'stock':5}]}).status_code==200
    assert client.post('/api/terminals',json={'code':'FEIRA-02','name':'Feira','restricted':True,'skus':['DEMO-01'],'discount_bps':500}).status_code==200
    assert client.post('/api/users',json={'username':'operfeira','password':'Oper9!test','role':'Operador'}).status_code==200
    now=datetime.now(timezone.utc)
    base={'code':'PROMO-A','name':'Campanha de livros','terminal_code':'FEIRA-02','skus':['DEMO-01'],'bps':1000,'start':(now-timedelta(days=1)).isoformat(),'end':(now+timedelta(days=1)).isoformat()}
    assert client.post('/api/promotions',json=base).status_code==200
    assert client.post('/api/promotions',json=base|{'code':'PROMO-B','coupon':'FEIRA20','bps':2000}).status_code==200
    assert client.post('/api/promotions',json=base|{'code':'EXPIRADA','bps':9000,'start':(now-timedelta(days=3)).isoformat(),'end':(now-timedelta(days=2)).isoformat()}).status_code==200
    r=login(client,'operfeira','FEIRA-02','device_feira_registered');assert r.status_code==200,r.text
    h=auth(r);assert client.post('/api/terminals',json={'code':'FALSO','name':'Não permitido'},headers=h).status_code==403
    assert client.post('/api/promotions',json=base,headers=h).status_code==403
    assert client.get('/api/presence',headers=h).status_code==403
    rows=client.get('/api/products',headers=h).json();assert [p['sku'] for p in rows]==['DEMO-01']
    assert client.post('/api/cash/open',json={'amount':0},headers=h).status_code==200
    lines=sale()['lines'];q=client.post('/api/promotions/quote',json={'lines':lines,'coupon':'FEIRA20'},headers=h);assert q.status_code==200,q.text
    assert q.json()[0]['discount']==700 and q.json()[0]['rule']=='PROMO-B'
    assert client.post('/api/promotions/quote',json={'lines':lines,'coupon':'INVALIDO'},headers=h).status_code==422
    assert client.post('/api/promotions/quote',json={'lines':[{'sku':'OTHER','quantity':1}]},headers=h).status_code==403
    data=sale('sale_promo_registered_01',discount=700);data['coupon']='FEIRA20';data['seller_id']=client.get('/api/me',headers=h).json()['id']
    assert client.post('/api/sales',json=data,headers=h).status_code==200
    assert client.post('/api/sales',json=data,headers=h).status_code==200
    with db.connection() as c:
        assert c.execute('SELECT coupon_code FROM sales WHERE id=?',(data['id'],)).fetchone()[0]=='FEIRA20'
        assert c.execute('SELECT rule,discount FROM sale_promotions WHERE sale_id=?',(data['id'],)).fetchone()[:]==('PROMO-B',700)
        assert c.execute('SELECT stock FROM products WHERE sku="DEMO-01"').fetchone()[0]==19

def test_promotion_category_and_publisher(client):
    from pdv import promotions
    from pdv.domain import Line
    with db.connection(True) as c:
        product=c.execute('SELECT * FROM products WHERE sku="DEMO-01"').fetchone();m=promotions.metadata(product['sku'],product['barcode'])
        p=promotions.Promotion(code='PUBLISH',name='Editora',publisher=m['publisher'],category=m['category'],bps=1500)
        assert promotions.best(product,3500,2,0,[p])==(1050,'PUBLISH')
        assert promotions.best(product,3500,2,0,[p.model_copy(update={'category':'Categoria incompatível'})])==(0,'')

def test_stale_automatic_discount_requires_requote_even_admin(client):
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    p={'code':'AUTO10','name':'Automática','bps':1000}
    assert client.post('/api/promotions',json=p).status_code==200
    data=sale('sale_stale_promo_0001',discount=350);data['lines'][0]['manual_discount']=0
    assert client.post('/api/promotions/quote',json={'lines':data['lines']}).json()[0]['discount']==350
    assert client.post('/api/promotions',json=p|{'active':False}).status_code==200
    assert client.post('/api/sales',json=data).status_code==422
    with db.connection() as c:assert c.execute('SELECT stock FROM products WHERE sku="DEMO-01"').fetchone()[0]==20
    data['lines'][0]['discount']=0;data['payments'][0]['amount']=3500
    assert client.post('/api/sales',json=data).status_code==200

def test_duplicate_desktop_lock(tmp_path):
    import pytest,sys
    pytest.importorskip('tkinter')
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'distribution'))
    from desktop import acquire_lock
    a=acquire_lock(tmp_path);assert a is not None
    try:assert acquire_lock(tmp_path) is None
    finally:a.close()
    b=acquire_lock(tmp_path);assert b is not None;b.close()

def test_current_desktop_requires_registered_device(client,monkeypatch):
    monkeypatch.setenv('PDV_REQUIRE_DEVICE_ID','1')
    assert client.get('/api/me').status_code==401
    assert client.post('/api/login',json={'username':'admin','password':'Test9!admin'}).status_code==422
    r=login(client);assert r.status_code==200
    assert client.get('/api/presence',headers=auth(r)).json()['active']==1

def test_remote_launcher_requires_https():
    import pytest,sys
    pytest.importorskip('tkinter')
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'distribution'))
    from desktop import validate_remote_url
    assert validate_remote_url('https://pdv.example.org:8443')=='https://pdv.example.org:8443/'
    for invalid in ['http://pdv.example.org','https://user:password@pdv.example.org','https://localhost','https://pdv.example.org/?token=secret','https://pdv.example.org:99999']:
        with pytest.raises(ValueError):validate_remote_url(invalid)

def test_login_conflict_reports_operator_and_takeover(client):
    assert client.post('/api/terminals',json={'code':'FEIRA-09','name':'Feira 9'}).status_code==200
    first=login(client,'admin','FEIRA-09','device_conflict_0001');assert first.status_code==200,first.text
    busy=login(client,'admin','FEIRA-09','device_conflict_0002')
    assert busy.status_code==409
    detail=busy.json()['detail']
    assert detail['code']=='terminal_busy' and detail['username']=='admin'
    assert detail['terminal_code']=='FEIRA-09' and detail['same_device'] is False
    assert 'message' in detail
    # A refused login must not create a new session.
    assert client.get('/api/me',headers=auth(first)).status_code==200
    takeover=client.post('/api/login',json={'username':'admin','password':'Test9!admin','terminal_code':'FEIRA-09','device_id':'device_conflict_0002','takeover':True})
    assert takeover.status_code==200,takeover.text
    assert client.get('/api/me',headers=auth(first)).status_code==401
    assert client.post('/api/presence/heartbeat',json={},headers=auth(takeover)).json()['active']==1
    with db.connection() as c:
        assert c.execute("SELECT count(*) FROM audit WHERE event='terminal_takeover'").fetchone()[0]==1
