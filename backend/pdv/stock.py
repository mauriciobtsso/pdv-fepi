"""Local stock ledger. Quantities are integral; the ERP remains authoritative."""


def initialize_ledger(c):
    if c.execute("SELECT 1 FROM settings WHERE key='stock_ledger_initialized'").fetchone():
        return
    # Historical sales cannot be reconstructed reliably after snapshot imports.
    for p in c.execute('SELECT sku,stock FROM products').fetchall():
        record(c,p['sku'],None,'baseline',0,p['stock'])
    c.execute("INSERT INTO settings VALUES ('stock_ledger_initialized',CURRENT_TIMESTAMP)")


def record(c,sku,user,kind,before,after,sale_id=None):
    return c.execute('''INSERT INTO stock_movements(sku,user_id,kind,before_qty,after_qty,delta,sale_id)
                 VALUES (?,?,?,?,?,?,?) RETURNING id''',(sku,user,kind,before,after,after-before,sale_id)).fetchone()[0]


def inspect(c,flag):
    previous={}
    for m in c.execute('SELECT * FROM stock_movements ORDER BY id'):
        sku=m['sku']; before=previous.get(sku,0)
        if m['before_qty']!=before or m['after_qty']!=m['before_qty']+m['delta'] or m['after_qty']<0:
            flag('stock:chain:'+str(m['id']),'Estoque: sequência de movimentos inconsistente',{'sku':sku,'movimento':m['id'],'esperado_unidades':before,'registrado_unidades':m['before_qty']})
        previous[sku]=m['after_qty']
    for p in c.execute('SELECT sku,name,stock FROM products'):
        expected=previous.get(p['sku'])
        if expected is None or expected!=p['stock']:
            flag('stock:balance:'+p['sku'],'Estoque: saldo local divergente',{'sku':p['sku'],'produto':p['name'],'esperado_unidades':expected,'registrado_unidades':p['stock']})
    for r in c.execute('''SELECT l.sale_id,l.sku,l.quantity,m.delta,m.id AS movement_id
        FROM lines l JOIN sales s ON s.id=l.sale_id
        LEFT JOIN stock_movements m ON m.sale_id=l.sale_id AND m.sku=l.sku AND m.kind='sale'
        WHERE s.stock_audited=1 AND (m.id IS NULL OR m.delta<>-l.quantity OR l.quantity<=0)'''):
        flag('stock:sale:'+r['sale_id']+':'+r['sku'],'Estoque: baixa de venda ausente ou incorreta',{'id':r['sale_id'],'sku':r['sku'],'esperado_unidades':-r['quantity'],'registrado_unidades':r['delta']})
    for r in c.execute('''SELECT m.id,m.sku,m.sale_id,m.user_id,s.user_id AS sale_user,l.sku AS line_sku
        FROM stock_movements m LEFT JOIN sales s ON s.id=m.sale_id
        LEFT JOIN lines l ON l.sale_id=m.sale_id AND l.sku=m.sku
        WHERE m.kind='sale' AND (l.sku IS NULL OR s.id IS NULL OR m.user_id IS NOT s.user_id)'''):
        flag('stock:orphan:'+str(r['id']),'Estoque: movimento sem venda ou operador correspondente',{'id':r['sale_id'],'sku':r['sku'],'movimento':r['id']})
    for r in c.execute('''SELECT s.id,s.mode,o.status,o.external_ref FROM sales s LEFT JOIN outbox o ON o.sale_id=s.id
        WHERE o.sale_id IS NULL OR (s.mode='demo' AND o.status<>'demo') OR
        (s.mode='contingencia' AND (o.status NOT IN ('pending_manual','manual_confirmed') OR (o.status='manual_confirmed' AND COALESCE(TRIM(o.external_ref),'')='')))'''):
        flag('sync:'+r['id'],'Venda: fila de reconciliação inconsistente',dict(r))
    for r in c.execute('SELECT s.id FROM sales s WHERE NOT EXISTS(SELECT 1 FROM lines WHERE sale_id=s.id) OR NOT EXISTS(SELECT 1 FROM payments WHERE sale_id=s.id)'):
        flag('sale:empty:'+r['id'],'Venda: itens ou pagamentos ausentes',dict(r))


def history(c,sku=None):
    sql='SELECT m.*,u.username FROM stock_movements m LEFT JOIN users u ON u.id=m.user_id'
    return [dict(r) for r in c.execute(sql+(' WHERE m.sku=?' if sku else '')+' ORDER BY m.id DESC LIMIT 200',(sku,) if sku else ())]
