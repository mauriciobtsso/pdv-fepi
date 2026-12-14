"""Strict extraction of the FEPI DRE layout; fail closed on other layouts.
A signed accounting PDF is not by itself proof of deliberative approval.
"""
import hashlib,re,unicodedata,json
from pathlib import Path
from .annual import Basis

def norm(s):return ' '.join(unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().upper().split())
def cents(s):return int(s.replace('.','').replace(',',''))
AMOUNT=re.compile(r'(?<!\d)(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})\s+DB\b')
def parse_pdf(p):
    from pypdf import PdfReader
    if p.stat().st_size>15_000_000:raise ValueError('PDF acima do limite de leitura')
    text='\n'.join(x.extract_text(extraction_mode='layout') for x in PdfReader(p).pages)
    if '09.590.068/0001-42' not in text:raise ValueError('CNPJ FEPI ausente')
    m=re.search(r'01/(\d{4})\s*à\s*12/(\d{4})',text)
    if not m or m[1]!=m[2]:raise ValueError('Exercício anual não identificado')
    section=re.search(r'\(\s*-\s*\)\s*DESPESAS OPERACIONAIS\s*\n(.*?)\n\s*\(\s*-\s*\)\s*DESPESAS FINANCEIRA',text,re.S)
    if not section:raise ValueError('Estrutura da DRE exige conferência manual')
    rows=[];subtotal=None
    for line in section[1].splitlines():
        if not line.strip():continue
        a=list(AMOUNT.finditer(line))
        if len(a) not in (1,2):raise ValueError('Rubrica ambígua: '+line.strip()[:80])
        rows.append((norm(line[:a[0].start()]),cents(a[0][1])))
        if len(a)==2:
            if subtotal is not None:raise ValueError('Subtotal repetido')
            subtotal=cents(a[1][1])
    if subtotal is None or subtotal!=sum(v for _,v in rows):raise ValueError('Total não confere com as rubricas')
    cmv=re.search(r'Custos dos Livros Vendidos\s+([\d.,]+)\s+DB',text,re.I)
    if not cmv:raise ValueError('CMV não identificado')
    # Other financial lines, new payment fee labels, or ambiguous general expenses require review.
    excluded={}
    for name,v in rows:
        if name in ('DESPESAS BANCARIAS','TARIFAS REDCARD'):excluded[name]=excluded.get(name,0)+v
        elif re.search(r'\b(PIX|REDECARD|REDE|CARTAO|TARIFA|ANTECIPACAO)\b',name):raise ValueError('Nova rubrica de pagamento: revisão necessária')
    after=section.end();extra=text[after:text.find('LUCRO CONTABIL OPERACIONAL',after)]
    if AMOUNT.search(extra):raise ValueError('Despesas adicionais fora da base operacional: revisão necessária')
    return {'exercise':int(m[1]),'operating_cents':subtotal,'excluded':excluded,'cmv_cents':cents(cmv[1]),'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'source':p.name+' — DRE, despesas operacionais'}

def approved_pdf(p,approval,c):
    doc=parse_pdf(p)
    if approval.get('source_sha256')!=doc['source_sha256'] or approval.get('exercise')!=doc['exercise']:raise ValueError('Aprovação não corresponde ao PDF/exercício')
    # Snapshot classified book inventory at application, never divide by changing daily stock.
    from .annual import is_book
    volumes=sum(r['stock'] for r in c.execute('SELECT sku,stock FROM products WHERE stock>0') if is_book(c,r['sku']))
    if volumes<=0:raise ValueError('Estoque de livros ainda não classificado')
    return Basis.model_validate(doc|{'volumes':volumes,'stock_reference':f'Estoque padrão local classificado, saldo positivo na data da aplicação; {volumes} livros; exclui consignação e itens não classificados','approval_reference':approval['approval_reference'],'supersedes':approval.get('supersedes')})
