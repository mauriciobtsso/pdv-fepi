"""Customer receipt reconstructed from persisted sale, not client-supplied totals."""
from io import BytesIO
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.pagesizes import A5
from .db import connection
from .service import sale_result,fail
CDC='Trocas e devoluções — CDC (Lei 8.078/1990, arts. 18, 26 e 49): compras presenciais sem vício não têm devolução obrigatória por arrependimento, salvo oferta da loja. Prazo para reclamar de vício: 90 dias para bens duráveis e 30 para não duráveis; vício oculto conta da constatação. Em regra, após 30 dias sem solução, cabe troca, restituição ou abatimento, ressalvadas hipóteses legais de solução imediata. Nas compras fora do estabelecimento, arrependimento em 7 dias da contratação ou recebimento, conforme o caso.'
def money(n):return 'R$ '+f'{n/100:,.2f}'.replace(',','@').replace('.',',').replace('@','.')
def details(sale_id,u):
    with connection() as c:
        row=c.execute('SELECT user_id,terminal_code FROM sales WHERE id=?',(sale_id,)).fetchone()
        if not row or ('reports' not in u['permissions'] and (row['user_id']!=u['id'] or row['terminal_code']!=u['terminal_code'])):fail('Venda não encontrada',404)
        return sale_result(c,sale_id)|{'items':[dict(x) for x in c.execute('SELECT sku,name,quantity,unit_price,discount FROM lines WHERE sale_id=? ORDER BY sku',(sale_id,))], 'payments':[dict(x) for x in c.execute('SELECT method,amount,installments FROM payments WHERE sale_id=?',(sale_id,))]}
def pdf(data):
    out=BytesIO();doc=SimpleDocTemplate(out,pagesize=A5,rightMargin=25,leftMargin=25,topMargin=25,bottomMargin=25,title='Comprovante FEPI')
    ss=getSampleStyleSheet();ss.add(ParagraphStyle(name='SmallReceipt',fontName='Helvetica',fontSize=8,leading=11,textColor=colors.HexColor('#333333')));ss.add(ParagraphStyle(name='ItemReceipt',fontName='Helvetica',fontSize=9,leading=12,wordWrap='CJK'))
    story=[]
    def p(t,style='BodyText'):story.append(Paragraph(escape(str(t)),ss[style]))
    logo=Path(__file__).parent/'data'/'receipt-logo.png'
    if logo.is_file():story.append(Image(str(logo),width=38,height=38,hAlign='LEFT'))
    p('FEPI | Livraria Ramiro Gama','Heading2');p('CNPJ 09.590.068/0001-42 · Rua Olavo Bilac, 1394, Teresina/PI','SmallReceipt');p('COMPROVANTE DE COMPRA','Heading2')
    if data['mode']=='demo':p('DEMONSTRAÇÃO — SEM VALOR COMERCIAL','Heading3')
    p('Venda: '+data['id'],'ItemReceipt');p('PDV: '+str(data['terminal_code'])+(' · '+data['event_name'] if data.get('event_name') else '')+' · Caixa '+str(data['register_id']),'SmallReceipt')
    stamp=datetime.fromisoformat(data['created'].replace('Z','+00:00'));stamp=stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
    p('Data: '+stamp.astimezone(ZoneInfo('America/Fortaleza')).strftime('%d/%m/%Y %H:%M:%S'))
    for label,k in [('Vendedor','seller'),('Operador','operator'),('Cliente','customer')]:p(f'{label}: {data.get(k+"_name") or "Não informado"} · CPF: {data.get(k+"_cpf_masked") or "Não informado"}','SmallReceipt')
    story.append(Spacer(1,8));rows=[['Obra / quantidade','Valor líquido']]
    for x in data['items']:
        text=f'{x["quantity"]} × {x["name"]} | {x["sku"]} | Unit. {money(x["unit_price"])} | Desc. {money(x["discount"])}'
        rows.append([Paragraph(escape(text),ss['ItemReceipt']),money(x['quantity']*x['unit_price']-x['discount'])])
    t=Table(rows,colWidths=[doc.width-85,85],repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#28176b')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTNAME',(0,1),(-1,-1),'Helvetica'),('FONTSIZE',(0,0),(-1,-1),9),('VALIGN',(0,0),(-1,-1),'TOP'),('ALIGN',(1,1),(1,-1),'RIGHT'),('LINEBELOW',(0,1),(-1,-1),.3,colors.lightgrey)]));story.append(t)
    if data.get('coupon_code'):p('Cupom: '+data['coupon_code'],'SmallReceipt')
    p('Subtotal: '+money(sum(x['quantity']*x['unit_price'] for x in data['items'])),'SmallReceipt');p('Total: '+money(data['total']),'Heading2');p('Descontos: '+money(sum(x['discount'] for x in data['items'])),'SmallReceipt')
    labels={'dinheiro':'Dinheiro','pix':'Pix','debito':'Cartão de débito','credito':'Cartão de crédito','outro':'Outro'}
    for x in data['payments']:p(f'{labels.get(x["method"],x["method"])} · {x["installments"]}x · {money(x["amount"])}')
    p('Comprovante interno, não fiscal. Pagamento registrado por declaração do operador.','SmallReceipt');story.append(Spacer(1,6));p(CDC,'SmallReceipt');doc.build(story);return out.getvalue()
def router(require):
    r=APIRouter(prefix='/api')
    @r.get('/sales/{sale_id}/receipt')
    def receipt(sale_id:str,u=Depends(require(('sell','reports')))):return details(sale_id,u)
    @r.get('/sales/{sale_id}/receipt.pdf')
    def receipt_pdf(sale_id:str,u=Depends(require(('sell','reports')))):
        data=details(sale_id,u)
        return Response(pdf(data),media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="FEPI-{data["id"]}.pdf"','Cache-Control':'no-store'})
    return r
