"""Read-only reconciliation exports. Never writes to the ERP."""
import csv, io, json, hashlib, zipfile, base64, re, unicodedata, os, tempfile
from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree as ET
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from .db import connection
from . import db
from .service import audit, fail, mode
from .commerce import FileData, ident, number

TZ=timezone(timedelta(hours=-3))

def window(start:date,end:date):
    if end<start or (end-start).days>366: fail('Período inválido (máximo 367 dias)',422)
    a=datetime.combine(start,datetime.min.time(),TZ).astimezone(timezone.utc)
    b=datetime.combine(end+timedelta(days=1),datetime.min.time(),TZ).astimezone(timezone.utc)
    return a.strftime('%Y-%m-%d %H:%M:%S'),b.strftime('%Y-%m-%d %H:%M:%S')

def rows(c,sql,args=()): return [dict(x) for x in c.execute(sql,args)]
def money(n): return ('-' if n<0 else '')+f'{abs(n)//100}.{abs(n)%100:02d}'
def date_ofx(s): return datetime.fromisoformat(s).strftime('%Y%m%d%H%M%S')+'[0:GMT]'
def check_sales(c,a,b,m):
    bad=c.execute("""SELECT s.id FROM sales s WHERE s.created>=? AND s.created<? AND s.mode=? AND (
      NOT EXISTS(SELECT 1 FROM lines l WHERE l.sale_id=s.id) OR NOT EXISTS(SELECT 1 FROM payments p WHERE p.sale_id=s.id)
      OR s.total<>COALESCE((SELECT SUM(l.quantity*l.unit_price-l.discount) FROM lines l WHERE l.sale_id=s.id),0)
      OR s.total<>COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.sale_id=s.id),0)) LIMIT 1""",(a,b,m)).fetchone()
    if bad:fail('Venda com divergência de itens ou pagamentos: '+bad[0]+'. Revise a auditoria antes de exportar.')

def ofx(c,start,end,register_id=None):
    a,b=window(start,end); m=mode(c)
    payment_seq=db.payment_order('p')
    scope=' AND s.register_id='+str(int(register_id)) if register_id is not None else ''
    check_sales(c,a,b,m)
    account=c.execute("SELECT value FROM settings WHERE key='export_account'").fetchone()[0]+'-'+m
    payments=rows(c,f'''SELECT s.id,s.created,p.method,p.amount,p.installments,{payment_seq} AS seq FROM sales s JOIN payments p ON p.sale_id=s.id WHERE s.created>=? AND s.created<? AND s.mode=?'''+scope+f''' ORDER BY s.created,s.id,{payment_seq}''',(a,b,m))
    balance=c.execute('SELECT COALESCE(SUM(p.amount),0) FROM payments p JOIN sales s ON p.sale_id=s.id WHERE s.created<? AND s.mode=?'+scope,(b,m)).fetchone()[0]
    root=ET.Element('OFX')
    def add(parent,tag,value=None):
        e=ET.SubElement(parent,tag)
        if value is not None:e.text=str(value)
        return e
    sign=add(add(root,'SIGNONMSGSRSV1'),'SONRS');status=add(sign,'STATUS');add(status,'CODE',0);add(status,'SEVERITY','INFO');add(sign,'DTSERVER',datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')+'[0:GMT]');add(sign,'LANGUAGE','POR')
    bank=add(add(root,'BANKMSGSRSV1'),'STMTTRNRS');add(bank,'TRNUID',hashlib.sha256(f'{account}:{start}:{end}:{register_id}'.encode()).hexdigest()[:32]);status=add(bank,'STATUS');add(status,'CODE',0);add(status,'SEVERITY','INFO');stmt=add(bank,'STMTRS');add(stmt,'CURDEF','BRL');acct=add(stmt,'BANKACCTFROM');add(acct,'BANKID','FEPI-PDV');add(acct,'ACCTID',account);add(acct,'ACCTTYPE','CHECKING');lst=add(stmt,'BANKTRANLIST');add(lst,'DTSTART',date_ofx(a));add(lst,'DTEND',date_ofx(b));seq={}
    for p in payments:
        i=seq.get(p['id'],0)+1;seq[p['id']]=i
        t=add(lst,'STMTTRN');add(t,'TRNTYPE','CREDIT');add(t,'DTPOSTED',date_ofx(p['created']));add(t,'TRNAMT',money(p['amount']));add(t,'FITID',hashlib.sha256(f'{account}:{p["id"]}:{i}'.encode()).hexdigest());add(t,'NAME','PDV FEPI - VENDA BRUTA');add(t,'MEMO',f'{p["id"]} | {p["method"]} | {p["installments"]}x | NAO E EXTRATO BANCARIO')
    ledger=add(stmt,'LEDGERBAL');add(ledger,'BALAMT',money(balance));add(ledger,'DTASOF',date_ofx(b))
    return b'<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="203" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n'+ET.tostring(root,encoding='utf-8'),len(payments)

def csv_data(data,fields):
    buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=fields,delimiter=';',extrasaction='ignore');w.writeheader()
    for row in data:
        # Protect spreadsheet users from formula execution.
        w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in row.items()})
    return buf.getvalue().encode('utf-8-sig')

