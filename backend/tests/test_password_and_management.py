import pytest
from test_pdv import client,sale
from pdv import db
from pdv.passwords import validate_password
from test_annual_receivables import basis
from pdv.annual import apply

@pytest.mark.parametrize('password', ['A1!abc','Abcdefghi1!X','ABCD1!'])
def test_password_accept(password):
    assert validate_password(password)==password

@pytest.mark.parametrize('password',['A1!ab','Abcdefghijk1!','abcdef1!','Abcdef!!','Abcdef12','A1! abc','A1!\nabc'])
def test_password_reject(password):
    with pytest.raises(ValueError):validate_password(password)

def test_password_api_and_legacy_login(client):
    valid={'username':'novo','role':'Operador','password':'A1!abc'}
    assert client.post('/api/users',json=valid).status_code==200
    r=client.post('/api/users',json=valid|{'username':'inv','password':'SecretNoNumber!'})
    assert r.status_code==422 and 'SecretNoNumber!' not in r.text
    uid=next(u['id'] for u in client.get('/api/users').json() if u['username']=='novo')
    assert client.put(f'/api/users/{uid}',json={'role':'Operador','password':'invalid'}).status_code==422
    assert client.put(f'/api/users/{uid}',json={'role':'Operador','password':'Z9#abc'}).status_code==200
    assert client.post('/api/login',json={'username':'novo','password':'Z9#abc'}).status_code==200
    # Migration must not invalidate pre-existing passwords.
    with db.connection(True) as c:c.execute('UPDATE users SET password=? WHERE id=?',(db.hash_password('old-password-over-12'),uid))
    assert client.post('/api/login',json={'username':'novo','password':'old-password-over-12'}).status_code==200

def test_login_throttle(client):
    for i in range(5):assert client.post('/api/login',json={'username':'admin','password':'wrong'}).status_code==401
    assert client.post('/api/login',json={'username':'admin','password':'Test9!admin'}).status_code==429
    with db.connection(True) as c:c.execute('UPDATE login_attempts SET expires=0')
    assert client.post('/api/login',json={'username':'admin','password':'Test9!admin'}).status_code==200

def test_managerial_breakdown(client):
    with db.connection(True) as c:apply(c,basis())
    assert client.put('/api/profit/config',json={'rates':{'pix':{'bps':99,'fixed':0,'cap':140,'status':'estimated'}}}).status_code==200
    assert client.put('/api/profit/products/DEMO-01',json={'unit_cost':1000,'origin':'purchase','reference':'NF teste'}).status_code==200
    client.post('/api/cash/open',json={'amount':0})
    payload=sale(quantity=2,discount=500)
    assert client.post('/api/sales',json=payload).status_code==200
    p=client.get('/api/profit/sales/'+payload['id']).json()['profit'];r=p['items'][0]
    assert r['unit_cost']==1000 and r['cost']==2000 and r['discount']==500
    assert r['fee']==64 and r['overhead']==3123 and r['result']==1313
    assert p['payments'][0]['cap']==140 and p['payments'][0]['rate_status']=='estimated'
    assert p['config']['annual_basis']['volumes']==4320 and p['config']['annual_basis']['annual_cents']==6745448
    assert client.post('/api/sales',json=payload).status_code==200
    assert client.get('/api/profit/sales/'+payload['id']).json()['profit']==p


def test_financial_redundancy(client):
    from pdv.profit import verify_financial
    from copy import deepcopy
    with db.connection(True) as c:apply(c,basis())
    client.put('/api/profit/config',json={'rates':{'pix':{'bps':99,'fixed':0,'cap':140,'status':'estimated'}}})
    client.put('/api/profit/products/DEMO-01',json={'unit_cost':1000,'origin':'purchase','reference':'NF teste'})
    client.post('/api/cash/open',json={'amount':0})
    payload=sale(quantity=2);assert client.post('/api/sales',json=payload).status_code==200
    p=client.get('/api/profit/sales/'+payload['id']).json()['profit']
    with db.connection() as c:
        assert verify_financial(c,payload['id'],p)
        for field in ['cost','fee','discount','result','price_variation']:
            changed=deepcopy(p);changed['items'][0][field]+=1
            assert not verify_financial(c,payload['id'],changed)
