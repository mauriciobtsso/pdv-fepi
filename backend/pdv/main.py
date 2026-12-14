import hashlib, json, secrets, time, os, sqlite3, asyncio, logging
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from .db import connection, initialize, verify_password, hash_password, PERMISSIONS, DB
from .domain import Login, Sale, Amount, Catalog, Product, ProductEdit, Role, User, UserUpdate, Reconcile, CashCount, CashMovement
from .service import checkout, import_catalog, audit, product_history, fail, mode
from . import cash as till

@asynccontextmanager
async def lifespan(app):
    initialize()
    stop=asyncio.Event()
    async def scan():
        next_archive=0
        next_network=0
        while not stop.is_set():
            try: await asyncio.to_thread(till.run_audit)
            except Exception:
                logging.exception('Falha na auditoria de caixa, vendas e estoque')
                try:
                    with connection(True) as c: c.execute("INSERT INTO settings VALUES ('cash_audit_error','Falha na última conferência') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
                except Exception: logging.exception('Falha ao gravar status da auditoria')
            try:
                from .durability import retry
                await asyncio.to_thread(retry)
            except Exception: logging.exception('Falha na fila de proteção local')
            try:
                from .drive_delivery import retry as retry_drive
                await asyncio.to_thread(retry_drive)
            except Exception:
                logging.exception('Falha na fila de entrega ao Drive')
            if time.monotonic()>=next_network:
                next_network=time.monotonic()+60
                try:
                    from .connectivity import check
                    network=await asyncio.to_thread(check)
                    if network.get('recovery_detected'):
                        from .durability import retry
                        from .marketup_auto import scan as recovered_scan
                        await asyncio.to_thread(retry)
                        await asyncio.to_thread(recovered_scan)
                except Exception: logging.exception('Falha no monitoramento de conectividade')
            if time.monotonic()>=next_archive:
                next_archive=time.monotonic()+300
                try:
                    from .exports import automatic_weekly
                    await asyncio.to_thread(automatic_weekly)
                except Exception: logging.exception('Falha no arquivo semanal local')
                try:
                    from .marketup_auto import scan as scan_marketup
                    await asyncio.to_thread(scan_marketup)
                except Exception: logging.exception('Falha na preparação de modelo MarketUP')
                try:
                    from .annual import scan as scan_dre
                    await asyncio.to_thread(scan_dre)
                except Exception: logging.exception('Falha na conferência DRE')
            try: await asyncio.wait_for(stop.wait(),timeout=30)
            except asyncio.TimeoutError: pass
    task=asyncio.create_task(scan())
    try: yield
    finally:
        stop.set(); await task
cloud_mode = os.environ.get('PDV_CLOUD')=='1'
app=FastAPI(title='PDV FEPI',version='0.15.0',lifespan=lifespan,
            docs_url=None if cloud_mode else '/docs', redoc_url=None if cloud_mode else '/redoc',
            openapi_url=None if cloud_mode else '/openapi.json')
if cloud_mode:
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[os.environ['PDV_PUBLIC_DOMAIN'],'localhost','127.0.0.1'])

from .erp_intake import routes as erp_routes
app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:5173','http://127.0.0.1:5173'],allow_methods=['*'],allow_headers=['*'])

@app.exception_handler(RequestValidationError)
async def safe_validation_error(request, exc):
    return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg'],'type':e['type']} for e in exc.errors()]})

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def current_user(request:Request,authorization: str=Header(default='')):
    if not authorization.startswith('Bearer '): fail('Faça login',401)
    with connection() as c:
        row=c.execute('''SELECT u.id,u.username,u.role,r.permissions,s.terminal_code,s.mobile FROM sessions s JOIN users u ON s.user_id=u.id JOIN roles r ON u.role=r.name WHERE s.token_hash=? AND s.expiry>? AND u.active=1''',(digest(authorization[7:]),int(time.time()))).fetchone()
        if not row: fail('Sessão inválida ou expirada',401)
        from .presence import verify
        verify(c,digest(authorization[7:]),row["terminal_code"])
        from .mobile import mobile_request
        term=c.execute('SELECT mobile_only FROM terminals WHERE code=?',(row['terminal_code'],)).fetchone()
        return dict(row)|{'mobile':bool(row['mobile'] or mobile_request(request) or (term and term[0])),'permissions':json.loads(row['permissions']),'session_hash':digest(authorization[7:]),'device_ip':request.client.host if request.client else None}
