"""Local password recovery by email; no secrets in database or audit. SMTP must be configured explicitly."""
import hashlib, os, re, secrets, smtplib, ssl, time, logging
from email.message import EmailMessage
from fastapi import BackgroundTasks, Depends, HTTPException, APIRouter
from pydantic import BaseModel, Field, field_validator
from .db import connection, hash_password
from .passwords import validate_password
from .service import audit, fail
SCHEMA='''CREATE TABLE IF NOT EXISTS recovery_contacts(user_id INTEGER PRIMARY KEY REFERENCES users(id), email TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recovery_tokens(user_id INTEGER PRIMARY KEY REFERENCES users(id), digest TEXT NOT NULL, expires INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS recovery_limits(key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);'''
GENERIC='Se a conta possuir e-mail de recuperação cadastrado e o serviço estiver configurado, um código será enviado.'
def smtp_config():
    # Credentials supplied only by local operator via environment. Never accept via web endpoint.
    host=os.getenv('PDV_SMTP_HOST','').strip(); user=os.getenv('PDV_SMTP_USER','').strip(); secret=os.getenv('PDV_SMTP_PASSWORD',''); sender=os.getenv('PDV_SMTP_FROM',user).strip()
    return (host,user,secret,sender) if host and user and secret and sender else None

def send_email(email,token):
    config=smtp_config()
    if not config:return
    host,user,secret,sender=config
    msg=EmailMessage();msg['From']=sender;msg['To']=email;msg['Subject']='PDV FEPI — recuperação de acesso';msg.set_content('Código de recuperação: '+token+'\nVálido por 10 minutos, para uso único. Digite no PDV local. Se não solicitou, ignore esta mensagem.')
    try:
        with smtplib.SMTP(host,587,timeout=10) as smtp:
            smtp.ehlo();smtp.starttls(context=ssl.create_default_context());smtp.ehlo();smtp.login(user,secret);smtp.send_message(msg)
    except Exception: logging.warning('Falha no envio de recuperação SMTP (sem credenciais ou códigos no log).')

def limit(c,key,now,max_count,seconds):
    c.execute('DELETE FROM recovery_limits WHERE expires<=?',(now,))
    row=c.execute('SELECT count FROM recovery_limits WHERE key=?',(key,)).fetchone()
    if row and row[0]>=max_count:return False
    c.execute('INSERT INTO recovery_limits VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1',(key,now+seconds));return True

def token_hash(token):return hashlib.sha256(token.encode()).hexdigest()
class Contact(BaseModel):
    email:str=Field(max_length=254)
    admin_password:str=Field(min_length=1,max_length=256)
    @field_validator('email')
    @classmethod
    def email_check(cls,v):
        v=v.strip()
        if v and not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',v):raise ValueError('E-mail inválido')
        return v
class RequestCode(BaseModel):
    username:str=Field(min_length=1,max_length=100)
class Reset(RequestCode):
    code:str=Field(min_length=16,max_length=100)
    password:str
    @field_validator('password')
    @classmethod
    def policy(cls,v):return validate_password(v)

def router(require):
    from .db import verify_password
    r=APIRouter(prefix='/api')
    @r.get('/recovery/contacts')
    def contacts(u=Depends(require('users'))):
        if u['role']!='Administrador':fail('Apenas administrador',403)
        with connection() as c:return {'smtp_configured':bool(smtp_config()),'users':[dict(x) for x in c.execute('SELECT u.id,u.username,r.email FROM users u LEFT JOIN recovery_contacts r ON r.user_id=u.id ORDER BY u.username')]}
    @r.put('/recovery/contacts/{uid}')
    def contact(uid:int,data:Contact,u=Depends(require('users'))):
        if u['role']!='Administrador':fail('Apenas administrador',403)
        now=int(time.time());error=None
        with connection(True) as c:
            allowed=limit(c,'contact:'+str(u['id']),now,10,300)
            pw=c.execute('SELECT password FROM users WHERE id=?',(u['id'],)).fetchone()
            if not allowed or not pw or not verify_password(data.admin_password,pw[0]):error=True
            elif not c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone():fail('Usuário inexistente',404)
            else:
                if data.email:c.execute('INSERT INTO recovery_contacts VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET email=excluded.email',(uid,data.email))
                else:c.execute('DELETE FROM recovery_contacts WHERE user_id=?',(uid,))
                c.execute('DELETE FROM recovery_tokens WHERE user_id=?',(uid,));audit(c,u['id'],'recovery_contact_changed',{'user_id':uid})
        if error:fail('Confirmação administrativa inválida ou temporariamente bloqueada',403)
        return {'ok':True}
    @r.post('/recovery/request')
    def request(data:RequestCode,tasks:BackgroundTasks):
        now=int(time.time());token=None;email=None
        with connection(True) as c:
            c.execute('DELETE FROM recovery_tokens WHERE expires<=?',(now,))
            global_ok=limit(c,'request-global',now,30,3600);user_ok=limit(c,'request:'+data.username.casefold(),now,3,900) if global_ok else False
            if global_ok and user_ok and smtp_config():
                row=c.execute('SELECT u.id,r.email FROM users u JOIN recovery_contacts r ON r.user_id=u.id WHERE u.username=? AND u.active=1',(data.username,)).fetchone()
                if row:
                    token=secrets.token_urlsafe(18);email=row['email'];c.execute('INSERT INTO recovery_tokens VALUES (?,?,?,0) ON CONFLICT(user_id) DO UPDATE SET digest=excluded.digest,expires=excluded.expires,attempts=0',(row['id'],token_hash(token),now+600))
        if token:tasks.add_task(send_email,email,token)
        return {'message':GENERIC}
    @r.post('/recovery/reset')
    def reset(data:Reset):
        now=int(time.time());ok=False
        with connection(True) as c:
            if limit(c,'reset-global',now,50,900):
                row=c.execute('SELECT t.*,u.username FROM recovery_tokens t JOIN users u ON u.id=t.user_id WHERE u.username=? AND u.active=1',(data.username,)).fetchone()
                if row and row['expires']>now and row['attempts']<5:
                    if secrets.compare_digest(row['digest'],token_hash(data.code.strip())):
                        c.execute('UPDATE users SET password=? WHERE id=?',(hash_password(data.password),row['user_id']));c.execute('DELETE FROM sessions WHERE user_id=?',(row['user_id'],));c.execute('DELETE FROM login_attempts WHERE username=?',(row['username'].casefold(),));c.execute('DELETE FROM recovery_tokens WHERE user_id=?',(row['user_id'],));audit(c,row['user_id'],'password_recovery_email',{});ok=True
                    else:c.execute('UPDATE recovery_tokens SET attempts=attempts+1 WHERE user_id=?',(row['user_id'],))
        if not ok:fail('Código inválido, vencido ou bloqueado. Solicite recuperação novamente.',400)
        return {'message':'Senha redefinida. Entre novamente.'}
    return r
