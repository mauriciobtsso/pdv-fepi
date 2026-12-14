"""Read-only HTTPS reachability; no credentials, no ERP writes or cloud receipt claims."""
import json, os, re, time, threading
from datetime import datetime, timezone
import httpx
from . import db
from .db import connection
from .service import mode, audit
from .durability import drive_folder
from .drive_delivery import configured as drive_configured

LOCK=threading.Lock()
HEALTHY_INTERVAL=3600
RETRY_INTERVAL=60

def marketup_url():
    host=os.environ.get('PDV_MARKETUP_HOST','').strip().lower()
    cfg=db.DB.parent/'marketup-host.txt'
    if not host and cfg.is_file():
        try:host=cfg.read_text(encoding='utf8').strip().lower()
        except OSError:pass
    if re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.marketup\.com',host):
        return 'https://'+host+'/',True
    return 'https://fepi.marketup.com/',True

def probe(url):
    try:
        # GET only, no redirect or authentication; no transmission of PDV data.
        with httpx.Client(timeout=httpx.Timeout(4.0),follow_redirects=False,trust_env=False) as client:
            with client.stream('GET',url) as r:
                return {'reachable':200<=r.status_code<400 or r.status_code in (401,403),'http_status':r.status_code,'responded':True}
    except httpx.HTTPError:
        return {'reachable':False,'http_status':None,'responded':False}

def status():
    with connection() as c:
        r=c.execute("SELECT value FROM settings WHERE key='connectivity_status'").fetchone()
    if not r:return {'state':'not_checked','alerts':['Conectividade ainda não verificada.']}
    s=json.loads(r[0]);age=time.time()-s['epoch']
    if age>3900:s['state']='stale';s['alerts']=['Último teste de conectividade desatualizado.']+s['alerts']
    return s

def check(force=False):
    if os.environ.get('PDV_CONNECTIVITY_DISABLED')=='1':return status()
    with LOCK:
        old=status()
        with connection() as c:
            if mode(c)=='demo':return {'state':'demo','alerts':[]}
        interval=HEALTHY_INTERVAL if old.get('state')=='reachable' else RETRY_INTERVAL
        if not force and time.time()-old.get('epoch',0)<interval:return old|{'recovery_detected':False}
        url,configured=marketup_url()
        internet=probe('https://www.google.com/generate_204')
        drive=probe('https://drive.google.com/')
        marketup=probe(url)
        connected=any(p['responded'] for p in (internet,drive,marketup))
        folder=drive_folder();folder_ok=drive_configured() or bool(folder and folder.is_dir())
        alerts=[]
        if not connected:alerts.append('Sem acesso externo verificado. Verifique a internet do computador. Vendas e backups locais continuam disponíveis.')
        if not drive['reachable']:alerts.append('Google Drive não acessível no teste HTTPS; cópias ficam pendentes de sincronização.')
        if not folder_ok:alerts.append('Nenhuma rota de envio ao Drive configurada.')
        if not marketup['reachable']:alerts.append('MarketUP não acessível; vendas permanecem na fila de conciliação.')
        if not configured:alerts.append('Domínio da FEPI no MarketUP não configurado; apenas site público testado.')
        healthy=connected and drive['reachable'] and marketup['reachable'] and folder_ok
        now=time.time()
        result={'state':'reachable' if healthy else 'degraded','epoch':now,'checked_utc':datetime.now(timezone.utc).isoformat(),'internet':connected,'drive_https':drive,'drive_folder_accessible':folder_ok,'marketup_https':marketup,'marketup_account_host_configured':configured,'cloud_sync_confirmed':False,'erp_authenticated':False,'alerts':alerts,'retry_after_seconds':HEALTHY_INTERVAL if healthy else RETRY_INTERVAL}
        recovered=bool(old.get('epoch')) and ((not old.get('internet') and connected) or (not old.get('drive_https',{}).get('reachable') and drive['reachable']) or (not old.get('marketup_https',{}).get('reachable') and marketup['reachable']) or (not old.get('drive_folder_accessible') and folder_ok))
        result['recovery_detected']=recovered
        with connection(True) as c:
            c.execute("INSERT INTO settings VALUES ('connectivity_status',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(result),))
            if recovered or old.get('state')!=result['state'] or old.get('alerts')!=alerts:audit(c,None,'connectivity_transition',{'state':result['state'],'alerts':alerts,'recovered':recovered})
        return result
