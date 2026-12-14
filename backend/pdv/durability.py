"""Durable local jobs, immutable closing archives, and explicit reconciliation evidence."""
import hashlib, io, json, os, sqlite3, tempfile, threading, zipfile, shutil
from datetime import datetime, timezone, timedelta
from pathlib import Path
from . import db, drive_delivery
from .db import connection
from .service import audit, mode, fail
from .exports import weekly, TZ
from .marketup_auto import atomic, status as draft_status

SCHEMA='''CREATE TABLE IF NOT EXISTS durability_jobs(
 kind TEXT NOT NULL CHECK(kind IN ('sale','close')), ref TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending', filename TEXT, sha256 TEXT, report TEXT, report_sha256 TEXT,
 drive_state TEXT NOT NULL DEFAULT 'pending', backup_drive_state TEXT NOT NULL DEFAULT 'pending', error TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
 completed TEXT, PRIMARY KEY(kind,ref));
CREATE TABLE IF NOT EXISTS erp_stock_checks(id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
 file_sha256 TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id), checked TEXT DEFAULT CURRENT_TIMESTAMP,
 week TEXT NOT NULL, pending_count INTEGER NOT NULL);
'''
LOCK=threading.RLock()
def enqueue(c,kind,ref):
    c.execute('INSERT INTO durability_jobs(kind,ref) VALUES (?,?) ON CONFLICT(kind,ref) DO NOTHING',(kind,str(ref)))
def root():return db.DB.parent/'recovery'
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def now_local():return datetime.now(TZ)
def week_start(day):return day-timedelta(days=day.weekday())
def drive_folder():
    value=os.environ.get('PDV_REPORTS_DRIVE_DIR','').strip()
    cfg=db.DB.parent/'reports-drive-folder.txt'
    if not value and cfg.is_file():
        try:value=cfg.read_text(encoding='utf8').strip()
        except OSError:return None
    return Path(value).expanduser() if value else None

def backup_key_path():
    value=os.environ.get('PDV_BACKUP_KEY_FILE','').strip()
    cfg=db.DB.parent/'backup-key-path.txt'
    if not value and cfg.is_file():
        try:value=cfg.read_text(encoding='utf8').strip()
        except OSError:pass
    return value

def encrypted_backup_copy(path,digest,folder):
    """Optional cloud replica; never upload a raw database or store its key in Drive."""
    key_path=backup_key_path()
    if not key_path:return 'local_only_no_key'
    if folder is None or not folder.is_dir():return 'copy_pending'
    try:
        from cryptography.fernet import Fernet
        key=Path(key_path).expanduser().resolve();dest=folder.resolve()
        if key.is_relative_to(dest):return 'key_in_drive_rejected'
        cipher=Fernet(key.read_bytes().strip())
        target=dest/(path.name+'.fernet')
        if not target.exists():atomic(target,cipher.encrypt(path.read_bytes()))
        if hashlib.sha256(cipher.decrypt(target.read_bytes())).hexdigest()!=digest:return 'copy_conflict'
        return 'copied_local_cloud_unverified'
    except Exception:return 'copy_pending'

