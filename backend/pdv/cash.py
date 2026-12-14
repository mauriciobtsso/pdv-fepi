"""Single physical till: monetary values are integer cents; every movement is transactional."""
import json
from .service import audit, fail
from .db import connection


def totals(c, r):
    cash_sales = c.execute("SELECT COALESCE(SUM(p.amount),0) FROM payments p JOIN sales s ON s.id=p.sale_id WHERE s.register_id=? AND p.method='dinheiro'", (r['id'],)).fetchone()[0]
    cash_dues=c.execute("SELECT COALESCE(SUM(amount),0) FROM dues_receipts WHERE register_id=? AND method='dinheiro'",(r['id'],)).fetchone()[0]
    movements = dict(c.execute('SELECT kind,SUM(amount) FROM cash_movements WHERE register_id=? GROUP BY kind', (r['id'],)))
    withdrawal, reinforcement = movements.get('withdrawal',0), movements.get('reinforcement',0)
    return {'cash_sales':cash_sales,'withdrawals':withdrawal,'reinforcements':reinforcement,
            'cash_dues':cash_dues,'expected':r['opening']+cash_sales+cash_dues+reinforcement-withdrawal}


def active(c, uid):
    return c.execute('SELECT * FROM registers WHERE user_id=? AND closed IS NULL',(uid,)).fetchone()


def previous(c,terminal='SEDE-01'):
    return c.execute('SELECT r.*,u.username FROM registers r JOIN users u ON u.id=r.user_id WHERE r.closed IS NOT NULL AND r.terminal_code=? ORDER BY r.closed DESC,r.id DESC LIMIT 1',(terminal,)).fetchone()


def context(uid,terminal='SEDE-01'):
    with connection() as c:
        r=active(c,uid); p=previous(c,terminal)
        other=c.execute('SELECT u.username FROM registers r JOIN users u ON u.id=r.user_id WHERE r.closed IS NULL AND r.user_id<>? AND r.terminal_code=? LIMIT 1',(uid,terminal)).fetchone()
        return {'current':dict(r)|totals(c,r) if r and r['terminal_code']==terminal else None,
                'operator_other_terminal':r['terminal_code'] if r and r['terminal_code']!=terminal else None,
                'previous': {'id':p['id'],'counted':p['counted'],'expected':totals(c,p)['expected'],'closed':p['closed'],'username':p['username']} if p else None,
                'other_operator':other['username'] if other else None}


def discrepancy(amount, expected, reason):
    difference=amount-expected if expected is not None else 0
    if difference and len(reason.strip())<5: fail('Informe uma justificativa de pelo menos 5 caracteres para a diferença de caixa.',422)
    return difference


def verify_session(c,u,rid):
    if not c.execute('UPDATE sessions SET verified_register=? WHERE token_hash=? AND user_id=? AND terminal_code=(SELECT terminal_code FROM registers WHERE id=?)',(rid,u['session_hash'],u['id'],rid)).rowcount: fail('Sessão inválida',401)


def require_verified(c,u,rid):
    if not c.execute('SELECT 1 FROM sessions WHERE token_hash=? AND user_id=? AND verified_register=?',(u['session_hash'],u['id'],rid)).fetchone(): fail('Confira o dinheiro em caixa antes de operar')


def open_register(data,u):
    with connection(True) as c:
        terminal=u.get('terminal_code','SEDE-01')
        from .terminals import get
        t=get(c,terminal)
        if c.execute('SELECT 1 FROM registers WHERE closed IS NULL AND (terminal_code=? OR user_id=?)',(terminal,u['id'])).fetchone():fail('Já existe caixa aberto neste PDV ou para este operador.')
        p=previous(c,terminal)
        # A troca de plantão pode alterar o dinheiro físico disponível. O valor
        # contado na abertura é a nova base. O último fechamento fica apenas
        # como histórico e não bloqueia a abertura.
        rid=c.execute('INSERT INTO registers(user_id,opening,previous_id,opening_reference,opening_reason,terminal_code,terminal_name,event_name,event_discount_bps,opening_ip,terminal_mac) VALUES (?,?,?,?,?,?,?,?,?,?,?) RETURNING id',(u['id'],data.amount,p['id'] if p else None,None,data.reason.strip(),terminal,t['name'],t['event'],t['discount_bps'],u.get('device_ip'),t['mac'])).fetchone()[0]
        verify_session(c,u,rid)
        audit(c,u['id'],'cash_open',{'register_id':rid,'amount':data.amount,'previous_id':p['id'] if p else None,'reference':None,'difference':None,'reason':data.reason.strip()})
    return context(u['id'],u.get('terminal_code','SEDE-01'))['current']


