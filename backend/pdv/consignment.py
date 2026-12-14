"""Consignments reserve inventory; only confirmed sales remove ownership."""
import base64, hashlib, io, json, os, re
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from . import db
from .service import audit, fail
from .stock import record

SCHEMA='''
CREATE TABLE IF NOT EXISTS consignments(id TEXT PRIMARY KEY, data TEXT NOT NULL, fingerprint TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), created TEXT DEFAULT CURRENT_TIMESTAMP, delivered TEXT);
CREATE TABLE IF NOT EXISTS consignment_lines(contract_id TEXT REFERENCES consignments(id), sku TEXT REFERENCES products(sku), name TEXT NOT NULL, barcode TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0), price INTEGER NOT NULL CHECK(price>0), PRIMARY KEY(contract_id,sku));
CREATE TABLE IF NOT EXISTS consignment_events(id TEXT PRIMARY KEY, contract_id TEXT NOT NULL, sku TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('return','sold')), quantity INTEGER NOT NULL CHECK(quantity>0), gross INTEGER NOT NULL CHECK(gross>=0), commission INTEGER NOT NULL CHECK(commission>=0), user_id INTEGER REFERENCES users(id), movement_id INTEGER UNIQUE REFERENCES stock_movements(id), created TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(contract_id,sku) REFERENCES consignment_lines(contract_id,sku));
CREATE TABLE IF NOT EXISTS consignment_reconciliations(event_id TEXT PRIMARY KEY REFERENCES consignment_events(id), reference TEXT NOT NULL, user_id INTEGER REFERENCES users(id), created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TRIGGER IF NOT EXISTS consignment_event_immutable BEFORE UPDATE ON consignment_events BEGIN SELECT RAISE(ABORT,'Evento imutável'); END;
CREATE TRIGGER IF NOT EXISTS consignment_event_no_delete BEFORE DELETE ON consignment_events BEGIN SELECT RAISE(ABORT,'Evento imutável'); END;
CREATE VIEW IF NOT EXISTS consignment_open AS SELECT l.*, l.quantity-COALESCE((SELECT SUM(e.quantity) FROM consignment_events e WHERE e.contract_id=l.contract_id AND e.sku=l.sku),0) AS remaining FROM consignment_lines l;
'''

def reserved(c,sku):
    return c.execute('SELECT COALESCE(SUM(remaining),0) FROM consignment_open WHERE sku=?',(sku,)).fetchone()[0]
def pending(c):
    return bool(c.execute("SELECT 1 FROM consignment_events e LEFT JOIN consignment_reconciliations r ON r.event_id=e.id WHERE e.kind='sold' AND r.event_id IS NULL LIMIT 1").fetchone())
def has_reservations(c):
    return bool(c.execute('SELECT 1 FROM consignment_open WHERE remaining>0 LIMIT 1').fetchone())
def commission(gross): return (gross*30+50)//100

# Historical MarketUP rows are a separate, unverified location snapshot, not a new reservation.
LEGACY_JOIN = "LEFT JOIN marketup_snapshot m ON m.barcode=p.sku AND m.location='Consignação'"

def product_rows(c,include_inactive=False):
    from .catalog_metadata import metadata
    visibility='p.deleted=0' + ('' if include_inactive else ' AND p.active=1')
    sql="""SELECT p.*, k.unit_cost, p.stock AS stock_total, COALESCE(r.reserved,0) AS reserved, MAX(0,p.stock-COALESCE(r.reserved,0)) AS available, MAX(0,COALESCE(m.quantity,0)) AS legacy_consignment FROM products p LEFT JOIN (SELECT sku,SUM(remaining) AS reserved FROM consignment_open GROUP BY sku) r ON p.sku=r.sku LEFT JOIN product_costs k ON k.sku=p.sku """ + LEGACY_JOIN + " WHERE " + visibility + " ORDER BY p.name"
    return [dict(r)|metadata(r["sku"],r["barcode"]) for r in c.execute(sql)]