def weekly(c,start,end,register_id=None):
    a,b=window(start,end);m=mode(c)
    payment_seq=db.payment_order('p')
    scope=' AND s.register_id='+str(int(register_id)) if register_id is not None else ''
    check_sales(c,a,b,m)
    sales=rows(c,'''SELECT s.id,s.created,s.user_id,s.register_id,s.customer_id,s.seller_id,s.total,s.mode,s.terminal_code,s.terminal_name,s.event_name,s.coupon_code,s.device_ip,s.terminal_mac,o.status,o.external_ref FROM sales s JOIN outbox o ON s.id=o.sale_id WHERE s.created>=? AND s.created<? AND s.mode=?'''+scope+''' ORDER BY s.created,s.id''',(a,b,m))
    lines=rows(c,'''SELECT l.sale_id,l.sku,p.barcode,l.name,l.quantity,l.unit_price,l.discount,l.quantity*l.unit_price-l.discount AS total,COALESCE(sp.rule,'') AS promotion_rule,COALESCE(sp.discount,0) AS campaign_discount FROM lines l LEFT JOIN sale_promotions sp ON sp.sale_id=l.sale_id AND sp.sku=l.sku JOIN sales s ON s.id=l.sale_id JOIN products p ON p.sku=l.sku WHERE s.created>=? AND s.created<? AND s.mode=?'''+scope+''' ORDER BY l.sale_id,l.sku''',(a,b,m))
    pays=rows(c,f'''SELECT p.sale_id,p.method,p.amount,p.installments FROM payments p JOIN sales s ON s.id=p.sale_id WHERE s.created>=? AND s.created<? AND s.mode=?'''+scope+f''' ORDER BY p.sale_id,{payment_seq}''',(a,b,m))
    stock=rows(c,'''SELECT p.sku,p.barcode,p.name,p.price,p.stock AS stock_now,COALESCE((SELECT SUM(remaining) FROM consignment_open WHERE sku=p.sku),0) AS reserved,MAX(0,p.stock-COALESCE((SELECT SUM(remaining) FROM consignment_open WHERE sku=p.sku),0)) AS available,p.active,COALESCE((SELECT SUM(l.quantity) FROM lines l JOIN sales s ON s.id=l.sale_id WHERE l.sku=p.sku AND s.created>=? AND s.created<? AND s.mode=?'''+scope+'''),0) AS sold_period,COALESCE((SELECT SUM(l.quantity) FROM lines l JOIN outbox o ON o.sale_id=l.sale_id WHERE l.sku=p.sku AND o.status='pending_manual'),0) AS pending_all FROM products p ORDER BY p.sku''',(a,b,m))
    moves=rows(c,'''SELECT id,sku,kind,before_qty,after_qty,delta,sale_id,created FROM stock_movements WHERE created>=? AND created<?'''+(' AND sale_id IN (SELECT id FROM sales WHERE register_id='+str(int(register_id))+')' if register_id is not None else '')+' ORDER BY id',(a,b))
    for p in stock:
        closing=c.execute('SELECT after_qty FROM stock_movements WHERE sku=? AND created<? ORDER BY id DESC LIMIT 1',(p['sku'],b)).fetchone()
        p['stock_at_period_end']=closing[0] if closing else None
    out=io.BytesIO(); manifest={'schema':'fepi.weekly.v1','mode':m,'start':str(start),'end':str(end),'timezone':'UTC-03:00','generated_utc':datetime.now(timezone.utc).isoformat(),'register_id':register_id,'scope':'register' if register_id is not None else 'consolidated','sales_count':len(sales),'sales_total_cents':sum(x['total'] for x in sales),'payment_total_cents':sum(x['amount'] for x in pays),'units_sold':sum(x['quantity'] for x in lines),'stock_is_current_not_period_end':True,'stock_scope':'global; nao somar entre caixas','warning':'Exportação local, não fiscal; não importar baixas e vendas em duplicidade. OFX bruto não é extrato bancário. CPF não exportado. Valores em centavos.'}
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data,fields in [('vendas',sales,'id created user_id register_id customer_id seller_id total mode status external_ref terminal_code terminal_name event_name coupon_code device_ip terminal_mac'),('itens',lines,'sale_id sku barcode name quantity unit_price discount total promotion_rule campaign_discount'),('pagamentos',pays,'sale_id method amount installments'),('estoque',stock,'sku barcode name price stock_now stock_at_period_end reserved available active sold_period pending_all'),('movimentacoes',moves,'id sku kind before_qty after_qty delta sale_id created')]:
            z.writestr(name+'.csv',csv_data(data,fields.split()))
        z.writestr('vendas_pendentes_revisao.xlsx',pending_workbook(c,a,b,register_id));z.writestr('vendas_reconciliacao.xlsx',sales_workbook(sales,lines,pays,stock,dict(c.execute('SELECT * FROM registers WHERE id=?',(register_id,)).fetchone()) if register_id is not None else None));z.writestr('vendas_brutas.ofx',ofx(c,start,end,register_id)[0]);z.writestr('manifesto.json',json.dumps(manifest,ensure_ascii=False,indent=2))
    return out.getvalue(),manifest