def snapshot(path):
    fd,tmp=tempfile.mkstemp(dir=path.parent);os.close(fd)
    try:
        # SQLite backup can inherit the source WAL mode. Close the destination
        # and checkpoint it before publishing a self-contained database file.
        dst=sqlite3.connect(tmp)
        try:
            with connection() as src:src.backup(dst)
            dst.execute('DELETE FROM sessions');dst.commit()
            dst.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            if dst.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower()!='delete':raise ValueError('Backup não autônomo')
            if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Backup com falha de integridade')
        finally:dst.close()
        check=sqlite3.connect(Path(tmp).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            if check.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Backup não pode ser reaberto')
        finally:check.close()
        with open(tmp,'rb') as f:os.fsync(f.fileno())
        os.replace(tmp,path)
        if os.name!='nt':
            fd=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
    finally:
        for name in (tmp,tmp+'-wal',tmp+'-shm',tmp+'-journal'):
            if os.path.exists(name):os.unlink(name)

def closing_report(path,ref):
    from .cash import totals
    with connection() as c:
        c.execute('BEGIN')
        reg=c.execute('SELECT * FROM registers WHERE id=? AND closed IS NOT NULL',(ref,)).fetchone()
        if not reg:raise ValueError('Caixa sem fechamento confirmado')
        day=datetime.fromisoformat(reg['closed']).replace(tzinfo=timezone.utc).astimezone(TZ).date()
        start=datetime.fromisoformat(reg['opened']).replace(tzinfo=timezone.utc).astimezone(TZ).date()
        data,info=weekly(c,start,day,register_id=reg['id'])
        cash=totals(c,reg)
        details={'register_id':reg['id'],'opened_utc':reg['opened'],'closed_utc':reg['closed'],'counted':reg['counted'],'difference':reg['counted']-cash['expected'],**cash,'daily_manifest':info,'terminal_code':reg['terminal_code'],'terminal_name':reg['terminal_name'],'event_name':reg['event_name'],'opening_ip':reg['opening_ip'],'closing_ip':reg['closing_ip'],'terminal_mac':reg['terminal_mac'],'note':'Somente vendas deste caixa; estoque global, não somar com consolidado.'}
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('relatorio-diario.zip',data);z.writestr('fechamento.json',json.dumps(details,ensure_ascii=False,indent=2))
        raw=out.getvalue()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.testzip():raise ValueError('ZIP inválido')
    atomic(path,raw)

def closing_files(report_path):
    """Derive separate stable Excel/OFX files from the immutable closing archive."""
    with zipfile.ZipFile(report_path) as outer:
        with zipfile.ZipFile(io.BytesIO(outer.read('relatorio-diario.zip'))) as inner:
            return {report_path.stem+'-'+name:inner.read(name) for name in ('vendas_reconciliacao.xlsx','vendas_brutas.ofx','vendas_pendentes_revisao.xlsx')}
def copy_verified(target,raw):
    expected=hashlib.sha256(raw).hexdigest()
    if target.exists() and sha(target)!=expected:raise OSError('Arquivo existente divergente; revisão necessária')
    if not target.exists():atomic(target,raw)
    if sha(target)!=expected:raise OSError('Cópia não confere')

def process(kind,ref):
    ref=str(ref)
    with LOCK:
        with connection() as c:
            job=c.execute('SELECT * FROM durability_jobs WHERE kind=? AND ref=?',(kind,ref)).fetchone()
            m=mode(c)
        if not job:return {'state':'pending','message':'Fila de proteção ainda não localizada'}
        folder=root()
        key=hashlib.sha256((kind+':'+ref).encode()).hexdigest()[:24]
        name=f'{m}-{kind}-{key}.sqlite3';path=folder/name
        report=f'FEPI-{m}-fechamento-{ref}-{key}.zip' if kind=='close' else None
        try:
            folder.mkdir(mode=0o700,parents=True,exist_ok=True)
            if job['state']!='done' or not path.is_file() or sha(path)!=job['sha256']:
                snapshot(path)
            digest=sha(path)
            report_hash=None;drive_state='not_applicable'
            if m == 'demo':
                replica = 'demo'
            elif drive_delivery.configured():
                replica = drive_delivery.backup_replica(path, digest)
            else:
                replica = encrypted_backup_copy(path,digest,drive_folder())
            if report:
                rp=folder/report
                if not rp.is_file() or job['report_sha256']!=sha(rp):closing_report(rp,ref)
                report_hash=sha(rp)
                separate=closing_files(rp)
                for filename,raw in separate.items():copy_verified(folder/filename,raw)
                drive_state='not_configured'
                dest=drive_folder() if m!='demo' else None
                if m != 'demo' and drive_delivery.configured():
                    try:
                        drive_delivery.queue(report, 'report', rp.read_bytes(), str(ref))
                        for filename, raw in separate.items():
                            drive_delivery.queue(filename, 'report', raw, str(ref))
                        drive_state = 'queued'
                    except (OSError, sqlite3.Error, drive_delivery.DriveIssue):
                        drive_state = 'copy_pending'
                elif dest is not None:
                    try:
                        if not dest.is_dir():raise OSError('Pasta sincronizada indisponível')
                        copy_verified(dest/report,rp.read_bytes())
                        for filename,raw in separate.items():copy_verified(dest/filename,raw)
                        drive_state='copied_local_cloud_unverified'
                    except OSError:drive_state='copy_pending'
                elif m=='demo':drive_state='demo'
            with connection(True) as c:
                c.execute("UPDATE durability_jobs SET state='done',filename=?,sha256=?,report=?,report_sha256=?,drive_state=?,backup_drive_state=?,error=NULL,completed=COALESCE(completed,CURRENT_TIMESTAMP) WHERE kind=? AND ref=?",(name,digest,report,report_hash,drive_state,replica,kind,ref))
            return {'state':'done','message':'Backup local verificado.'+(' Relatório de fechamento gerado.' if report else ''),'drive':drive_state,'backup_drive':replica,'report':report}
        except Exception as e:
            # Sale/closing already committed; never pretend it failed or repeat the transaction.
            try:
                with connection(True) as c:c.execute("UPDATE durability_jobs SET state='pending',error=? WHERE kind=? AND ref=?",(type(e).__name__,kind,ref))
            except sqlite3.Error:pass  # original durable job stays pending if disk is full
            return {'state':'pending','message':'Registro salvo no banco. Backup/relatório pendente; haverá nova tentativa.'}

def retry():
    folder=drive_folder()
    direct=drive_delivery.configured()
    ready=direct or bool(folder and folder.is_dir())
    key=bool(backup_key_path())
    with connection() as c:
        jobs=list(c.execute("""SELECT kind,ref FROM durability_jobs WHERE state='pending'
            OR (? AND kind='close' AND (drive_state IN ('copy_pending','not_configured') OR
                (? AND drive_state='copied_local_cloud_unverified')))
            OR (? AND (backup_drive_state IN ('pending','copy_pending','local_only_no_key') OR
                (? AND backup_drive_state='copied_local_cloud_unverified')))
            ORDER BY CASE WHEN state='pending' THEN 0 ELSE 1 END,created LIMIT 20""",(ready,direct,ready and key,direct)))
    for j in jobs:process(j['kind'],j['ref'])

def record_erp(reference,filename,u):
    """Operator attestation, not API confirmation. Require original proof file in dedicated folder."""
    if not reference.strip() or len(reference)>180 or Path(filename).name!=filename:fail('Informe referência e arquivo de evidência válidos',422)
    p=db.DB.parent/'marketup'/'comprovantes'/filename
    if not p.is_file() or p.is_symlink():fail('Coloque o comprovante exportado do ERP na pasta marketup/comprovantes',422)
    if p.stat().st_size>30_000_000:fail('Comprovante acima de 30 MB',422)
    h=sha(p)
    from .cash import run_audit
    findings=run_audit()
    with connection(True) as c:
        if mode(c)=='demo':fail('Conferência real indisponível em demonstração')
        pending=c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending_manual'").fetchone()[0]
        from .consignment import pending as pending_consignment
        if findings or pending or pending_consignment(c):fail('Há divergências ou baixas pendentes. Concilie antes de confirmar a semana.')
        if c.execute('SELECT 1 FROM erp_stock_checks WHERE file_sha256=? OR reference=?',(h,reference.strip())).fetchone():fail('Evidência ou referência já registrada; não reutilize em outra semana.')
        c.execute('INSERT INTO erp_stock_checks(reference,file_sha256,user_id,week,pending_count) VALUES (?,?,?,?,?)',(reference.strip(),h,u['id'],str(week_start(now_local().date())),pending))
        audit(c,u['id'],'erp_stock_attested',{'ref':reference.strip(),'sha256':h})
    return health()

def health():
    today=now_local().date();week=week_start(today)
    with connection() as c:
        last=c.execute('SELECT * FROM erp_stock_checks ORDER BY id DESC LIMIT 1').fetchone()
        close=c.execute("SELECT d.*,r.closed AS closed_at FROM durability_jobs d JOIN registers r ON CAST(d.ref AS INTEGER)=r.id WHERE d.kind='close' ORDER BY r.closed DESC,r.id DESC LIMIT 1").fetchone()
        last_backup=c.execute("SELECT * FROM durability_jobs WHERE state='done' ORDER BY completed DESC,kind,ref LIMIT 1").fetchone()
        copy_pending=c.execute("SELECT COUNT(*) FROM durability_jobs WHERE kind='close' AND drive_state IN ('pending','copy_pending','not_configured')").fetchone()[0]
        replica_pending=c.execute("SELECT COUNT(*) FROM durability_jobs WHERE backup_drive_state IN ('pending','copy_pending','copy_conflict','key_in_drive_rejected')").fetchone()[0]
        pending=c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending_manual'").fetchone()[0]
        from .consignment import pending as pending_consignment
        cons=bool(pending_consignment(c))
        jobs=c.execute("SELECT COUNT(*) FROM durability_jobs WHERE state!='done'").fetchone()[0]
        audit_state=dict(c.execute("SELECT key,value FROM settings WHERE key IN ('cash_audit_last','cash_audit_error')"))
        findings=c.execute('SELECT COUNT(*) FROM cash_findings WHERE active=1').fetchone()[0]
    verified=False
    if close and close['report'] and close['state']=='done':
        try:verified=sha(root()/close['report'])==close['report_sha256']
        except OSError:pass
    backup_verified=False
    if last_backup and last_backup['filename']:
        try:backup_verified=sha(root()/last_backup['filename'])==last_backup['sha256']
        except OSError:pass
    try:free_mb=shutil.disk_usage(db.DB.parent).free//(1024*1024)
    except OSError:free_mb=None
    close_date=datetime.fromisoformat(close['closed_at']).replace(tzinfo=timezone.utc).astimezone(TZ).date() if close else None
    fresh=False
    if last:
        age=(today-datetime.fromisoformat(last['checked']).replace(tzinfo=timezone.utc).astimezone(TZ).date()).days
        fresh=0<=age<=7
    audit_ok=False
    if audit_state.get('cash_audit_last') and not audit_state.get('cash_audit_error'):
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(audit_state['cash_audit_last']).replace(tzinfo=timezone.utc)).total_seconds()
        audit_ok=0<=age<=600 and findings==0
    last_sunday=today-timedelta(days=(today.weekday()+1)%7)
    last_check_date=datetime.fromisoformat(last['checked']).replace(tzinfo=timezone.utc).astimezone(TZ).date() if last else None
    due=not last_check_date or last_check_date<last_sunday
    overdue=False
    erp_ok=fresh and audit_ok and not pending and not cons
    return {'backup_pending':jobs,'backup_verified':backup_verified,'last_backup':last_backup['completed'] if last_backup else None,'disk_free_mb':free_mb,'drive_copy_pending':copy_pending,'backup_replica_pending':replica_pending,'backup_replica_state':last_backup['backup_drive_state'] if last_backup else None,'daily_report_date':str(close_date) if close_date else None,'daily_report_verified':verified,'daily_report':close['report'] if close else None,'drive_state':close['drive_state'] if close else 'no_report','last_stock_check':last['checked'] if last else None,'stock_attestation_current':erp_ok,'audit_ok':audit_ok,'pending_erp':pending,'consignment_pending':cons,'reminder':due or overdue,'reminder_message':'Conferência dominical do MarketUP pendente.' if due or overdue else None,'message':(f'Relatório local de {close_date} verificado. ' if verified else 'Relatório diário ainda não verificado. ')+('Última conferência de estoque declarada pelo responsável está em dia; ERP não consultado diretamente.' if erp_ok else 'Não foi possível confirmar atualização de estoque em dia; verifique as pendências.'),'draft':draft_status()['state']}
