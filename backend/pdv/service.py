import json, hashlib
from fastapi import HTTPException
from .db import connection
from .stock import record

def fail(message, code=409): raise HTTPException(code,message)
def audit(c,user,event,detail):
    c.execute('INSERT INTO audit(user_id,event,detail) VALUES (?,?,?)',(user,event,json.dumps(detail,ensure_ascii=False)))

def product_history(c,user,sku,event,changes):
    c.execute('INSERT INTO product_history(sku,user_id,event,changes) VALUES (?,?,?,?)',(sku,user,event,json.dumps(changes,ensure_ascii=False)))
def mode(c): return c.execute("SELECT value FROM settings WHERE key='mode'").fetchone()['value']
def sale_result(c, sale_id):
    row=c.execute('SELECT s.id,s.total,s.created,s.mode,s.terminal_code,s.terminal_name,s.event_name,s.coupon_code,s.register_id,s.customer_id,s.seller_id,COALESCE(s.customer_name_snapshot,c.name) AS customer_name,COALESCE(s.seller_name_snapshot,v.username) AS seller_name,COALESCE(s.operator_name_snapshot,o.username) AS operator_name,s.seller_cpf_masked,s.operator_cpf_masked,s.customer_cpf_masked FROM sales s LEFT JOIN customers c ON c.id=s.customer_id LEFT JOIN users v ON v.id=s.seller_id LEFT JOIN users o ON o.id=s.user_id WHERE s.id=?',(sale_id,)).fetchone()
    if not row: fail('Venda não encontrada',404)
    return dict(row)|{'sync':c.execute('SELECT status FROM outbox WHERE sale_id=?',(sale_id,)).fetchone()['status']}

def mask_cpf(value):
    return '***.***.***-'+value[-2:] if value else None