def pending_workbook(c,a,b,register_id=None):
    # Human/automation staging format. Does not assert a MarketUP import contract.
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill
    m=mode(c);check_sales(c,a,b,m);payment_seq=db.payment_order('p')
    scope=' AND s.register_id='+str(int(register_id)) if register_id is not None else ''
    w=Workbook();ws=w.active;ws.title='Itens pendentes'
    ws.append(['ID venda PDV','Data UTC','SKU','Código de barras','Produto','Quantidade','Preço unitário (R$)','Desconto do item (R$)','Total item (R$)'])
    for x in c.execute("""SELECT s.id,s.created,l.sku,p.barcode,l.name,l.quantity,l.unit_price,l.discount,l.quantity*l.unit_price-l.discount FROM sales s JOIN outbox o ON o.sale_id=s.id JOIN lines l ON l.sale_id=s.id JOIN products p ON p.sku=l.sku WHERE s.mode=? AND s.created>=? AND s.created<? AND o.status='pending_manual'"""+scope+""" ORDER BY s.created,s.id,l.sku""",(m,a,b)):
        ws.append([*x[:6],*(v/100 for v in x[6:])]);
        for cell in ws[ws.max_row][:5]:cell.data_type='s';cell.number_format='@'
        for cell in ws[ws.max_row][6:]:cell.number_format='0.00'
    pay=w.create_sheet('Pagamentos pendentes');pay.append(['ID venda PDV','Forma de pagamento','Valor (R$)','Parcelas'])
    for x in c.execute(f"""SELECT s.id,p.method,p.amount,p.installments FROM sales s JOIN outbox o ON o.sale_id=s.id JOIN payments p ON p.sale_id=s.id WHERE s.mode=? AND s.created>=? AND s.created<? AND o.status='pending_manual'"""+scope+f""" ORDER BY s.id,{payment_seq}""",(m,a,b)):
        pay.append([x[0],x[1],x[2]/100,x[3]]);pay.cell(pay.max_row,1).data_type='s';pay.cell(pay.max_row,3).number_format='0.00'
    for sheet in (ws,pay):
        sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
        for cell in sheet[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='003366')
        for col in sheet.columns:sheet.column_dimensions[col[0].column_letter].width=min(48,max(14,max(len(str(x.value or '')) for x in col)+2))
    notes=w.create_sheet('Leia antes');notes.append(['Planilha de lançamento assistido, NÃO modelo oficial de importação de vendas do MarketUP.']);notes.append(['Registre cada venda uma única vez; confirme referência no ERP. Não aplique ajuste de estoque se o pedido já baixará mercadoria.']);notes.append(['Somente vendas pendentes do período; em demonstração não há pendências reais.']);notes.append(['Código de barras é o cadastro atual; confirme na origem se houve alteração.']);notes.column_dimensions['A'].width=110
    b=io.BytesIO();w.save(b);w.close();return b.getvalue()

