from test_pdv import client,sale
from pdv import db,cash
from pdv.annual import Basis,apply,current,target,verify,round_div
from datetime import date
import json

def basis(**kw):
    return Basis.model_validate(dict(exercise=target(),operating_cents=7022410,excluded={'bank':262971,'card':13991},cmv_cents=2193178,volumes=4320,stock_reference='Estoque de teste',source='DRE teste 2025',source_sha256='a'*64,approval_reference='Ata aprovada teste')|kw)

def test_april_and_no_double_dre(client):
    assert target(date(2027,3,31))==2025 and target(date(2027,4,1))==2026
    with db.connection(True) as c:
        b=basis(); a=apply(c,b);assert a['status']=='applied'
        assert apply(c,b)['status']=='duplicate'
        assert apply(c,basis(source_sha256='b'*64))['status']=='duplicate_values'
        import pytest
        with pytest.raises(ValueError):apply(c,basis(source_sha256='c'*64,volumes=4000))
        assert current(c)['annual_cents']==6745448
        assert round_div(current(c)['annual_cents'],4320)==1561
        assert c.execute('SELECT COUNT(*) FROM annual_basis').fetchone()[0]==1
    assert client.put('/api/profit/config',json={'monthly_cost':100,'monthly_units':2,'period':'double'}).status_code==422

def test_annual_sale_and_reprint(client):
    with db.connection(True) as c:apply(c,basis())
    client.post('/api/cash/open',json={'amount':0})
    payload=sale(quantity=2); assert client.post('/api/sales',json=payload).status_code==200
    p=client.get('/api/profit/sales/'+payload['id']).json()['profit'];assert p['totals']['overhead']==3123
    assert client.post('/api/sales',json=payload).status_code==200
    assert client.get('/api/profit/sales/'+payload['id']).json()['profit']==p
    with db.connection(True) as c:
        assert c.execute('SELECT COUNT(*) FROM overhead_ledger').fetchone()[0]==1
        assert verify(c,payload['id'],p)
        old=current(c)['id'];apply(c,basis(source_sha256='c'*64,volumes=5000,supersedes=old))
        assert verify(c,payload['id'],p)
    assert cash.run_audit()==0

def test_receivables_and_closing(client):
    from pdv.receivables import defaults
    cfg=defaults();assert client.put('/api/profit/config',json=cfg).status_code==200
    reg=client.post('/api/cash/open',json={'amount':2000}).json();rid=reg['id']
    payload=sale(quantity=3)|{'payments':[{'method':'dinheiro','amount':1000},{'method':'pix','amount':2500},{'method':'debito','amount':1000},{'method':'credito','amount':6000,'installments':3}]}
    assert client.post('/api/sales',json=payload).status_code==200
    assert client.post('/api/sales',json=payload).status_code==200
    assert client.post('/api/cash/close',json={'amount':3000}).status_code==200
    r=client.get(f'/api/profit/receivables/{rid}').json();s=r['summary']
    assert s['cash_expected']==3000 and s['cash_counted']==3000
    assert s['bank_due_known']==2475 and s['bank_future_known']==6775
    assert len([x for x in r['rows'] if x['method']=='credito:3'])==3
    assert sum(x['gross'] for x in r['rows'])==10500
    assert client.get(f'/api/profit/receivables/{rid}').json()==r
    client.post('/api/users',json={'username':'operador','password':'Oper9!test','role':'Operador'})
    token=client.post('/api/login',json={'username':'operador','password':'Oper9!test'}).json()['token']
    assert client.get(f'/api/profit/receivables/{rid}',headers={'Authorization':'Bearer '+token}).status_code==403

def test_seed_real_and_pdf():
    from pathlib import Path
    from pdv.annual import categories
    b=Basis.model_validate_json((Path(__file__).parents[1]/'pdv/data/dre_2025.json').read_text());assert b.amount==6745448 and b.volumes==4320
    assert categories()['9788583530077'].lower().startswith('livro')