def checkout(sale,user):
    payload=sale.model_dump()
    if not payload["coupon"]:payload.pop("coupon")
    for line in payload["lines"]:
        if line["manual_discount"] is None:line.pop("manual_discount")

    # Preserve v0.1 idempotency for single-payment installments.
    for payment in payload["payments"]:
        if payment["installments"]==1: payment.pop("installments")
    fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    with connection(True) as c:
        if user.get('session_hash'):
            from .presence import verify
            verify(c,user['session_hash'],user.get('terminal_code','SEDE-01'))
        prior=c.execute('SELECT * FROM sales WHERE id=?',(sale.id,)).fetchone()
        if prior:
            if prior['user_id']!=user['id'] or prior['terminal_code']!=user.get('terminal_code','SEDE-01') or prior['fingerprint']!=fingerprint: fail('Identificador já utilizado')
            return sale_result(c,sale.id)
        register=c.execute('SELECT * FROM registers WHERE user_id=? AND closed IS NULL',(user['id'],)).fetchone()
        if not register or register['terminal_code']!=user.get('terminal_code','SEDE-01'): fail('Abra o caixa deste PDV antes de vender')
        from .cash import require_verified
        require_verified(c,user,register['id'])
        if not c.execute("SELECT 1 FROM customers WHERE id=?",(sale.customer_id,)).fetchone(): fail("Cliente inexistente",404)
        seller=c.execute("SELECT u.username,r.permissions FROM users u JOIN roles r ON r.name=u.role WHERE u.id=? AND u.active=1",(sale.seller_id,)).fetchone()
        if not seller or 'sell' not in json.loads(seller['permissions']): fail('Selecione um vendedor ativo autorizado',422)
        from .promotions import quote
        quoted={x["sku"]:x for x in quote(c,register["terminal_code"],sale.lines,sale.coupon,user["permissions"],register["event_discount_bps"])}
        total=0; items=[]
        for line in sale.lines:
            product=c.execute('SELECT * FROM products WHERE sku=?',(line.sku,)).fetchone()
            if not product: fail('Produto inexistente: '+line.sku,404)
            if c.execute('SELECT 1 FROM catalog_holds WHERE sku=?',(line.sku,)).fetchone(): fail('Produto bloqueado para conferência administrativa: '+product['name'])
            if not product['active']: fail('Produto desativado: '+product['name'])
            ledger=c.execute('SELECT after_qty FROM stock_movements WHERE sku=? ORDER BY id DESC LIMIT 1',(line.sku,)).fetchone()
            if not ledger or ledger['after_qty']!=product['stock']: fail('Divergência de estoque: '+product['name']+'. Solicite conferência administrativa.')
            from .consignment import reserved
            if product['stock']-reserved(c,line.sku)<line.quantity: fail('Estoque insuficiente: '+product['name'])
            price=product['price'] if line.unit_price is None else line.unit_price
            if price!=product['price'] and 'price_override' not in user['permissions']: fail('Sem permissão para alterar preço',403)
            preset=quoted[line.sku]['minimum']
            if line.manual_discount is not None and line.discount!=quoted[line.sku]['discount']:fail('Promoção ou desconto mudou. Confira novamente o carrinho antes de confirmar a venda.',422)
            if line.discount!=preset and 'discount' not in user['permissions']: fail('Sem permissão para alterar o desconto do evento',403)
            if line.discount<preset:fail('Desconto do evento não aplicado',422)
            subtotal=price*line.quantity
            if line.discount>subtotal: fail('Desconto acima do subtotal',422)
            total+=subtotal-line.discount
            items.append((product,line,price))
        if sum(p.amount for p in sale.payments)!=total: fail('Pagamentos não conferem com o total',422)
        current_mode=mode(c)
        c.execute('INSERT INTO sales(id,user_id,register_id,total,fingerprint,mode,stock_audited) VALUES (?,?,?,?,?,?,1)',(sale.id,user['id'],register['id'],total,fingerprint,current_mode))
        c.execute("UPDATE sales SET customer_id=?,seller_id=?,coupon_code=? WHERE id=?",(sale.customer_id,sale.seller_id,sale.coupon.strip().upper(),sale.id))
        operator=c.execute('SELECT username,full_name,cpf FROM users WHERE id=?',(user['id'],)).fetchone()
        seller_identity=c.execute('SELECT username,full_name,cpf FROM users WHERE id=?',(sale.seller_id,)).fetchone()
        customer=c.execute('SELECT name,cpf FROM customers WHERE id=?',(sale.customer_id,)).fetchone()
        c.execute('UPDATE sales SET seller_name_snapshot=?,operator_name_snapshot=?,seller_cpf_masked=?,operator_cpf_masked=?,customer_cpf_masked=?,customer_name_snapshot=? WHERE id=?',(seller_identity['full_name'] or seller_identity['username'],operator['full_name'] or operator['username'],mask_cpf(seller_identity['cpf']),mask_cpf(operator['cpf']),mask_cpf(customer['cpf']),customer['name'],sale.id))
        c.execute('UPDATE sales SET terminal_code=?,terminal_name=?,event_name=?,event_discount_bps=?,device_ip=?,terminal_mac=? WHERE id=?',(register['terminal_code'],register['terminal_name'],register['event_name'],register['event_discount_bps'],user.get('device_ip'),register['terminal_mac'],sale.id))
        from .durability import enqueue
        enqueue(c,'sale',sale.id)
        for product,line,price in items:
            c.execute('UPDATE products SET stock=stock-? WHERE sku=?',(line.quantity,line.sku))
            c.execute('INSERT INTO lines VALUES (?,?,?,?,?,?)',(sale.id,line.sku,product['name'],line.quantity,price,line.discount))
            if quoted[line.sku]['rule']:c.execute('INSERT INTO sale_promotions VALUES (?,?,?,?)',(sale.id,line.sku,quoted[line.sku]['rule'],quoted[line.sku]['minimum']))
            record(c,line.sku,user['id'],'sale',product['stock'],product['stock']-line.quantity,sale.id)
        c.executemany('INSERT INTO payments(sale_id,method,amount,installments) VALUES (?,?,?,?)',[(sale.id,p.method,p.amount,p.installments) for p in sale.payments])
        from .profit import snapshot
        snapshot(c,sale.id,items,sale.payments)
        status='demo' if current_mode=='demo' else 'pending_manual'
        c.execute('INSERT INTO outbox(id,sale_id,status) VALUES (?,?,?)',(sale.id,sale.id,status))
        audit(c,user['id'],'sale',{'id':sale.id,'total':total,'seller_id':sale.seller_id,'customer_id':sale.customer_id})
        return sale_result(c,sale.id)