def sales_workbook(sales,lines,pays,stock,register=None):
    # Internal exchange workbook, not an undocumented MarketUP sales importer.
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    w=Workbook(); w.remove(w.active)
    for name,data,fields in [('Vendas',sales,'id created user_id register_id customer_id seller_id total mode status external_ref terminal_code terminal_name event_name coupon_code device_ip terminal_mac'),('Itens',lines,'sale_id sku barcode name quantity unit_price discount total promotion_rule campaign_discount'),('Pagamentos',pays,'sale_id method amount installments'),('Estoque',stock,'sku barcode name price stock_now stock_at_period_end reserved available active sold_period pending_all')]:
        ws=w.create_sheet(name); keys=fields.split();ws.append(keys)
        for row in data:
            ws.append([row.get(k) for k in keys])
            for cell,k in zip(ws[ws.max_row],keys):
                if isinstance(cell.value,str): cell.data_type='s'
                if k in ('sku','barcode','sale_id','id','external_ref'): cell.number_format='@'
        for cell in ws[1]: cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='003366')
        ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
        for col in ws.columns: ws.column_dimensions[col[0].column_letter].width=min(50,max(14,max(len(str(x.value or '')) for x in col)+2))
    if register:
        ws=w.create_sheet('Fechamento');ws.append(['Campo','Valor']);
        for k in ('id','terminal_code','terminal_name','event_name','terminal_mac','opening_ip','closing_ip','opened','closed','opening','counted','closing_expected','closing_reason'):
            ws.append([k,register.get(k)]);
            if isinstance(ws.cell(ws.max_row,2).value,str):ws.cell(ws.max_row,2).data_type='s'
        ws.append(['Vendas deste caixa (centavos)',sum(x['total'] for x in sales)]);ws.append(['Estoque','Global: não somar com outros relatórios.']);ws.column_dimensions['A'].width=32;ws.column_dimensions['B'].width=60
    b=io.BytesIO();w.save(b);w.close();return b.getvalue()

