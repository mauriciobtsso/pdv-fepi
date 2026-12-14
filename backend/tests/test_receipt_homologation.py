"""Regression: receipt history, mixed payments and reprints without mutation."""
import io
from pypdf import PdfReader
from test_pdv import client,sale
from pdv import db

def test_receipt_history_mixed_payment_and_reprint(client):
    assert client.put('/api/users/1/identity',json={'full_name':'Pessoa Operadora','cpf':'52998224725'}).status_code==200
    assert client.put('/api/customers/1',json={'name':'Cliente original','cpf':'11144477735','phone':'','email':''}).status_code==200
    assert client.post('/api/cash/open',json={'amount':0}).status_code==200
    payload=sale(discount=501,quantity=2);payload['payments']=[{'method':'pix','amount':1999},{'method':'credito','amount':4500,'installments':3}]
    r=client.post('/api/sales',json=payload);assert r.status_code==200,r.text
    assert client.put('/api/customers/1',json={'name':'Cliente renomeado','cpf':'11144477735','phone':'','email':''}).status_code==200
    before=client.get('/api/sales/'+payload['id']+'/receipt').json();assert before['customer_name']=='Cliente original'
    assert before['seller_name']=='Pessoa Operadora' and before['seller_cpf_masked']=='***.***.***-25'
    assert before['total']==6499 and before['items'][0]['discount']==501
    for _ in range(2):
        resp=client.get('/api/sales/'+payload['id']+'/receipt.pdf');assert resp.status_code==200
        txt=' '.join(' '.join(p.extract_text() for p in PdfReader(io.BytesIO(resp.content)).pages).split())
        for fragment in ['09.590.068/0001-42','Cliente original','Pessoa Operadora','***.***.***-25',payload['id'],'DEMO-01','R$ 35,00','R$ 70,00','R$ 5,01','R$ 64,99','Pix','Cartão de crédito','3x','Lei 8.078/1990','90 dias','30 dias','7 dias','não fiscal']:
            assert fragment in txt,fragment
        assert 'Cliente renomeado' not in txt and 'Custo de aquisição' not in txt and '52998224725' not in txt
    with db.connection() as c:
        assert c.execute('SELECT COUNT(*) FROM sales').fetchone()[0]==1
        assert c.execute("SELECT stock FROM products WHERE sku='DEMO-01'").fetchone()[0]==18
    db.initialize();assert client.get('/api/sales/'+payload['id']+'/receipt').json()['customer_name']=='Cliente original'


def test_long_receipt_page_breaks_and_event():
    from pdv.receipts_pdf import pdf
    data={'mode':'demo','id':'demo_long_receipt_123','created':'2026-12-14 06:00:00','terminal_code':'FEIRA-TESTE','event_name':'Feira de livros','register_id':99,'seller_name':'Vendedor fictício','operator_name':'Operador fictício','customer_name':'Cliente fictício','total':0,'payments':[],'items':[]}
    for i in range(35):
        data['items'].append({'sku':f'ISBN-TESTE-{i:02d}','name':f'Exemplar de demonstração {i:02d} — título longo para testar quebra de texto e paginação','quantity':2,'unit_price':3500,'discount':501})
    data['total']=35*6499;data['payments']=[{'method':'credito','amount':data['total'],'installments':3}]
    doc=PdfReader(io.BytesIO(pdf(data)));assert len(doc.pages)>1
    text=' '.join(' '.join(p.extract_text() for p in doc.pages).split())
    assert 'Feira de livros' in text and '14/12/2026 03:00:00' in text
    assert all(f'ISBN-TESTE-{i:02d}' in text for i in range(35))
    assert 'R$ 2.274,65' in text and '7 dias' in text