FEPI_TZ = timezone(timedelta(hours=-3))
TERM_DAYS = 90

def local_day(value):
    stamp=datetime.fromisoformat(value)
    if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(FEPI_TZ).date()

def locations(c,sku,include_inactive=False,today=None):
    p=c.execute('SELECT p.sku,p.name,p.price,p.active,p.stock,MAX(0,COALESCE(m.quantity,0)) AS legacy_consignment FROM products p '+LEGACY_JOIN+' WHERE p.sku=?',(sku,)).fetchone()
    if not p or (not include_inactive and not p['active']): fail('Produto inexistente ou inativo',404)
    today=today or datetime.now(FEPI_TZ).date()
    entries=[]
    for row in c.execute('''SELECT l.remaining, c.id, c.data, c.created, c.delivered FROM consignment_open l JOIN consignments c ON c.id=l.contract_id WHERE l.sku=? AND l.remaining>0 ORDER BY c.delivered IS NULL,c.delivered,c.created,c.id''',(sku,)):
        data=json.loads(row['data']);created=local_day(row['created']);delivered=local_day(row['delivered']) if row['delivered'] else None
        due=delivered+timedelta(days=TERM_DAYS) if delivered else None
        left=(due-today).days if due else None
        entries.append({'contract_id':row['id'],'center':data['center'],'address':data['address'],'quantity':row['remaining'],'reserved_on':created.isoformat(),'delivered_on':delivered.isoformat() if delivered else None,'elapsed_days':max(0,(today-delivered).days) if delivered else None,'reservation_days':max(0,(today-created).days),'due_on':due.isoformat() if due else None,'days_left':left,'status':'reserved' if not delivered else 'overdue' if left<0 else 'due_today' if left==0 else 'active'})
    total=sum(x['quantity'] for x in entries)
    return {'sku':p['sku'],'name':p['name'],'price':p['price'],'reserved':total,'available':max(0,p['stock']-total) if p['active'] else 0,'locations':entries,'legacy_consignment':p['legacy_consignment'],'as_of':today.isoformat(),'term_days':TERM_DAYS}

class Item(BaseModel):
    sku:str=Field(min_length=1,max_length=100)
    quantity:int=Field(gt=0,le=10000)
