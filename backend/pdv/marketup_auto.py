"""Prepare review drafts from a locally delivered original MarketUP XLSX. No ERP writes."""
import base64, json, os, tempfile, time
from datetime import datetime, timezone
from fastapi import HTTPException
from . import db
from .db import connection
from .exports import StockTemplate, stock_template, check_sales
from .service import mode, audit
MAX_AGE=24*3600

def paths():
    base=db.DB.parent/'marketup';return base,base/'entrada',base/'revisao'

def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=f.name;f.write(data);f.flush();os.fsync(f.fileno())
    try:os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)

def status():
    base,inbox,out=paths()
    result={'entrada':str(inbox),'revisao':str(out),'state':'aguardando_modelo','message':'Coloque um único XLSX original e recente do Estoque Padrão na pasta entrada.'}
    try:result.update(json.loads((base/'status.json').read_text()))
    except (OSError,ValueError):pass
    return result

def scan():
    with connection(True) as c:
        if mode(c)!='contingencia':return {'state':'demo','message':'Automação real indisponível em demonstração.'}
        base,inbox,out=paths()
        for p in (base,inbox,out):p.mkdir(mode=0o700,parents=True,exist_ok=True)
        now=datetime.now(timezone.utc).isoformat()
        def save(state,message,**extra):
            value=dict(state=state,message=message,checked_utc=now,entrada=str(inbox),revisao=str(out),**extra)
            atomic(base/'status.json',json.dumps(value,ensure_ascii=False,indent=2).encode())
            return value
        if not c.execute("SELECT 1 FROM outbox WHERE status='pending_manual'").fetchone():return save('sem_pendencias','Nenhuma venda pendente. Rascunhos anteriores não devem ser usados.')
        files=[p for p in inbox.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower()=='.xlsx' and not p.name.startswith(('~$','.'))]
        if len(files)!=1:return save('aguardando_modelo','Mantenha exatamente um XLSX original na entrada. Não use rascunhos anteriores.')
        file=files[0]
        try:
            st=file.stat();age=time.time()-st.st_mtime
            if age>MAX_AGE or age< -300:return save('modelo_antigo','Arquivo local com mais de 24 horas ou data inválida. Exporte novamente no ERP.')
            if age<2:return save('aguardando_modelo','Arquivo recém-gravado; aguarde a próxima conferência.')
            if st.st_size>10_000_000:return save('bloqueado','Modelo excede 10 MB.')
            raw=file.read_bytes();end=file.stat()
            if (st.st_size,st.st_mtime_ns)!=(end.st_size,end.st_mtime_ns):return save('aguardando_modelo','Arquivo ainda sendo gravado.')
            check_sales(c,'0001-01-01 00:00:00','9999-12-31 23:59:59','contingencia')
            f=StockTemplate(filename=file.name,content=base64.b64encode(raw).decode())
            data,info=stock_template(c,f)
            if not info['count']:return save('sem_ajustes','Modelo conferido, nenhum ajuste proposto.')
            fingerprint=info['preview_hash'];name=f'RASCUNHO-NAO-IMPORTAR-{fingerprint[:20]}.xlsx'
            if not (out/name).exists():
                atomic(out/name,data);audit(c,None,'marketup_draft',{'file':name,'preview_hash':fingerprint,'count':info['count']})
            return save('revisao_necessaria','Rascunho preparado. NÃO importe diretamente. Reexportar/conferir o saldo real no ERP e confirmar pelo menu Exportações; nunca lançar a mesma baixa duas vezes.',original=file.name,draft=name,preview=info)
        except (HTTPException,ValueError,OSError) as e:
            return save('bloqueado',str(e.detail if isinstance(e,HTTPException) else e))