def close_register(data,u):
    with connection(True) as c:
        r=active(c,u['id'])
        if not r or r['terminal_code']!=u.get('terminal_code','SEDE-01'): fail('Caixa não está aberto neste PDV')
        require_verified(c,u,r['id'])
        expected=totals(c,r)['expected']; diff=discrepancy(data.amount,expected,data.reason)
        c.execute('UPDATE registers SET closed=CURRENT_TIMESTAMP,counted=?,closing_expected=?,closing_reason=?,closing_ip=? WHERE id=?',(data.amount,expected,data.reason.strip(),u.get('device_ip'),r['id']))
        c.execute('UPDATE sessions SET verified_register=NULL WHERE verified_register=?',(r['id'],))
        audit(c,u['id'],'cash_close',{'register_id':r['id'],'expected':expected,'counted':data.amount,'difference':diff,'reason':data.reason.strip()})
        from .durability import enqueue
        enqueue(c,'close',r['id'])
        return {'register_id':r['id'],'expected':expected,'counted':data.amount,'difference':diff}


def recount(data,u):
    with connection(True) as c:
        r=active(c,u['id'])
        if not r or r['terminal_code']!=u.get('terminal_code','SEDE-01'): fail('Caixa não está aberto neste PDV')
        expected=totals(c,r)['expected']; diff=discrepancy(data.amount,expected,data.reason)
        rid=c.execute('INSERT INTO cash_counts(register_id,user_id,expected,counted,reason) VALUES (?,?,?,?,?) RETURNING id',(r['id'],u['id'],expected,data.amount,data.reason.strip())).fetchone()[0]
        verify_session(c,u,r['id'])
        audit(c,u['id'],'cash_recount',{'count_id':rid,'register_id':r['id'],'expected':expected,'counted':data.amount,'difference':diff,'reason':data.reason.strip()})
        return {'difference':diff,'expected':expected,'counted':data.amount}


def move(data,u):
    with connection(True) as c:
        old=c.execute('SELECT * FROM cash_movements WHERE id=?',(data.id,)).fetchone()
        if old:
            if (old['user_id'],old['kind'],old['amount'],old['reason'])!=(u['id'],data.kind,data.amount,data.reason.strip()): fail('Identificador de movimento já utilizado')
            return dict(old)
        r=active(c,u['id'])
        if not r: fail('Abra seu caixa antes de registrar movimentos')
        require_verified(c,u,r['id'])
        before=totals(c,r)['expected']; after=before+data.amount*(1 if data.kind=='reinforcement' else -1)
        if after<0: fail('Sangria superior ao dinheiro esperado em caixa')
        c.execute('INSERT INTO cash_movements(id,register_id,user_id,kind,amount,reason,before_balance,after_balance) VALUES (?,?,?,?,?,?,?,?)',(data.id,r['id'],u['id'],data.kind,data.amount,data.reason.strip(),before,after))
        audit(c,u['id'],'cash_'+data.kind,{'id':data.id,'register_id':r['id'],'amount':data.amount,'reason':data.reason.strip(),'before':before,'after':after})
        return dict(c.execute('SELECT * FROM cash_movements WHERE id=?',(data.id,)).fetchone())


def movements(u):
    with connection() as c:
        r=active(c,u['id'])
        return [dict(x) for x in c.execute('SELECT m.*,u.username FROM cash_movements m JOIN users u ON u.id=m.user_id WHERE m.register_id=? ORDER BY m.created DESC,m.id DESC',(r['id'],))] if r and r['terminal_code']==u.get('terminal_code','SEDE-01') else []