def require(permission):
    def guard(user=Depends(current_user)):
        if not any(p in user['permissions'] for p in ((permission,) if isinstance(permission,str) else permission)): fail('Acesso não autorizado',403)
        return user
    return guard

from .recovery import router as recovery_router
app.include_router(recovery_router(require))
app.include_router(erp_routes(require))
from .terminals import router as terminal_router
app.include_router(terminal_router(require))
from .promotions import router as promotion_router
app.include_router(promotion_router(require))
from .presence import router as presence_router
app.include_router(presence_router(current_user,require))
from .enrollment import router as enrollment_router
app.include_router(enrollment_router(require))
from .receipts_pdf import router as receipt_router
app.include_router(receipt_router(require))

@app.get('/health')
def health():
    with connection() as c:
        c.execute('SELECT 1').fetchone()
    return {'status':'ok'}

@app.post('/api/login')
def login(data:Login,request:Request):
    if os.environ.get('PDV_REQUIRE_DEVICE_ID')=='1' and not data.device_id:fail('Identificação do dispositivo obrigatória. Atualize a interface e entre novamente.',422)
    now=int(time.time()); error=None; token=None
    with connection(True) as c:
        c.execute('DELETE FROM login_attempts WHERE expires<=?',(now,))
        key=data.username.casefold()
        attempt=c.execute('SELECT failures,expires FROM login_attempts WHERE username=?',(key,)).fetchone()
        if attempt and attempt['failures']>=5:
            error=('Muitas tentativas. Aguarde cinco minutos antes de tentar novamente.',429)
        else:
            row=c.execute('SELECT * FROM users WHERE username=? AND active=1',(data.username,)).fetchone()
            if not row or not verify_password(data.password,row['password']):
                failures=(attempt['failures'] if attempt else 0)+1
                c.execute('INSERT INTO login_attempts VALUES (?,?,?) ON CONFLICT(username) DO UPDATE SET failures=excluded.failures,expires=excluded.expires',(key,failures,now+300))
                error=('Credenciais inválidas',401)
            else:
                c.execute('DELETE FROM login_attempts WHERE username=?',(key,))
                token=secrets.token_urlsafe(32)
                c.execute('DELETE FROM sessions WHERE expiry<=?',(now,))
                from .terminals import get
                term=get(c,data.terminal_code)
                assigned=c.execute('SELECT terminal_code FROM enrolled_operator_terminals WHERE user_id=?',(row['id'],)).fetchone()
                if assigned and row['role']=='Operador' and assigned[0]!=data.terminal_code:fail('Usuário autorizado apenas no PDV do convite',403)
                from .mobile import mobile_request
                c.execute('INSERT INTO sessions(token_hash,user_id,expiry,terminal_code,mobile) VALUES (?,?,?,?,?)',(digest(token),row['id'],now+8*3600,data.terminal_code,int(mobile_request(request) or term['mobile_only'])))
                from .presence import claim
                other=claim(c,digest(token),data.device_id,data.terminal_code,row['id'],request.client.host if request.client else None,request.headers.get('user-agent',''),now,takeover=data.takeover)
                if other:
                    fail({'code':'terminal_busy','message':'PDV já está aberto neste terminal ou navegador.','terminal_code':other['terminal_code'],'username':other['username'],'started':other['started'],'same_device':other['same_device']},409)
                audit(c,row['id'],'login',{'takeover':bool(data.takeover)})
    if error:fail(*error)
    return {'token':token}
@app.post('/api/logout')
def logout(authorization:str=Header(),u=Depends(current_user)):
    with connection(True) as c:
        r=till.active(c,u['id'])
        audit(c,u['id'],'logout',{'open_register':r['id'] if r else None})
        from .presence import end
        end(c,digest(authorization[7:]),u['id'])
        c.execute('DELETE FROM sessions WHERE token_hash=?',(digest(authorization[7:]),))
    return {'ok':True}
