"""Expected receipts, not actual bank balances. Immutable payment-level calendar."""
import json
from datetime import datetime,date,timedelta,timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter,Depends
from .db import connection
from .annual import TZ
SCHEMA='''CREATE TABLE IF NOT EXISTS settlement_forecast(kind TEXT NOT NULL CHECK(kind IN ('sale','dues')),ref TEXT NOT NULL,detail TEXT NOT NULL,PRIMARY KEY(kind,ref));
CREATE TRIGGER IF NOT EXISTS forecast_no_update BEFORE UPDATE ON settlement_forecast BEGIN SELECT RAISE(ABORT,'Previsão histórica imutável'); END;
CREATE TRIGGER IF NOT EXISTS forecast_no_delete BEFORE DELETE ON settlement_forecast BEGIN SELECT RAISE(ABORT,'Previsão histórica imutável'); END;'''
METHODS=['dinheiro','pix','debito','outro']+[f'credito:{n}' for n in range(1,13)]
def defaults():
    rates={'dinheiro':{'bps':0,'fixed':0,'status':'confirmed'},'pix':{'bps':99,'fixed':0,'cap':140,'status':'estimated'},'debito':{'bps':150,'fixed':0,'status':'estimated'},'credito:1':{'bps':260,'fixed':0,'status':'estimated'}}
    rates.update({f'credito:{n}':{'bps':300+50*(n-2),'fixed':0,'status':'estimated'} for n in range(2,13)})
    settlement={'dinheiro':{'days':0,'step':0,'business':False,'status':'confirmed'},'pix':{'days':0,'step':0,'business':False,'status':'estimated'},'debito':{'days':1,'step':0,'business':True,'status':'estimated'}}
    settlement.update({f'credito:{n}':{'days':30,'step':30,'business':False,'status':'estimated'} for n in range(1,13)})
    return {'rates':rates,'settlement':settlement}
def validate_rules(rules):
    if not set(rules)<=set(METHODS):raise ValueError('Modalidade de prazo inválida')
    for r in rules.values():
        if not isinstance(r,dict) or set(r)!={'days','step','business','status'} or type(r['days'])!=int or type(r['step'])!=int or not 0<=r['days']<=365 or not 0<=r['step']<=365 or type(r['business'])!=bool or r['status'] not in ('estimated','confirmed'):raise ValueError('Regra de recebimento inválida')
def local_day(s):return datetime.fromisoformat(s.replace(' ','T')).replace(tzinfo=timezone.utc).astimezone(TZ).date()
def move_day(d,days,business=False):
    if business:
        while days:
            d+=timedelta(days=1)
            if d.weekday()<5:days-=1
    else:d+=timedelta(days=days)
    while d.weekday()>=5:d+=timedelta(days=1)
    return d