class Contract(BaseModel):
    id:str=Field(min_length=16,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    center:str=Field(min_length=3,max_length=300)
    cnpj:str=Field(min_length=14,max_length=20)
    address:str=Field(min_length=5,max_length=400)
    center_rep:str=Field(min_length=3,max_length=200)
    center_role:str=Field(min_length=2,max_length=150)
    fepi_rep:str=Field(min_length=3,max_length=200)
    fepi_role:str=Field(min_length=2,max_length=150)
    contact:str=Field(default='',max_length=200)
    items:list[Item]=Field(min_length=1,max_length=200)
    @model_validator(mode='after')
    def validate_data(self):
        n=re.sub(r'\D','',self.cnpj)
        if len(n)!=14 or len(set(n))==1: raise ValueError('CNPJ inválido')
        for i,w in [(12,[5,4,3,2,9,8,7,6,5,4,3,2]),(13,[6,5,4,3,2,9,8,7,6,5,4,3,2])]:
            r=sum(int(a)*b for a,b in zip(n,w))%11
            if int(n[i])!=(0 if r<2 else 11-r): raise ValueError('CNPJ inválido')
        self.cnpj=n
        if len({i.sku for i in self.items})!=len(self.items): raise ValueError('SKU repetido')
        if any(not getattr(self,k).strip() for k in ['center','address','center_rep','center_role','fepi_rep','fepi_role']): raise ValueError('Complete os dados das partes')
        return self
class Movement(BaseModel):
    id:str=Field(min_length=16,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    sku:str
    kind: str=Field(pattern='^(return|sold)$')
    quantity:int=Field(gt=0,le=10000)
class Ref(BaseModel):
    reference:str=Field(min_length=3,max_length=200)

def details(c,cid):
    r=c.execute('SELECT * FROM consignments WHERE id=?',(cid,)).fetchone()
    if not r: fail('Contrato inexistente',404)
    out=dict(r);out['data']=json.loads(out['data']);out.pop('fingerprint')
    out['lines']=[dict(x) for x in c.execute('SELECT * FROM consignment_open WHERE contract_id=? ORDER BY name',(cid,))]
    for l in out['lines']:
        l['gross']=l['quantity']*l['price'];l['commission']=commission(l['gross']);l['fepi']=l['gross']-l['commission']
    out['events']=[dict(x) for x in c.execute('SELECT e.*,r.reference FROM consignment_events e LEFT JOIN consignment_reconciliations r ON r.event_id=e.id WHERE contract_id=? ORDER BY e.created,e.id',(cid,))]
    out['gross']=sum(l['gross'] for l in out['lines']);out['commission']=sum(l['commission'] for l in out['lines']);out['fepi']=out['gross']-out['commission']
    out['mode']=c.execute("SELECT value FROM settings WHERE key='mode'").fetchone()[0]
    out['receivable']=sum(e['gross']-e['commission'] for e in out['events']);out['remaining']=sum(l['remaining'] for l in out['lines']);return out

def inspect(c,flag):
    for r in c.execute('SELECT p.sku,p.stock,COALESCE(SUM(l.remaining),0) AS reserved FROM products p JOIN consignment_open l ON l.sku=p.sku GROUP BY p.sku HAVING reserved>p.stock OR MIN(l.remaining)<0'):
        flag('stock:consignment:'+r['sku'],'Consignação: reserva divergente',dict(r))
    for r in c.execute("SELECT e.*,m.delta,m.sku AS movement_sku FROM consignment_events e LEFT JOIN stock_movements m ON m.id=e.movement_id WHERE (e.kind='sold' AND (m.id IS NULL OR m.delta<>-e.quantity OR m.sku<>e.sku)) OR (e.kind='return' AND (e.movement_id IS NOT NULL OR e.gross<>0 OR e.commission<>0))"):
        flag('stock:consignment:event:'+r['id'],'Consignação: movimentação divergente',dict(r))
    previous={}
    for r in c.execute("SELECT e.*,l.price FROM consignment_events e JOIN consignment_lines l ON l.contract_id=e.contract_id AND l.sku=e.sku WHERE e.kind='sold' ORDER BY e.created,e.id"):
        k=(r['contract_id'],r['sku']);before=previous.get(k,0);gross=r['quantity']*r['price'];previous[k]=before+gross
        if r['gross']!=gross or r['commission']!=commission(before+gross)-commission(before):flag('consignment:money:'+r['id'],'Consignação: valores divergentes',dict(r))

def brl(n):return 'R$ '+f'{n/100:,.2f}'.replace(',','_').replace('.',',').replace('_','.')

def contract_doc(data):
    from docx import Document
    from docx.shared import Pt,Cm,RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d=Document(); sec=d.sections[0];sec.top_margin=sec.bottom_margin=Cm(1.8);sec.left_margin=sec.right_margin=Cm(1.7)
    style=d.styles['Normal'];style.font.name='Arial';style.font.size=Pt(10);style.paragraph_format.space_after=Pt(3);style.paragraph_format.line_spacing=1.0
    for level in ('Heading 1','Heading 2'):
        heading=d.styles[level];heading.font.name='Arial';heading.font.size=Pt(12);heading.font.color.rgb=RGBColor.from_string('28176B');heading.paragraph_format.space_before=Pt(6);heading.paragraph_format.space_after=Pt(3)
    head=sec.header.paragraphs[0];head.text='FEPI  |  Livraria Espírita Ramiro Gama';head.runs[0].font.color.rgb=RGBColor.from_string('28176B')
    foot=sec.footer.paragraphs[0];foot.text='Rua Olavo Bilac, 1394 — Centro — Teresina/PI | CNPJ 09.590.068/0001-42';foot.runs[0].font.size=Pt(8)
    x=data['data'];d.add_heading('Contrato de consignação estimatória de livros',0)
    d.add_paragraph(('DEMONSTRAÇÃO — SEM VALIDADE | ' if data.get('mode')=='demo' else '')+'Referência: '+data['id']+' | Minuta para conferência e assinatura das partes')
    d.add_paragraph(f"FEDERAÇÃO ESPÍRITA PIAUIENSE — FEPI, CNPJ 09.590.068/0001-42, Rua Olavo Bilac, 1394, Centro, Teresina/PI, CEP 64001-280, representada por {x['fepi_rep']} ({x['fepi_role']}), CONSIGNANTE; e {x['center']}, CNPJ {x['cnpj']}, {x['address']}, representada por {x['center_rep']} ({x['center_role']}), CONSIGNATÁRIA, celebram o presente contrato, mediante conferência dos poderes de representação.")
    clauses=[('1ª — Objeto',f"Destinação de {sum(l['quantity'] for l in data['lines'])} unidades comerciais identificadas no Anexo I para exposição e comercialização, condicionada à conferência física e assinatura do termo de entrega. Os exemplares não vendidos permanecem de propriedade da FEPI; cessão, transferência ou doação dependem de autorização escrita."),('2ª — Preços','Aplicam-se os preços de referência e códigos do Anexo I. Promoções, descontos, vendas a prazo e alterações dependem de autorização expressa da FEPI.'),('3ª — Comissão e repasse','Dos valores efetivamente recebidos em vendas autorizadas, 30% cabem ao Centro e 70% à FEPI, com arredondamento da comissão ao centavo por item. Os valores do Anexo I representam venda integral hipotética e não constituem cobrança antecipada.'),('4ª — Guarda e responsabilidades','O Centro manterá guarda adequada e controle por título, edição, quantidades recebidas, vendidas, devolvidas e saldo. Perdas ou danos imputáveis serão apurados pelos preços do Anexo I, ressalvadas as hipóteses legais e mediante comprovação.'),('5ª — Prestação de contas','Até o quinto dia útil de cada mês, apresentar relatório das vendas do mês anterior. Repasse à FEPI até o décimo dia útil do mês seguinte à venda, pelos dados bancários oficialmente fornecidos. A FEPI poderá solicitar conferência mediante comunicação prévia.'),('6ª — Prazo e devolução','Vigência de 90 dias a partir da assinatura do termo de entrega, prorrogável a pedido da FEPI por escrito. Ao encerrar, prestar contas e devolver exemplares não vendidos em até 10 dias corridos, mediante conferência e recibo.'),('7ª — Rescisão','Rescisão por acordo escrito ou descumprimento, com notificação para saneamento em até 10 dias corridos quando cabível. Observar as normas fiscais e contábeis aplicáveis e conferir dados e representação antes da assinatura.'),('8ª — Foro','Foro da Comarca de Teresina/PI, ressalvadas regras legais de competência inderrogável e solução consensual.')]
    for title,body in clauses:d.add_heading(title,2);d.add_paragraph(body)
    d.add_paragraph('Teresina/PI, _____ de ____________________ de ________.')
    for sig in [x['fepi_rep']+' — FEPI',x['center_rep']+' — Centro','Testemunha 1 — CPF: __________________','Testemunha 2 — CPF: __________________']:
        d.add_paragraph('________________________________________\n'+sig)
    d.add_page_break();d.add_heading('Anexo I — Relação de títulos e valores',1)
    table=d.add_table(rows=1,cols=7);table.style='Table Grid';table.autofit=False
    widths=[4.8,3.1,0.9,2,2,2.1,2.1]
    for col,width in zip(table.columns,widths):col.width=Cm(width)
    headers=['Título','ISBN/EAN','Qtd.','Unitário','Total','Centro 30%','FEPI 70%']
    for cell,h,width in zip(table.rows[0].cells,headers,widths):cell.text=h;cell.width=Cm(width)
    trPr=table.rows[0]._tr.get_or_add_trPr();trPr.append(OxmlElement('w:tblHeader'))
    for l in data['lines']:
        for cell,val,width in zip(table.add_row().cells,[l['name'],l['barcode'] or l['sku'],str(l['quantity']),brl(l['price']),brl(l['gross']),brl(l['commission']),brl(l['fepi'])],widths):cell.text=val;cell.width=Cm(width)
    d.add_paragraph(f"Venda integral: {brl(data['gross'])} | Centro: {brl(data['commission'])} | Repasse à FEPI: {brl(data['fepi'])}")
    d.add_paragraph('Valores de referência; obrigação de repasse somente sobre vendas efetivas. Coleções devem ter composição física conferida em anexo complementar, quando aplicável.')
    d.add_heading('Anexo II — Termo de entrega e recebimento',1)
    d.add_paragraph('Local: ______________________ Data: ____/____/________\nUnidades comerciais conferidas: ______ Volumes físicos: ______\nRessalvas: __________________________________________________\nEntrega FEPI: __________________ Recebimento Centro: __________________\nAssinaturas: __________________________________________________')
    d.add_paragraph('Conferir CNPJ, endereço, estatuto, ata de eleição/posse, poderes de representação, ISBN e quantidade física antes da assinatura.')
    out=io.BytesIO();d.save(out);return out.getvalue()

def routes(require):
    r=APIRouter(prefix='/api/consignments')
    @r.get('')
    def listing(u=Depends(require('consignment'))):
        with db.connection() as c:return [details(c,x[0]) for x in c.execute('SELECT id FROM consignments ORDER BY created DESC,id')]
    @r.post('')
    def create(f:Contract,u=Depends(require('consignment'))):
        payload=f.model_dump();finger=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        with db.connection(True) as c:
            old=c.execute('SELECT fingerprint FROM consignments WHERE id=?',(f.id,)).fetchone()
            if old:
                if old[0]!=finger:fail('Identificador já utilizado')
                return details(c,f.id)
            c.execute('INSERT INTO consignments(id,data,fingerprint,user_id) VALUES (?,?,?,?)',(f.id,json.dumps({k:v for k,v in payload.items() if k!='items'},ensure_ascii=False),finger,u['id']))
            for l in f.items:
                p=c.execute('SELECT * FROM products WHERE sku=?',(l.sku,)).fetchone()
                if not p or not p['active'] or p['price']<=0 or c.execute('SELECT 1 FROM catalog_holds WHERE sku=?',(l.sku,)).fetchone():fail('Produto indisponível: '+l.sku)
                ledger=c.execute('SELECT after_qty FROM stock_movements WHERE sku=? ORDER BY id DESC LIMIT 1',(l.sku,)).fetchone()
                if not ledger or ledger[0]!=p['stock'] or p['stock']-reserved(c,l.sku)<l.quantity:fail('Saldo livre insuficiente: '+p['name'])
                c.execute('INSERT INTO consignment_lines VALUES (?,?,?,?,?,?)',(f.id,l.sku,p['name'],p['barcode'] or '',l.quantity,p['price']))
            audit(c,u['id'],'consignment_reserved',{'id':f.id,'items':len(f.items)})
            return details(c,f.id)
    @r.post('/{cid}/deliver')
    def deliver(cid:str,u=Depends(require('consignment'))):
        with db.connection(True) as c:
            d=details(c,cid)
            if not d['delivered']:
                if d['remaining']!=sum(l['quantity'] for l in d['lines']):fail('Reserva alterada; emita novo contrato antes de confirmar entrega')
                c.execute('UPDATE consignments SET delivered=CURRENT_TIMESTAMP WHERE id=?',(cid,));audit(c,u['id'],'consignment_delivered',{'id':cid})
            return details(c,cid)
    @r.post('/{cid}/movement')
    def movement(cid:str,f:Movement,u=Depends(require('consignment'))):
        with db.connection(True) as c:
            d=details(c,cid);old=c.execute('SELECT * FROM consignment_events WHERE id=?',(f.id,)).fetchone()
            if old:
                if (old['contract_id'],old['sku'],old['kind'],old['quantity'])!=(cid,f.sku,f.kind,f.quantity):fail('Identificador já utilizado')
                return d
            l=next((x for x in d['lines'] if x['sku']==f.sku),None)
            if not l or l['remaining']<f.quantity:fail('Quantidade maior que o saldo consignado')
            if f.kind=='sold' and not d['delivered']:fail('Confirme a entrega antes de registrar vendas')
            gross=0;mid=None;retained=0
            if f.kind=='sold':
                p=c.execute('SELECT stock FROM products WHERE sku=?',(f.sku,)).fetchone();ledger=c.execute('SELECT after_qty FROM stock_movements WHERE sku=? ORDER BY id DESC LIMIT 1',(f.sku,)).fetchone()
                if not ledger or ledger[0]!=p[0] or p[0]<reserved(c,f.sku):fail('Estoque divergente')
                c.execute('UPDATE products SET stock=stock-? WHERE sku=?',(f.quantity,f.sku));mid=record(c,f.sku,u['id'],'import',p[0],p[0]-f.quantity);gross=l['price']*f.quantity
                previous=c.execute("SELECT COALESCE(SUM(gross),0) FROM consignment_events WHERE contract_id=? AND sku=? AND kind='sold'",(cid,f.sku)).fetchone()[0];retained=commission(previous+gross)-commission(previous)
            c.execute('INSERT INTO consignment_events(id,contract_id,sku,kind,quantity,gross,commission,user_id,movement_id) VALUES (?,?,?,?,?,?,?,?,?)',(f.id,cid,f.sku,f.kind,f.quantity,gross,retained,u['id'],mid))
            audit(c,u['id'],'consignment_'+f.kind,{'id':cid,'event':f.id,'sku':f.sku,'quantity':f.quantity});return details(c,cid)
    @r.post('/events/{eid}/reconcile')
    def reconcile(eid:str,f:Ref,u=Depends(require('sync'))):
        with db.connection(True) as c:
            if not c.execute("SELECT 1 FROM consignment_events WHERE id=? AND kind='sold'",(eid,)).fetchone():fail('Evento inexistente',404)
            prior=c.execute('SELECT reference FROM consignment_reconciliations WHERE event_id=?',(eid,)).fetchone()
            if prior and prior[0]!=f.reference:fail('Evento já reconciliado')
            if not prior:c.execute('INSERT INTO consignment_reconciliations(event_id,reference,user_id) VALUES (?,?,?)',(eid,f.reference,u['id']));audit(c,u['id'],'consignment_erp_reconciled',{'event':eid,'reference':f.reference})
            return {'ok':True}
    @r.post('/{cid}/contract')
    def export(cid:str,u=Depends(require('consignment'))):
        with db.connection() as c:d=details(c,cid)
        raw=contract_doc(d);name='Consignacao_FEPI_'+cid+'.docx'
        folder=os.environ.get('PDV_DIREX_DIR') if d['mode']!='demo' else None
        config=db.DB.parent/'direx-folder.txt'
        if not folder and d['mode']!='demo' and config.is_file():folder=config.read_text(encoding='utf-8').strip() or None
        root=Path(folder).expanduser() if folder else db.DB.parent/'consignacoes'
        # Configured shared folder must already exist; never silently create a wrong Drive path.
        if folder and not root.is_dir():fail('Pasta DIREX configurada não está acessível',409)
        root.mkdir(parents=True,exist_ok=True);dest=root/name
        if not dest.exists():
            temp=root/(name+'.'+os.urandom(6).hex()+'.tmp');temp.write_bytes(raw)
            try:os.replace(temp,dest)
            finally:temp.unlink(missing_ok=True)
        else:raw=dest.read_bytes()
        return {'filename':name,'content':base64.b64encode(raw).decode(),'drive_folder_configured':bool(folder),'saved':True,'folder':str(root)}
    return r