def import_catalog(payload,user):
    if len({p.sku for p in payload.products})!=len(payload.products): fail('SKUs duplicados no arquivo',422)
    with connection(True) as c:
        from .consignment import has_reservations, pending
        if has_reservations(c) or pending(c): fail('Consignações ativas ou baixas pendentes: reconcilie antes de substituir o estoque.')
        current_mode=mode(c)
        if (current_mode=='demo')!=(payload.source=='demo'): fail('Origem incompatível com o modo do banco')
        if c.execute("SELECT 1 FROM outbox WHERE status='pending_manual' LIMIT 1").fetchone(): fail('Reconcilie as vendas pendentes antes de substituir o estoque local')
        initial_done=bool(c.execute("SELECT 1 FROM settings WHERE key='catalog_import' LIMIT 1").fetchone())
        if payload.source=='marketup_export' and initial_done:
            incoming={p.sku for p in payload.products}
            existing={r['sku'] for r in c.execute('SELECT sku FROM products WHERE sku IN (%s)'%','.join('?'*len(incoming)),tuple(incoming))} if incoming else set()
            unknown=sorted(incoming-existing)
            if unknown: fail('A atualização encontrou códigos novos. A importação foi bloqueada: '+', '.join(unknown[:20]),409)
        for p in payload.products:
            previous=c.execute('SELECT * FROM products WHERE sku=?',(p.sku,)).fetchone()
            fields=('barcode','name','subtitle','author','publisher','edition','publication_year','language','format','pages','category','keywords','description','supplier','location','min_stock','price','stock','source')
            values=(p.sku,p.barcode,p.name,p.subtitle,p.author,p.publisher,p.edition,p.publication_year,p.language,p.format,p.pages,p.category,p.keywords,p.description,p.supplier,p.location,p.min_stock,p.price,p.stock,payload.source)
            columns_sql='sku,'+','.join(fields)
            placeholders=','.join('?' for _ in range(len(values)))
            updates=','.join(f'{field}=excluded.{field}' for field in fields)
            c.execute(f'INSERT INTO products({columns_sql}) VALUES ({placeholders}) ON CONFLICT(sku) DO UPDATE SET {updates}',values)
            record(c,p.sku,user['id'],'import',previous['stock'] if previous else 0,p.stock)
            before={k:previous[k] for k in fields if previous} if previous else None
            after={k:getattr(p,k) for k in fields if k!='source'}|{'source':payload.source}
            product_history(c,user['id'],p.sku,'import_update' if previous else 'import_create',{'before':before,'after':after})
            if p.unit_cost is not None:
                c.execute("INSERT INTO product_costs(sku,unit_cost,origin,reference) VALUES (?,?,?,?) ON CONFLICT(sku) DO UPDATE SET unit_cost=excluded.unit_cost,origin=excluded.origin,reference=excluded.reference WHERE product_costs.fiscal_mills IS NULL",(p.sku,p.unit_cost,'purchase' if p.unit_cost>0 else 'zero_unverified','Importação de catálogo'))
            if p.stock>=0 and p.price>0:
                c.execute('DELETE FROM catalog_holds WHERE sku=?',(p.sku,))
        c.execute("INSERT INTO settings VALUES ('catalog_import',CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        audit(c,user['id'],'catalog_import',{'count':len(payload.products),'source':payload.source})
        return {'imported':len(payload.products)}