@app.get('/api/me')
def me(u=Depends(current_user)): return {k:v for k,v in u.items() if k!='session_hash'}
@app.get('/api/products')
def products(u=Depends(current_user)):
    if not set(u['permissions'])&{'sell','catalog','reports','consignment'}: fail('Acesso não autorizado',403)
    from .consignment import product_rows
    with connection() as c:
        from .promotions import allowed
        rows=product_rows(c,'catalog' in u['permissions'])
        return [p|{'terminal_allowed':allowed(c,u['terminal_code'],p['sku'])} for p in rows if 'catalog' in u['permissions'] or allowed(c,u['terminal_code'],p['sku'])]
@app.get('/api/products/consignment-locations')
def product_consignment_locations(sku:str,u=Depends(current_user)):
    if not set(u['permissions'])&{'sell','catalog','reports','consignment'}: fail('Acesso não autorizado',403)
    from .consignment import locations
    with connection() as c: return locations(c,sku,'catalog' in u['permissions'])
@app.post('/api/catalog/import')
def catalog(data:Catalog,u=Depends(require('catalog'))): return import_catalog(data,u)
@app.post('/api/catalog/product')
def catalog_product(data:Product,u=Depends(require('catalog'))):
    with connection(True) as c:
        if c.execute('SELECT 1 FROM products WHERE sku=?',(data.sku,)).fetchone():
            fail('SKU já cadastrado. Use outro identificador.',409)
        if data.barcode and c.execute('SELECT 1 FROM products WHERE barcode=?',(data.barcode,)).fetchone():
            fail('Código de barras já cadastrado.',409)
        source='demo' if mode(c)=='demo' else 'marketup_export'
        fields=('sku','barcode','name','subtitle','author','publisher','edition','publication_year','language','format','pages','category','keywords','description','supplier','location','min_stock','price','stock','source')
        values=(data.sku,data.barcode,data.name.strip(),data.subtitle,data.author,data.publisher,data.edition,data.publication_year,data.language,data.format,data.pages,data.category,data.keywords,data.description,data.supplier,data.location,data.min_stock,data.price,data.stock,source)
        c.execute(f"INSERT INTO products({','.join(fields)}) VALUES ({','.join('?' for _ in values)})",values)
        from .stock import record
        record(c,data.sku,u['id'],'import',0,data.stock)
        if data.unit_cost is not None:
            c.execute("INSERT INTO product_costs(sku,unit_cost,origin,reference) VALUES (?,?,?,?) ON CONFLICT(sku) DO UPDATE SET unit_cost=excluded.unit_cost,origin=excluded.origin,reference=excluded.reference",(data.sku,data.unit_cost,'purchase','Cadastro manual'))
        product_history(c,u['id'],data.sku,'manual_create',{'after':{'barcode':data.barcode,'name':data.name.strip(),'price':data.price,'stock':data.stock,'source':source}})
        audit(c,u['id'],'product_created',{'sku':data.sku,'source':source})
    return {'created':True,'sku':data.sku}
@app.put('/api/catalog/{sku}')
def product_update(sku:str,data:ProductEdit,u=Depends(require('catalog'))):
    with connection(True) as c:
        old=c.execute('SELECT * FROM products WHERE sku=? AND deleted=0',(sku,)).fetchone()
        if not old: fail('Produto inexistente',404)
        if data.barcode and c.execute('SELECT 1 FROM products WHERE barcode=? AND sku<>? AND deleted=0',(data.barcode,sku)).fetchone(): fail('Código de barras já cadastrado.',409)
        c.execute('UPDATE products SET barcode=?,name=?,price=? WHERE sku=?',(data.barcode,data.name.strip(),data.price,sku))
        fields=('barcode','name','subtitle','author','publisher','edition','publication_year','language','format','pages','category','keywords','description','supplier','location','min_stock','price')
        before={k:old[k] for k in fields}; after={k:getattr(data,k) if k!='name' else data.name.strip() for k in fields}
        c.execute('UPDATE products SET '+','.join(f'{k}=?' for k in fields)+' WHERE sku=?',tuple(after[k] for k in fields)+(sku,))
        if data.unit_cost is not None:
            c.execute("INSERT INTO product_costs(sku,unit_cost,origin,reference) VALUES (?,?,?,?) ON CONFLICT(sku) DO UPDATE SET unit_cost=excluded.unit_cost,origin=excluded.origin,reference=excluded.reference WHERE product_costs.fiscal_mills IS NULL",(sku,data.unit_cost,'purchase','Edição manual do catálogo'))
        product_history(c,u['id'],sku,'manual_update',{'before':before,'after':after})
        audit(c,u['id'],'product_updated',{'sku':sku,'before':before,'after':after})
    return {'ok':True}