def run_audit():
    """Recompute the ledger, preserve unique findings and record the last successful scan."""
    with connection(True) as c:
        findings={}
        def flag(key,category,detail): findings[key]=(category,json.dumps(detail,ensure_ascii=False,sort_keys=True))
        registers=list(c.execute('SELECT * FROM registers'))
        for t in {r['terminal_code'] for r in registers}:
            if sum(r['closed'] is None and r['terminal_code']==t for r in registers)>1: flag('multiple_open:'+t,'Caixas simultâneos no mesmo PDV',{'terminal':t})
        for r in registers:
            rid=r['id']; t=totals(c,r); expected=t['expected']
            if r['previous_id'] is not None and r['opening_reference'] is not None:
                p=c.execute('SELECT counted FROM registers WHERE id=?',(r['previous_id'],)).fetchone()
                if not p or p['counted']!=r['opening_reference']: flag(f'previous:{rid}','Referência de abertura inconsistente',{'caixa':rid})
            if r['opening_reference'] is not None and r['opening']!=r['opening_reference']:
                flag(f'open:{rid}','Diferença na abertura',{'caixa':rid,'diferença':r['opening']-r['opening_reference'],'justificativa':r['opening_reason']})
            if r['closed'] and r['counted']!=expected:
                flag(f'close:{rid}','Diferença no fechamento',{'caixa':rid,'diferença':r['counted']-expected if r['counted'] is not None else None,'justificativa':r['closing_reason']})
            if r['closing_expected'] is not None and r['closing_expected']!=expected:
                flag(f'ledger:{rid}','Saldo de fechamento alterado',{'caixa':rid,'registrado':r['closing_expected'],'recalculado':expected})
            if expected<0: flag(f'negative:{rid}','Saldo esperado negativo',{'caixa':rid,'saldo':expected})
        for r in c.execute('SELECT * FROM cash_counts WHERE counted<>expected'):
            flag(f'count:{r["id"]}','Diferença na recontagem',{'caixa':r['register_id'],'diferença':r['counted']-r['expected'],'justificativa':r['reason']})
        for r in c.execute('''SELECT s.id,s.total,COALESCE((SELECT SUM(quantity*unit_price-discount) FROM lines WHERE sale_id=s.id),0) AS lines_total,COALESCE((SELECT SUM(amount) FROM payments WHERE sale_id=s.id),0) AS paid FROM sales s WHERE s.total<>lines_total OR s.total<>paid'''):
            flag('sale:'+r['id'],'Venda com valores inconsistentes',dict(r))
        for r in c.execute("SELECT * FROM cash_movements WHERE after_balance<>before_balance+CASE kind WHEN 'reinforcement' THEN amount ELSE -amount END OR after_balance<0"):
            flag('movement:'+r['id'],'Movimento inconsistente',{'id':r['id'],'caixa':r['register_id']})
        for r in c.execute("SELECT r.id,r.amount,d.amount AS due_amount FROM dues_receipts r LEFT JOIN member_dues d ON d.id=r.due_id WHERE d.id IS NULL OR r.amount<>d.amount"):
            flag('dues:'+r['id'],'Mensalidade: divergência de valor',dict(r))
        from .stock import inspect
        inspect(c,flag)
        from .consignment import inspect as inspect_consignment
        inspect_consignment(c,flag)
        from .annual import inspect as inspect_overhead
        inspect_overhead(c,flag)
        from .profit import inspect_financial
        inspect_financial(c,flag)
        for key,(category,detail) in findings.items():
            old=c.execute('SELECT detail,active FROM cash_findings WHERE key=?',(key,)).fetchone()
            if not old or old['detail']!=detail or not old['active']:
                c.execute('INSERT INTO cash_findings(key,category,detail,active) VALUES (?,?,?,1) ON CONFLICT(key) DO UPDATE SET detail=excluded.detail,active=1,last_changed=CURRENT_TIMESTAMP',(key,category,detail))
                audit(c,None,'automatic_cash_audit',{'key':key,'category':category,'detail':json.loads(detail)})
        for old in c.execute('SELECT key FROM cash_findings WHERE active=1').fetchall():
            if old['key'] not in findings:
                c.execute('UPDATE cash_findings SET active=0,last_changed=CURRENT_TIMESTAMP WHERE key=?',(old['key'],))
                audit(c,None,'automatic_cash_audit_resolved',{'key':old['key']})
        c.execute("INSERT INTO settings VALUES ('cash_audit_last',CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        c.execute("DELETE FROM settings WHERE key='cash_audit_error'")
    return len(findings)


def audit_status(include_details=False):
    with connection() as c:
        state=dict(c.execute("SELECT key,value FROM settings WHERE key IN ('cash_audit_last','cash_audit_error')"))
        count=c.execute('SELECT COUNT(*) FROM cash_findings WHERE active=1').fetchone()[0]
        return {'last_run':state.get('cash_audit_last'),'error':state.get('cash_audit_error'),'count':count,'stock_count':c.execute("SELECT COUNT(*) FROM cash_findings WHERE active=1 AND key LIKE 'stock:%'").fetchone()[0],'legacy_sales':c.execute('SELECT COUNT(*) FROM sales WHERE stock_audited=0').fetchone()[0],'pending_erp':c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending_manual'").fetchone()[0],'findings':[dict(r) for r in c.execute('SELECT * FROM cash_findings ORDER BY active DESC,last_changed DESC LIMIT 200')] if include_details else []}


def history():
    with connection() as c:
        registers=[dict(r)|totals(c,r) for r in c.execute('SELECT r.*,u.username FROM registers r JOIN users u ON u.id=r.user_id ORDER BY r.id DESC LIMIT 100')]
        moves=[dict(r) for r in c.execute('SELECT m.*,u.username FROM cash_movements m JOIN users u ON u.id=m.user_id ORDER BY m.created DESC,m.id DESC LIMIT 200')]
        return {'registers':registers,'movements':moves}