# Recognize only explicit synonyms; fuzzy guesses could write to the wrong column.
def normalized(s):
    return ' '.join(re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKD',str(s or '')).encode('ascii','ignore').decode().lower()).split())
ALIASES={
 'barcode': {'codigo de barras','codigo barras','ean','gtin','isbn'},
 'sku': {'sku','codigo interno','codigo do produto','id do produto','codigo produto'},
 'current_column': {'quantidade atual','quantidade em estoque','quantidade atual em estoque','estoque atual'},
 'adjustment_column': {'quantidade ajuste','quantidade ajustada','ajuste de quantidade'},
 'location_column': {'local de estoque','local estoque','local','estoque local'},
}
class StockTemplate(FileData):
    sheet: str=''
    header_row: int=Field(default=0,ge=0,le=20)
    key_column: str=''
    current_column: str=''
    adjustment_column: str=''
    location_column: str=''
    location: str=Field(default='',max_length=200)
    key_type: str='auto'
    confirm: bool=False
    acknowledge_stock_only: bool=False
    preview_hash: str=''

def load_template(f):
    from openpyxl import load_workbook
    if not f.filename.lower().endswith('.xlsx'): fail('Use a exportação oficial XLSX (XLS antigo deve ser convertido no Excel)',422)
    try:
        raw=base64.b64decode(f.content,validate=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(raw)>10_000_000 or sum(i.file_size for i in z.infolist())>100_000_000: raise ValueError('Arquivo grande demais')
        w=load_workbook(io.BytesIO(raw),keep_links=False)
        if any(ws.max_row>50021 or ws.max_column>150 for ws in w.worksheets):
            w.close();raise ValueError('Modelo excede limites de linhas ou colunas')
        return w
    except Exception as e: fail('Modelo inválido: '+str(e),422)

def detect(w,f):
    candidates=[]
    for ws in w.worksheets:
        if f.sheet and f.sheet!=ws.title:continue
        for rn in ([f.header_row] if f.header_row else range(1,min(ws.max_row,20)+1)):
            header=[ident(x.value) for x in ws[rn]]
            def match(field,explicit=''):
                found=[h for h in header if h and (h==explicit if explicit else normalized(h) in ALIASES[field])]
                return found[0] if len(found)==1 else None
            cols={k:match(k,getattr(f,k)) for k in ('current_column','adjustment_column','location_column')}
            if not all(cols.values()):continue
            for typ in (('barcode','sku') if f.key_type=='auto' else (f.key_type,)):
                if typ not in ('barcode','sku'):continue
                key=match(typ,f.key_column)
                if key and len(set([key,*cols.values()]))==4:
                    candidates.append(dict(sheet=ws.title,header_row=rn,key_type=typ,key_column=key,**cols))
    if not candidates: raise ValueError('Não reconheci o modelo de estoque. Use a planilha oficial e confira os cabeçalhos; não será criado arquivo por tentativa.')
    # Prefer barcode when both fields exist on the same header. No guessing across sheets.
    layouts={(x['sheet'],x['header_row']) for x in candidates}
    if len(layouts)!=1:raise ValueError('Mais de uma aba ou cabeçalho possível. Selecione a aba e linha corretas.')
    return candidates[0]

def stock_template(c,f):
    from .consignment import reserved, inspect as inspect_consignment
    blocked={r[0] for r in c.execute("SELECT e.sku FROM consignment_events e LEFT JOIN consignment_reconciliations r ON r.event_id=e.id WHERE e.kind='sold' AND r.event_id IS NULL")}
    if mode(c)=='demo': fail('Modelo de ajuste real indisponível em demonstração',409)
    w=load_template(f)
    try:
        d=detect(w,f);ws=w[d['sheet']];rn=d['header_row'];header=[ident(x.value) for x in ws[rn]]
        key,cur,adj,loc=[header.index(d[n])+1 for n in ('key_column','current_column','adjustment_column','location_column')]
        locations={ident(ws.cell(i,loc).value) for i in range(rn+1,ws.max_row+1) if ident(ws.cell(i,key).value)}
        if not f.location and len(locations)!=1:raise ValueError('Selecione um único local de estoque: '+', '.join(sorted(locations)))
        location=f.location or next(iter(locations))
        if locations!={location}:raise ValueError('Exporte somente o local escolhido; não modifique uma planilha de múltiplos locais')
        seeded=c.execute("SELECT 1 FROM settings WHERE key='initial_marketup_snapshot'").fetchone()
        if seeded and normalized(location)!=normalized('Estoque Padrão'):
            raise ValueError('O caixa opera apenas o Estoque Padrão. Consignação deve ser conferida separadamente.')
        held={r['sku']:r['quantity'] for r in c.execute('SELECT h.sku,s.quantity FROM catalog_holds h JOIN marketup_snapshot s ON s.barcode=h.sku WHERE s.location=?',('Estoque Padrão',))} if seeded else {}
        skipped=[]
        local=rows(c,f'''SELECT p.{d['key_type']} AS key,p.sku,p.stock,COALESCE((SELECT SUM(l.quantity) FROM lines l JOIN outbox o ON o.sale_id=l.sale_id WHERE l.sku=p.sku AND o.status='pending_manual'),0) AS pending,(SELECT after_qty FROM stock_movements WHERE sku=p.sku ORDER BY id DESC LIMIT 1) AS ledger FROM products p WHERE p.source='marketup_export' ''')
        lookup={p['key']:p for p in local};seen=set();changed=[]
        if not local or len(lookup)!=len(local) or not all(lookup):raise ValueError('Identificadores locais vazios ou duplicados; use SKU quando disponível')
        from .stock import inspect
        problems=[];inspect(c,lambda *args: problems.append(args[0]));inspect_consignment(c,lambda *args: problems.append(args[0]))
        if problems:raise ValueError('Auditoria encontrou inconsistências; corrija antes de gerar ajuste')
        for r in range(rn+1,ws.max_row+1):
            if not any(ws.cell(r,j).value is not None for j in (key,cur,adj,loc)):continue
            if any(ws.cell(r,j).data_type=='f' for j in (key,cur,adj,loc)):raise ValueError('Modelo contém fórmulas em campos de estoque; use valores originais do ERP')
            k=ident(ws.cell(r,key).value)
            if k not in lookup or k in seen:raise ValueError(f'Produto ausente ou duplicado no arquivo: {k}')
            seen.add(k);p=lookup[k]
            if ws.cell(r,adj).value not in (None,''):raise ValueError('Use um modelo original sem ajustes preenchidos')
            if reserved(c,p['sku']) or p['sku'] in blocked:
                skipped.append({'sku':p['sku'],'erp':ident(ws.cell(r,cur).value),'reason':'Consignação ativa ou venda consignada pendente; sem ajuste automático'})
                continue
            if p['sku'] in held and held[p['sku']]<0:
                from decimal import Decimal
                current=Decimal(ident(ws.cell(r,cur).value).replace(',','.'))
                if current!=held[p['sku']] or p['pending'] or p['stock']!=0 or p['ledger']!=0:
                    raise ValueError(f'Produto bloqueado com saldo alterado: {k}; regularize antes')
                skipped.append({'sku':p['sku'],'erp':int(current),'reason':'Saldo negativo original; sem ajuste'})
                continue
            current=number(ws.cell(r,cur).value)
            if p['stock']!=p['ledger'] or current!=p['stock']+p['pending']:raise ValueError(f'Divergência de saldo ou venda já baixada: {k}; reconcilie antes')
            if p['pending']:
                ws.cell(r,adj,p['stock']);changed.append({'sku':p['sku'],'erp':current,'vendidos_pendentes':p['pending'],'ajuste':p['stock']})
        if seen!=set(lookup):raise ValueError('Modelo não contém todos os produtos do estoque local')
        info=dict(d,location=location,count=len(changed),sample=changed[:30],held_unchanged=skipped)
        # Hash the original model, exact mapping and the current pending sale set, not ZIP timestamps.
        pending=rows(c,"SELECT sale_id FROM outbox WHERE status='pending_manual' ORDER BY sale_id")
        fingerprint=hashlib.sha256(json.dumps([hashlib.sha256(base64.b64decode(f.content)).hexdigest(),d,location,changed,pending,skipped],sort_keys=True).encode()).hexdigest()
        info['preview_hash']=fingerprint
        if f.confirm and (not f.acknowledge_stock_only or f.preview_hash!=fingerprint):fail('Confirme uma prévia atual e o risco de dupla baixa; regenere se houver novas vendas',409)
        buf=io.BytesIO();w.save(buf);return buf.getvalue(),info
    except (ValueError,KeyError,TypeError,ArithmeticError,StopIteration) as e: fail(str(e),422)
    finally:w.close()

def automatic_weekly(today=None):
    # Latest completed Monday-Sunday only; archived once; no ERP write or upload.
    today=today or datetime.now(TZ).date();end=today-timedelta(days=today.weekday()+1);start=end-timedelta(days=6)
    with connection(True) as c:
        m=mode(c);key=f'weekly_archive:{m}:{end}'
        if c.execute('SELECT 1 FROM settings WHERE key=?',(key,)).fetchone():return None
        a,b=window(start,end)
        if not c.execute('SELECT 1 FROM sales WHERE created>=? AND created<? AND mode=?',(a,b,m)).fetchone():return None
        data,info=weekly(c,start,end);folder=db.DB.parent/'exports';folder.mkdir(mode=0o700,exist_ok=True)
        name=f'FEPI-{m}-semana-{start}-{end}.zip';target=folder/name
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
            temp=f.name;f.write(data);f.flush();os.fsync(f.fileno())
        try:os.replace(temp,target)
        finally:
            if os.path.exists(temp):os.unlink(temp)
        c.execute('INSERT INTO settings VALUES (?,?)',(key,name));audit(c,None,'weekly_archive',{'file':name,'sha256':hashlib.sha256(data).hexdigest(),'count':info['sales_count']})
        return name

def routes(require):
    r=APIRouter(prefix='/api/exports')
    def result(c,data,name,media,info,u):
        audit(c,u['id'],'export_generated',{'file':name,'sha256':hashlib.sha256(data).hexdigest(),**info});return {'filename':name,'media':media,'content':base64.b64encode(data).decode(),'summary':info}
    @r.get('/ofx')
    def export_ofx(start:date,end:date,u=Depends(require('reports'))):
        with connection(True) as c:
            data,n=ofx(c,start,end);return result(c,data,f'FEPI-{mode(c)}-vendas-brutas-{start}-{end}.ofx','application/x-ofx',{'count':n},u)
    @r.get('/pending-sales')
    def export_pending(start:date,end:date,u=Depends(require('sync'))):
        with connection(True) as c:
            a,b=window(start,end);data=pending_workbook(c,a,b);return result(c,data,f'FEPI-vendas-pendentes-{start}-{end}.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',{'type':'staging_not_marketup_import'},u)
    @r.get('/weekly')
    def export_weekly(start:date,end:date,u=Depends(require('reports'))):
        with connection(True) as c:
            data,info=weekly(c,start,end);return result(c,data,f'FEPI-{mode(c)}-vendas-estoque-{start}-{end}.zip','application/zip',info,u)
    @r.post('/stock-template')
    def export_template(f:StockTemplate,u=Depends(require('sync'))):
        with connection(True) as c:
            data,info=stock_template(c,f)
            if not f.confirm:return info
            return result(c,data,'MarketUP-REVISAO-AJUSTE-ESTOQUE.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',info,u)
    @r.get('/marketup-auto')
    def auto_status(u=Depends(require('sync'))):
        from .marketup_auto import status
        return status()
    @r.post('/marketup-auto/scan')
    def auto_scan(u=Depends(require('sync'))):
        from .marketup_auto import scan
        return scan()
    @r.get('/archives')
    def archives(u=Depends(require('reports'))):
        with connection() as c:return [r[0] for r in c.execute("SELECT value FROM settings WHERE key LIKE ? ORDER BY key DESC",('weekly_archive:'+mode(c)+':%',))]
    @r.get('/archives/{name}')
    def archive(name:str,u=Depends(require('reports'))):
        with connection() as c:
            if not c.execute("SELECT 1 FROM settings WHERE key LIKE ? AND value=?",('weekly_archive:'+mode(c)+':%',name)).fetchone():fail('Arquivo não encontrado',404)
            path=db.DB.parent/'exports'/name
            if not path.is_file():fail('Arquivo local indisponível',404)
            return {'filename':name,'media':'application/zip','content':base64.b64encode(path.read_bytes()).decode(),'summary':{}}
    return r
