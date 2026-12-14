"""MarketUP FEPI exports, validated before any write to the PDV."""
from __future__ import annotations

import base64
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
import re
import unicodedata
from zipfile import BadZipFile as ZipFileError, ZipFile

from fastapi import APIRouter, Depends, HTTPException
from openpyxl.utils.exceptions import InvalidFileException
from xml.etree.ElementTree import ParseError
from openpyxl import load_workbook
from pydantic import BaseModel, Field, model_validator
from typing import Annotated
import xlrd

from .db import connection
from .service import audit, product_history, fail, mode
from .stock import record

URL = 'https://fepi.marketup.com'
HEADERS = ('codigo de barras','tipo de produto','descricao','preco de custo','preco venda varejo')
LOCATIONS = {'estoque padrao':'Estoque Padrão','consignacao':'Consignação'}
MAX_FILE = 5_000_000
PROOF_SCHEMA = """CREATE TABLE IF NOT EXISTS marketup_evidence (
    sale_id TEXT PRIMARY KEY REFERENCES sales(id), order_no TEXT NOT NULL UNIQUE,
    file_hash TEXT NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id), created TEXT DEFAULT CURRENT_TIMESTAMP);"""


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFD',str(value or ''))
                   if not unicodedata.combining(c)).lower().strip()


def text(value):
    if isinstance(value,float) and value.is_integer():
        return str(int(value))
    return str(value).strip() if value is not None else ''


def numeric(value, scale=1):
    val = text(value)
    if ',' in val:
        val = val.replace('.','').replace(',','.')
    number = Decimal(val or '0')*scale
    if not number.is_finite() or abs(number) >= 1_000_000_000 or (scale==1 and number%1):
        fail('Quantidade ou valor não corresponde ao formato do MarketUP.', 422)
    return int(number.quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def binary(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError,TypeError):
        fail('Arquivo inválido. Selecione a exportação original.',422)
    if not 1 <= len(raw) <= MAX_FILE:
        fail('Cada exportação deve ter até 5 MB.',422)
    return raw


def xlsx(raw):
    with ZipFile(BytesIO(raw)) as z:
        members = z.infolist()
        if (len(members)>60 or sum(m.file_size for m in members)>38_000_000
                or any(m.filename.endswith('.bin') or 'externalLinks' in m.filename for m in members)):
            fail('Use o XLSX original, sem macros ou vínculos externos.',422)
    with closing(load_workbook(BytesIO(raw),read_only=True,keep_links=False)) as book:
        stamp = book.properties.created
        if not stamp:
            fail('A planilha está sem data de criação.',422)
        date = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)
        ws = book.active
        if not ws.max_row or not ws.max_column or ws.max_row>30001 or ws.max_column>80:
            fail('A exportação está vazia ou acima do limite de leitura.',422)
        rows=[]
        for row in ws.iter_rows():
            if any(c.data_type=='f' for c in row):
                fail('A planilha contém fórmulas. Use a exportação original.',422)
            values = [c.value for c in row]
            if any(v not in (None,'') for v in values):
                rows.append(values)
    if len(rows)<2:
        fail('A exportação não contém dados.',422)
    return ([normalized(x) for x in rows[0]],rows[1:],date)


def read_catalog(rows):
    catalog = {}
    for r in rows:
        code = text(r[0])
        name = text(r[2])
        active = normalized(r[8])
        if not code or len(code)>100 or code in catalog or not name or len(name)>300 or active not in ('sim','nao'):
            fail('Há código duplicado, produto sem descrição ou status inválido no catálogo.',422)
        price = numeric(r[4],100)
        if price<0:
            fail('Há um preço de varejo negativo.',422)
        catalog[code] = dict(code=code,name=name,price=price,active=active=='sim',book_stock=numeric(r[13]),
                             category=text(r[9]),brand=text(r[14]),cost=numeric(r[3],100))
    return catalog


def read_location(rows, label):
    position = {}
    for r in rows:
        code = text(r[4])
        if normalized(r[1])!=label or not code or code in position or r[9] not in (None,''):
            fail('O depósito está misturado, tem código repetido ou contém um ajuste.',422)
        due = numeric(r[10])
        if due<0:
            fail('Quantidade pendente de entrega inválida.',422)
        position[code] = dict(qty=numeric(r[8]),reserved=due,name=text(r[5]))
    return position