@app.put('/api/catalog/{sku}/active')
def product_active(sku:str,active:bool,u=Depends(require('catalog'))):
    with connection(True) as c:
        old=c.execute('SELECT active FROM products WHERE sku=? AND deleted=0',(sku,)).fetchone()
        if not old: fail('Produto inexistente',404)
        if active and c.execute('SELECT 1 FROM catalog_holds WHERE sku=?',(sku,)).fetchone(): fail('Produto bloqueado. Importe saldo e preço conferidos no ERP antes de reativar.')
        c.execute('UPDATE products SET active=? WHERE sku=? AND deleted=0',(int(active),sku))
        product_history(c,u['id'],sku,'activation' if active else 'deactivation',{'before':{'active':old['active']},'after':{'active':int(active)}})
        audit(c,u['id'],'product_visibility',{'sku':sku,'active':active})
    return {'ok':True}
@app.delete('/api/catalog/{sku}')
def product_delete(sku:str,u=Depends(require('catalog'))):
    with connection(True) as c:
        old=c.execute('SELECT * FROM products WHERE sku=? AND deleted=0',(sku,)).fetchone()
        if not old: fail('Produto inexistente',404)
        if c.execute('SELECT 1 FROM catalog_holds WHERE sku=?',(sku,)).fetchone(): c.execute('DELETE FROM catalog_holds WHERE sku=?',(sku,))
        c.execute('UPDATE products SET active=0,deleted=1 WHERE sku=?',(sku,))
        product_history(c,u['id'],sku,'logical_delete',{'before':{'active':old['active'],'deleted':0},'after':{'active':0,'deleted':1}})
        audit(c,u['id'],'product_deleted',{'sku':sku,'preserved_history':True})
    return {'ok':True}
@app.get('/api/catalog/{sku}/history')
def product_history_list(sku:str,u=Depends(require('catalog'))):
    with connection() as c:
        if not c.execute('SELECT 1 FROM products WHERE sku=?',(sku,)).fetchone() and not c.execute('SELECT 1 FROM product_history WHERE sku=?',(sku,)).fetchone(): fail('Produto inexistente',404)
        return [dict(r) for r in c.execute('SELECT h.*,u.username FROM product_history h LEFT JOIN users u ON u.id=h.user_id WHERE h.sku=? ORDER BY h.id DESC LIMIT 200',(sku,))]
@app.get('/api/catalog/snapshot')
def initial_snapshot(u=Depends(require('catalog'))):
    with connection() as c:
        x=c.execute("SELECT value FROM settings WHERE key='initial_marketup_snapshot'").fetchone()
        return {'summary':json.loads(x[0]) if x else None,'holds':[dict(r) for r in c.execute('SELECT h.*,p.name FROM catalog_holds h JOIN products p ON p.sku=h.sku')],'consignment':[dict(r) for r in c.execute("SELECT * FROM marketup_snapshot WHERE location='Consignação' ORDER BY name")]}
@app.get('/api/cash')
def cash(u=Depends(require('cash'))): return till.context(u['id'],u['terminal_code'])['current']
@app.get('/api/cash/context')
def cash_context(u=Depends(require('cash'))): return till.context(u['id'],u['terminal_code'])
@app.post('/api/cash/open')
def open_cash(data:CashCount,u=Depends(require('cash'))): return till.open_register(data,u)
@app.post('/api/cash/close')
def close_cash(data:CashCount,u=Depends(require('cash'))):
    result=till.close_register(data,u)
    from .durability import process,health
    result['protection']=process('close',result['register_id'])
    try:
        till.run_audit()
        from .marketup_auto import scan
        scan()
        from .connectivity import check
        check(force=True)
    except Exception: logging.exception('Conferência após fechamento pendente')
    result['integration']=health()
    from .connectivity import status as network_status
    result['connectivity']=network_status()
    return result