def split(v,n):return [v//n+int(i<v%n) for i in range(n)]
def schedule(created,fees,cfg):
    day=local_day(created); rows=[]
    for k,p in enumerate(fees):
        method=p['method']; rule=cfg.get('settlement',{}).get(method); gross=p['amount']; fee=p['fee']; n=int(method.split(':')[1]) if method.startswith('credito:') and rule and rule['step']>0 else 1
        net=gross-fee if fee is not None else None
        if net is not None and net<0:net=None
        gs=split(gross,n); fs=split(fee,n) if fee is not None else [None]*n
        for i in range(n):
            due=day if method in ('dinheiro','pix') else move_day(day,rule['days']+rule['step']*i,rule['business']) if rule else None
            rows.append({'payment_index':k,'method':method,'installment':i+1,'installments':n,'gross':gs[i],'fee':fs[i],'net':gs[i]-fs[i] if net is not None else None,'due':str(due) if due else None,'destination':'caixa' if method=='dinheiro' else 'banco' if method in ('pix','debito') or method.startswith('credito:') else 'indefinido','rate_status':p.get('rate_status','unknown'),'term_status':rule['status'] if rule else 'unknown'})
    return rows

def record_sale(c,sale_id,fees,cfg):
    created=c.execute('SELECT created FROM sales WHERE id=?',(sale_id,)).fetchone()[0]
    c.execute('INSERT INTO settlement_forecast VALUES (?,?,?)',('sale',sale_id,json.dumps(schedule(created,fees,cfg))))
def record_dues(c,ref):
    from .profit import config,round_div
    r=c.execute('SELECT * FROM dues_receipts WHERE id=?',(ref,)).fetchone();cfg=config(c);key=f'credito:{r["installments"]}' if r['method']=='credito' else r['method'];rate=cfg['rates'].get(key);fee=round_div(r['amount']*rate['bps'],10000)+rate['fixed'] if rate is not None else None
    if fee is not None and rate.get('cap') is not None:fee=min(fee,rate['cap'])
    c.execute('INSERT INTO settlement_forecast VALUES (?,?,?)',('dues',ref,json.dumps(schedule(r['created'],[{'method':key,'amount':r['amount'],'fee':fee,'rate_status':rate.get('status','confirmed') if rate else 'unknown'}],cfg))))
def report(c,rid):
    from .cash import totals
    from .service import fail
    reg=c.execute('SELECT * FROM registers WHERE id=?',(rid,)).fetchone()
    if not reg:fail('Caixa inexistente',404)
    asof=local_day(reg['closed'] or datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')); allrows=[]; missing=[]
    for kind,table in [('sale','sales'),('dues','dues_receipts')]:
        for x in c.execute(f'SELECT r.id,f.detail FROM {table} r LEFT JOIN settlement_forecast f ON f.ref=r.id AND f.kind=? WHERE r.register_id=?',(kind,rid)):
            if x['detail'] is None:missing.append({'kind':kind,'ref':x['id']});continue
            allrows.extend(dict(row,kind=kind,ref=x['id']) for row in json.loads(x['detail']))
    # Report for this till only. Never add expected card receipts to physical cash.
    categories={}
    for row in allrows:
        k=row['method']; z=categories.setdefault(k,{'gross':0,'known_fee':0,'unknown_fee':0,'net_due':0,'net_future':0,'undated_net':0,'unknown_net_gross':0})
        z['gross']+=row['gross'];z['known_fee']+=row['fee'] or 0;z['unknown_fee']+=int(row['fee'] is None)
        if row['net'] is None:z['unknown_net_gross']+=row['gross']
        elif row['due'] is None:z['undated_net']+=row['net']
        elif row['due']<=str(asof):z['net_due']+=row['net']
        else:z['net_future']+=row['net']
    bank=[x for x in allrows if x['destination']=='banco']; cash=totals(c,reg)
    def subtotal(rows):return sum(x['net'] for x in rows if x['net'] is not None)
    summary={'cash_expected':cash['expected'],'cash_counted':reg['counted'],'bank_due_known':subtotal([x for x in bank if x['due'] and x['due']<=str(asof)]),'bank_future_known':subtotal([x for x in bank if x['due'] and x['due']>str(asof)]),'bank_unknown_net_gross':sum(x['gross'] for x in bank if x['net'] is None),'bank_undated_known':subtotal([x for x in bank if x['due'] is None])}
    cutoff=reg['closed'] or datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    cumulative=[]; historic_missing=0
    for kind,table in [('sale','sales'),('dues','dues_receipts')]:
        for x in c.execute(f'SELECT f.detail FROM {table} r LEFT JOIN settlement_forecast f ON f.ref=r.id AND f.kind=? WHERE r.created<=?',(kind,cutoff)):
            if x['detail'] is None:historic_missing+=1;continue
            cumulative.extend(row for row in json.loads(x['detail']) if row['destination']=='banco')
    cumulative_due=subtotal([x for x in cumulative if x['due'] and x['due']<=str(asof)])
    cumulative_future=subtotal([x for x in cumulative if x['due'] and x['due']>str(asof)])
    summary.update(bank_cumulative_due_known=cumulative_due,bank_cumulative_future_known=cumulative_future,bank_cumulative_missing=historic_missing,bank_cumulative_unknown_gross=sum(x['gross'] for x in cumulative if x['net'] is None))
    return {'register_id':rid,'closed':reg['closed'],'asof':str(asof),'mode':c.execute("SELECT value FROM settings WHERE key='mode'").fetchone()[0],'summary':summary,'methods':categories,'rows':sorted(allrows,key=lambda x:(x['due'] or '9999',x['ref'],x['payment_index'],x['installment'])),'missing':missing,'notice':'Estimativas do caixa selecionado, não saldo bancário real. Prazos Rede e taxas devem ser confirmados no contrato. Calendário considera fins de semana, não feriados; previsão sujeita a antecipação, estornos e liquidação efetiva.'}
def routes(require):
    r=APIRouter()
    @r.get('/api/profit/receivables/{register_id}')
    def get(register_id:int,u=Depends(require('profit_view'))):
        with connection() as c:return report(c,register_id)
    return r