def parse_catalog(files):
    catalog, locations, times = None, {}, []
    try:
        for raw in files:
            header, rows, date = xlsx(raw)
            times.append(date)
            if header[:5]==list(HEADERS) and header[13]=='quantidade em estoque' and catalog is None:
                catalog = read_catalog(rows)
                continue
            if (header[:2]!=['codigo sistema','local de estoque']
                    or header[4:6]!=['codigo de barras','produto']
                    or header[8]!='quantidade - atual' or header[10]!='quantidade - pendente entrega'):
                fail('O formato difere de Produtos ou Exportar Posição Atual.',422)
            label = normalized(rows[0][1])
            if label not in LOCATIONS or label in locations:
                fail('Inclua uma posição de Estoque Padrão e uma de Consignação.',422)
            locations[label] = read_location(rows,label)
        if catalog is None or set(locations)!=set(LOCATIONS):
            fail('Selecione Produtos, Estoque Padrão e Consignação.',422)
        if max(times)-min(times)>timedelta(hours=1) or max(times)>datetime.now(timezone.utc)+timedelta(minutes=5):
            fail('Exporte os três arquivos na mesma hora e confira o relógio.',422)
        for position in locations.values():
            for key, row in position.items():
                if key not in catalog or normalized(catalog[key]['name'])!=normalized(row['name']):
                    fail('Descrição ou código diverge entre catálogo e depósitos.',422)
        for code, item in catalog.items():
            main = locations['estoque padrao'].get(code,{'qty':0,'reserved':0})
            alternate = locations['consignacao'].get(code,{'qty':0})
            if item['book_stock']!=main['qty']+alternate['qty']:
                fail('Saldos do catálogo e dos depósitos divergem. Reexporte os três arquivos.',422)
            item.update(raw_stock=main['qty'],due=main['reserved'],consigned=alternate['qty'])
            item['available'] = max(0,main['qty']-main['reserved'])
            reasons = []
            if item['price']==0:
                reasons.append('Preço zerado')
            if main['qty']<0 or main['qty']<main['reserved']:
                reasons.append('Saldo abaixo das entregas pendentes')
            item['hold'] = ' / '.join(reasons)
    except HTTPException:
        raise
    except (OSError,ValueError,KeyError,IndexError,InvalidOperation,TypeError,ZipFileError,InvalidFileException,ParseError):
        fail('Não foi possível ler os três XLSX originais do MarketUP.',422)
    digest = sha256(''.join(sorted(sha256(x).hexdigest() for x in files)).encode()).hexdigest()
    return catalog,min(times),digest


def latest_activity(c):
    latest_outbox = c.execute("SELECT max(updated) FROM outbox WHERE status='manual_confirmed'").fetchone()[0] or ''
    latest_snapshot = c.execute("SELECT value FROM settings WHERE key='marketup_batch_date'").fetchone()
    return max(latest_outbox,latest_snapshot[0] if latest_snapshot else '')


def fingerprint(c, digest):
    latest_move = c.execute('SELECT coalesce(max(id),0) FROM stock_movements').fetchone()[0]
    return sha256(f'{digest}:{latest_activity(c)}:{latest_move}'.encode()).hexdigest()


class Lot(BaseModel):
    files: list[Annotated[str,Field(max_length=6_666_672)]] = Field(default_factory=list,max_length=3)
    drive_ids: list[Annotated[str,Field(max_length=180)]] = Field(default_factory=list,max_length=3)
    preview_id: str = Field(default='',max_length=64)
    confirmed: bool = False

    @model_validator(mode='after')
    def choose_source(self):
        if (len(self.files),len(self.drive_ids)) not in ((3,0),(0,3)):
            raise ValueError('Selecione uma fonte com os três XLSX.')
        return self


class Evidence(BaseModel):
    file: str = Field(max_length=6_666_672)
    order: str = Field(min_length=1,max_length=30)
    checked: bool = False