@app.post('/api/cash/recount')
def recount_cash(data:CashCount,u=Depends(require('cash'))): return till.recount(data,u)
@app.get('/api/cash/movements')
def cash_movements(u=Depends(require('cash'))): return till.movements(u)
@app.post('/api/cash/movements')
def cash_move(data:CashMovement,u=Depends(require('cash'))): return till.move(data,u)
@app.get('/api/cash/audit')
def cash_audit(u=Depends(require('reports'))): return till.audit_status(True)
@app.get('/api/stock/history')
def stock_history(sku:str|None=None,u=Depends(require('reports'))):
    from .stock import history
    with connection() as c: return history(c,sku)
@app.get('/api/cash/history')
def cash_history(u=Depends(require('reports'))): return till.history()
@app.get('/api/sellers')
def sellers(u=Depends(require('sell'))):
    with connection() as c:
        return [{'id':r['id'],'username':r['username']} for r in c.execute('SELECT u.id,u.username,r.permissions FROM users u JOIN roles r ON r.name=u.role WHERE u.active=1 ORDER BY u.username') if 'sell' in json.loads(r['permissions'])]
@app.post('/api/mobile/preflight')
def mobile_preflight(u=Depends(require('sell'))):
    from .mobile import check_mobile
    return check_mobile(u)
@app.post('/api/sales')
def sell(data:Sale,u=Depends(require('sell'))):
    if u.get('mobile'):
        with connection() as c:
            existing=c.execute('SELECT 1 FROM sales WHERE id=?',(data.id,)).fetchone()
        if not existing:
            from .mobile import check_mobile
            check_mobile(u)
    result=checkout(data,u)
    from .durability import process
    result['protection']=process('sale',data.id)
    return result
@app.get('/api/sales')
def sales(u=Depends(require('reports'))):
    with connection() as c: return [dict(r) for r in c.execute('SELECT s.id,s.created,s.total,s.mode,s.register_id,s.terminal_code,s.terminal_name,s.event_name,s.device_ip,s.terminal_mac,u.username,COALESCE(s.seller_name_snapshot,v.username) AS seller_name,COALESCE(s.customer_name_snapshot,c.name) AS customer_name,o.status,o.external_ref FROM sales s JOIN users u ON s.user_id=u.id LEFT JOIN users v ON v.id=s.seller_id LEFT JOIN customers c ON c.id=s.customer_id JOIN outbox o ON o.sale_id=s.id ORDER BY s.created DESC')]
@app.get('/api/sync/pending')
def pending(u=Depends(require('sync'))):
    with connection() as c:
        rows=[]
        for r in c.execute("SELECT s.id,s.created,s.total FROM sales s JOIN outbox o ON s.id=o.sale_id WHERE o.status='pending_manual'"):
            rows.append(dict(r)|{'lines':[dict(x) for x in c.execute('SELECT sku,name,quantity,unit_price,discount FROM lines WHERE sale_id=?',(r['id'],))],'payments':[dict(x) for x in c.execute('SELECT method,amount,installments FROM payments WHERE sale_id=?',(r['id'],))]})
        return rows
@app.post('/api/sync/{sale_id}/reconcile')
def reconcile(sale_id:str,data:Reconcile,u=Depends(require('sync'))):
    if cloud_mode:
        fail('Use a planilha de pedidos do MarketUP para comprovar a conciliação.',422)
    with connection(True) as c:
        if c.execute('SELECT 1 FROM outbox WHERE external_ref=? AND sale_id<>?',(data.external_ref,sale_id)).fetchone(): fail('Referência ERP já utilizada')
        if not c.execute("UPDATE outbox SET status='manual_confirmed',external_ref=?,updated=CURRENT_TIMESTAMP WHERE sale_id=? AND status='pending_manual'",(data.external_ref,sale_id)).rowcount: fail('Venda não está pendente')
        audit(c,u['id'],'manual_reconciliation',{'sale':sale_id,'ref':data.external_ref})
    return {'ok':True}
def update_status():
    try:
        p=DB.parent/'update-status.json'
        if not p.is_file():return {'state':'unconfigured','message':'Configure o canal na central de serviços do aplicativo.'}
        with p.open('rb') as f: raw=f.read(32769)
        if len(raw)>32768:raise ValueError('status inválido')
        d=json.loads(raw)
        return {k:str(d[k])[:500] for k in ('state','message','version') if k in d}
    except (OSError,ValueError,TypeError):return {'state':'error','message':'Status de atualizações indisponível.'}