def apply_lot(lot, user):
    from .drive_delivery import DriveIssue, import_catalog_files
    try:
        raw_files = [binary(x) for x in lot.files] if lot.files else import_catalog_files(lot.drive_ids)
    except DriveIssue as issue:
        fail(str(issue),422)
    items,date,digest = parse_catalog(raw_files)
    stamp = date.strftime('%Y-%m-%d %H:%M:%S')
    with connection(bool(lot.preview_id)) as c:
        previous = {p['sku']:p for p in c.execute("SELECT sku,price,stock,active FROM products WHERE source='marketup_export'")}
        pending = c.execute("SELECT count(*) FROM outbox WHERE status='pending_manual'").fetchone()[0]
        from .consignment import has_reservations, pending as pending_consignment
        consignments = bool(has_reservations(c) or pending_consignment(c))
        checks = dict(preview_id=fingerprint(c,digest), rows=len(items), date=date.isoformat(),
                      new=len(items.keys()-previous.keys()), missing=len(previous.keys()-items.keys()),
                      blocked=sum(bool(p['hold']) for p in items.values()),
                      available=sum(p['available'] for p in items.values() if p['active'] and not p['hold']),
                      due=sum(p['due'] for p in items.values()), consigned=sum(p['consigned'] for p in items.values()),
                      pending=pending, consignments=consignments,
                      changed=sum(p['price']!=previous[k]['price'] for k,p in items.items() if k in previous))
        if not lot.preview_id:
            return checks
        if mode(c)!='contingencia' or not lot.confirmed or lot.preview_id!=checks['preview_id']:
            fail('Confirme a origem FEPI ou refaça a prévia do lote.')
        if pending or consignments:
            fail('Concilie as vendas e as consignações abertas antes de substituir o saldo.')
        if stamp<=latest_activity(c):
            fail('Exporte os arquivos depois da última atualização ou baixa confirmada.')
        collisions = {r[0] for r in c.execute("SELECT sku FROM products WHERE source<>'marketup_export'")} & items.keys()
        if collisions:
            fail('Há códigos usados fora do catálogo MarketUP. Revise antes do lote.')
        if c.execute("SELECT 1 FROM settings WHERE key='catalog_import' LIMIT 1").fetchone() and checks['new']:
            novos=sorted(items.keys()-previous.keys())
            fail('A atualização encontrou códigos novos. O lote foi bloqueado: '+', '.join(novos[:20]))
        for code in previous.keys()-items.keys():
            c.execute("UPDATE products SET active=0,stock=0 WHERE sku=?",(code,))
            record(c,code,user['id'],'import',previous[code]['stock'],0)
        c.execute("UPDATE products SET active=0 WHERE source='marketup_export'")
        c.execute('DELETE FROM marketup_snapshot')
        for code,p in items.items():
            c.execute("""INSERT INTO products(sku,barcode,name,price,stock,source,active) VALUES(?,?,?,?,?,'marketup_export',?)
                ON CONFLICT(sku) DO UPDATE SET name=excluded.name,price=excluded.price,stock=excluded.stock,active=excluded.active""",
                      (code,code,p['name'],p['price'],p['available'],int(p['active'] and not p['hold'])))
            old = previous.get(code)
            record(c,code,user['id'],'import',old['stock'] if old else 0,p['available'])
            product_history(c,user['id'],code,'marketup_update' if old else 'marketup_create',{'before':dict(old) if old else None,'after':{'barcode':code,'name':p['name'],'price':p['price'],'stock':p['available'],'active':int(p['active'] and not p['hold'])}})
            c.execute('DELETE FROM catalog_holds WHERE sku=?',(code,))
            if p['hold']:
                c.execute('INSERT INTO catalog_holds VALUES (?,?)',(code,p['hold']))
            for label,qty in [('Estoque Padrão',p['raw_stock']),('Consignação',p['consigned'])]:
                if label=='Estoque Padrão' or qty:
                    c.execute('INSERT INTO marketup_snapshot VALUES (?,?,?,?,?,?)',
                              (code,label,p['name'],qty,p['price'],p['cost']))
        c.execute("INSERT INTO settings VALUES ('marketup_batch_date',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(stamp,))
        c.execute("INSERT INTO settings VALUES ('catalog_import',CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        audit(c,user['id'],'marketup_catalog_export',{'hash':digest,'rows':len(items),'date':date.isoformat()})
        return checks|{'applied':True}


def orders(raw):
    """Only the fields required for reconciliation leave this function."""
    if not raw.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
        fail('Carregue o XLS original de Vendas e Pedidos do MarketUP.',422)
    try:
        book = xlrd.open_workbook(file_contents=raw,on_demand=True)
        try:
            sheet = book.sheet_by_index(0)
            header = {normalized(x):i for i,x in enumerate(sheet.row_values(0))}
            columns = [header[k] for k in ('numero','status','status da entrega','status do pagamento','valor total')]
            if sheet.nrows>25001 or sheet.ncols>72:
                fail('Reduza o período do relatório para conciliar.',422)
            rows = {}
            for row_num in range(1,sheet.nrows):
                code,status,delivery,payment,value = (sheet.cell_value(row_num,i) for i in columns)
                order = text(code).lstrip('0')
                if order.isdigit():
                    result = (normalized(status),normalized(delivery),normalized(payment),numeric(value,100))
                    if order in rows and rows[order]!=result:
                        fail('O relatório contém estados ou valores conflitantes para o mesmo pedido.',422)
                    rows[order] = result
            return rows
        finally:
            book.release_resources()
    except HTTPException:
        raise
    except (xlrd.XLRDError,KeyError,TypeError,ValueError,IndexError,InvalidOperation,OverflowError):
        fail('O arquivo não corresponde ao relatório oficial de pedidos.',422)


def evidence(sale, data, user):
    raw = binary(data.file)
    order_no = data.order.strip().lstrip('0')
    if not re.fullmatch(r'[1-9][0-9]{0,17}',order_no) or not data.checked:
        fail('Informe o número e confirme a conferência dos itens do pedido.',422)
    row = orders(raw).get(order_no)
    if not row or row[:3]!=('finalizado','entregue','pago'):
        fail('O pedido precisa constar como finalizado, entregue e pago.',422)
    status, _, _, amount = row
    with connection(True) as c:
        r = c.execute("""SELECT s.total,s.mode,o.status,o.external_ref FROM sales s
                         JOIN outbox o ON o.sale_id=s.id WHERE s.id=?""",(sale,)).fetchone()
        if not r or r['mode']!='contingencia' or r['total']!=amount:
            fail('Venda não localizada ou valor incompatível com a exportação.',422)
        if r['status']!='pending_manual':
            previous = c.execute('SELECT order_no FROM marketup_evidence WHERE sale_id=?',(sale,)).fetchone()
            if previous and previous[0]==order_no:
                return {'ok':True,'number':order_no,'source':'marketup_export'}
            fail('A venda já foi conciliada.')
        if c.execute("""SELECT 1 FROM outbox WHERE
                        ltrim(trim(external_ref),'0')=? OR upper(external_ref)=?""",
                     (order_no,'PEDIDO:'+order_no)).fetchone():
            fail('Este pedido está vinculado a outra venda do PDV.')
        c.execute('INSERT INTO marketup_evidence(sale_id,order_no,file_hash,amount,status,user_id) VALUES (?,?,?,?,?,?)',
                  (sale,order_no,sha256(raw).hexdigest(),amount,status,user['id']))
        c.execute("UPDATE outbox SET status='manual_confirmed',external_ref=?,updated=CURRENT_TIMESTAMP WHERE sale_id=?",
                  ('PEDIDO:'+order_no,sale))
        audit(c,user['id'],'marketup_order_evidence',{'sale':sale,'order':order_no,'amount':amount})
    return {'ok':True,'number':order_no,'source':'marketup_export'}


def routes(require):
    router=APIRouter(prefix='/api/marketup')

    @router.post('/catalog')
    def acquire(lot:Lot,u=Depends(require(('catalog', 'sync')))):
        if lot.preview_id and 'catalog' not in u['permissions']:
            fail('O perfil não pode atualizar o catálogo.',403)
        return apply_lot(lot,u)

    @router.post('/sales/{sale}/evidence')
    def reconcile(sale:str,data:Evidence,u=Depends(require('sync'))):
        return evidence(sale,data,u)

    return router