@app.get('/api/status')
def status(u=Depends(current_user)):
    with connection() as c:
        last=c.execute("SELECT value FROM settings WHERE key='catalog_import'").fetchone()
        return {'updates':update_status(),'connectivity':__import__('pdv.connectivity',fromlist=['status']).status(),'protection':__import__('pdv.durability',fromlist=['health']).health(),'cash_audit':till.audit_status(),'mode':mode(c),'database':'online','marketup':'not_verified','connector':'marketup_export_evidence','cloud':cloud_mode,'last_import':last[0] if last else None,'pending':c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending_manual'").fetchone()[0],'confirmed':c.execute("SELECT COUNT(*) FROM outbox WHERE status='manual_confirmed'").fetchone()[0]}
@app.get('/api/roles')
def roles(u=Depends(require('users'))):
    with connection() as c: return [dict(r)|{'permissions':json.loads(r['permissions'])} for r in c.execute('SELECT * FROM roles')]
@app.post('/api/roles')
def save_role(data:Role,u=Depends(require('users'))):
    if u['role']!='Administrador': fail('Apenas administrador pode gerenciar perfis',403)
    if data.name=='Administrador' or (data.name=='Operador' and set(data.permissions)!={'sell','cash'}) or 'users' in data.permissions or not set(data.permissions)<=set(PERMISSIONS): fail('Perfil protegido ou permissões inválidas',422)
    if ('sell' in data.permissions or 'members_receive' in data.permissions) and 'cash' not in data.permissions: fail('O perfil de vendas precisa de permissão de caixa',422)
    with connection(True) as c:
        if 'cash' not in data.permissions and c.execute('SELECT 1 FROM registers r JOIN users u ON u.id=r.user_id WHERE r.closed IS NULL AND u.role=?',(data.name,)).fetchone(): fail('Feche os caixas desse perfil antes de retirar a permissão')
        c.execute('INSERT INTO roles VALUES (?,?) ON CONFLICT(name) DO UPDATE SET permissions=excluded.permissions',(data.name,json.dumps(sorted(set(data.permissions))))); audit(c,u['id'],'role_save',data.model_dump())
    return {'ok':True}
@app.get('/api/users')
def users(u=Depends(require('users'))):
    with connection() as c: return [dict(r) for r in c.execute("SELECT id,username,role,active,full_name,CASE WHEN cpf IS NULL THEN NULL ELSE '***.***.***-'||substr(cpf,-2) END AS cpf_masked FROM users")]
@app.post('/api/users')
def add_user(data:User,u=Depends(require('users'))):
    if u['role']!='Administrador': fail('Apenas administrador pode gerenciar usuários',403)
    with connection(True) as c:
        if data.role=='Administrador' and u['role']!='Administrador': fail('Apenas administrador pode conceder esse perfil',403)
        if not c.execute('SELECT 1 FROM roles WHERE name=?',(data.role,)).fetchone(): fail('Perfil inexistente',422)
        if c.execute('SELECT 1 FROM users WHERE username=?',(data.username,)).fetchone(): fail('Usuário já existe')
        c.execute('INSERT INTO users(username,password,role) VALUES (?,?,?)',(data.username,hash_password(data.password),data.role)); audit(c,u['id'],'user_create',{'username':data.username,'role':data.role})
    return {'ok':True}
@app.put('/api/users/{uid}')
def update_user(uid:int,data:UserUpdate,u=Depends(require('users'))):
    if u['role']!='Administrador': fail('Apenas administrador pode gerenciar usuários',403)
    with connection(True) as c:
        old=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not old: fail('Usuário inexistente',404)
        if uid==u['id']: fail('Não altere seu próprio perfil nesta tela')
        if (old['role']=='Administrador' or data.role=='Administrador') and u['role']!='Administrador': fail('Perfil protegido',403)
        if not c.execute('SELECT 1 FROM roles WHERE name=?',(data.role,)).fetchone(): fail('Perfil inexistente',422)
        if c.execute('SELECT 1 FROM registers WHERE user_id=? AND closed IS NULL',(uid,)).fetchone() and (not data.active or data.role!=old['role']): fail('Feche o caixa do operador antes de alterar seu acesso')
        if old['role']=='Administrador' and old['active'] and (not data.active or data.role!='Administrador') and c.execute("SELECT COUNT(*) FROM users WHERE role='Administrador' AND active=1").fetchone()[0]<=1: fail('Mantenha um administrador ativo')
        c.execute('UPDATE users SET role=?,active=?,password=? WHERE id=?',(data.role,int(data.active),hash_password(data.password) if data.password else old['password'],uid)); c.execute('DELETE FROM sessions WHERE user_id=?',(uid,)); audit(c,u['id'],'user_update',{'id':uid,'role':data.role,'active':data.active})
    return {'ok':True}
from pydantic import BaseModel, Field
class Identity(BaseModel):
    full_name: str = Field(min_length=3,max_length=200)
    cpf: str = Field(min_length=11,max_length=20)
class ERPCheck(BaseModel):
    reference: str = Field(min_length=1,max_length=180)
    filename: str = Field(min_length=1,max_length=255)
@app.put('/api/users/{uid}/identity')
def user_identity(uid:int,data:Identity,u=Depends(require('users'))):
    if u['role']!='Administrador':fail('Apenas administrador',403)
    from .commerce import Customer
    try:cpf=Customer.valid_cpf(data.cpf)
    except ValueError:fail('CPF inválido',422)
    with connection(True) as c:
        if not c.execute('UPDATE users SET full_name=?,cpf=? WHERE id=?',(data.full_name.strip(),cpf,uid)).rowcount:fail('Usuário inexistente',404)
        audit(c,u['id'],'user_identity_update',{'id':uid})
    return {'ok':True}
@app.post('/api/sync/stock-check')
def stock_check(data:ERPCheck,u=Depends(require('sync'))):
    from .durability import record_erp
    return record_erp(data.reference,data.filename,u)
@app.get('/api/protection')
def protection_status(u=Depends(current_user)):
    from .durability import health
    return health()
@app.get('/api/connectivity')
def connectivity_status(u=Depends(current_user)):
    from .connectivity import status
    return status()
@app.post('/api/connectivity/check')
def connectivity_check(u=Depends(require('sync'))):
    from .connectivity import check
    from .durability import retry
    from .marketup_auto import scan
    result=check(force=True)
    retry()
    scan()
    return result
@app.get('/api/drive/delivery')
def drive_status(u=Depends(require(('reports','sync','backup')))):
    from .drive_delivery import status as delivery_status
    return delivery_status()


@app.get('/api/audit')
def audits(u=Depends(require('reports'))):
    with connection() as c: return [dict(r) for r in c.execute("SELECT * FROM audit WHERE (? OR event NOT IN ('product_cost','product_cost_migration','profit_config')) ORDER BY id DESC LIMIT 200",(int('profit_view' in u['permissions'] or 'profit_admin' in u['permissions']),))]
@app.post('/api/backup')
def backup(u=Depends(require('backup'))):
    target=DB.parent/'backups'; target.mkdir(exist_ok=True)
    path=target/f'pdv-{int(time.time())}-{secrets.token_hex(3)}.sqlite3'
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    from .durability import snapshot, sha
    from .drive_delivery import configured, backup_replica
    snapshot(path)
    replica = backup_replica(path, sha(path)) if configured() else 'not_configured'
    with connection(True) as c: audit(c,u['id'],'backup',{'file':path.name})
    return {'file':path.name,'location':'Backups no servidor do PDV','drive':replica}

@app.get('/api/site/search')
def site_search(q:str,u=Depends(require('sell'))):
    from .site import lookup
    if not 1<=len(q.strip())<=100: fail('Consulta inválida',422)
    return lookup(q.strip())

from .commerce import routes
app.include_router(routes(require))
from .exports import routes as export_routes
app.include_router(export_routes(require))
from .profit import routes as profit_routes
app.include_router(profit_routes(require))
from .receivables import routes as receivable_routes
app.include_router(receivable_routes(require))
from .consignment import routes as consignment_routes
app.include_router(consignment_routes(require))

# Built frontend served from same origin; no separate Vite server needed.
from fastapi.staticfiles import StaticFiles
import sys
webroot=Path(os.environ.get("PDV_WEB",str(Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parents[2])) / "frontend" / "dist")))
if webroot.is_dir():
    app.mount("/",StaticFiles(directory=webroot,html=True),name="frontend")
