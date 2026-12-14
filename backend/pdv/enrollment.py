"""Single-use, terminal-bound enrollment codes; public enrollment never grants management."""
import hashlib, secrets, time, re, json
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, ConfigDict
from .db import connection, hash_password
from .passwords import validate_password
from .service import audit, fail
from .recovery import limit
from .terminals import get
from .commerce import Customer
SCHEMA='''CREATE TABLE IF NOT EXISTS operator_invites(digest TEXT PRIMARY KEY, terminal_code TEXT NOT NULL REFERENCES terminals(code), expires INTEGER NOT NULL, created_by INTEGER NOT NULL REFERENCES users(id), used_by INTEGER REFERENCES users(id), revoked INTEGER NOT NULL DEFAULT 0);'''
def digest(code):return hashlib.sha256(code.strip().encode()).hexdigest()
class Invite(BaseModel):
    terminal_code:str=Field(pattern=r'^[A-Z0-9_-]{2,30}$')
    hours:int=Field(default=8,ge=1,le=24)
class Enrollment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    code:str=Field(min_length=20,max_length=100)
    username:str=Field(pattern=r'^[A-Za-z0-9_.-]{3,40}$')
    full_name:str=Field(min_length=3,max_length=200)
    cpf:str=Field(min_length=11,max_length=14)
    password:str
    @field_validator('password')
    @classmethod
    def pw(cls,v):return validate_password(v)
    @field_validator('cpf')
    @classmethod
    def cpf_valid(cls,v):
        result=Customer.valid_cpf(v)
        if not result:raise ValueError('CPF obrigatório')
        return result
    @field_validator('full_name')
    @classmethod
    def name(cls,v):
        if len(v.strip())<3:raise ValueError('Nome obrigatório')
        return v.strip()
def router(require):
    r=APIRouter(prefix='/api')
    @r.post('/enrollment/invite')
    def invite(d:Invite,u=Depends(require('users'))):
        if u['role']!='Administrador':fail('Apenas administrador',403)
        code=secrets.token_urlsafe(24);expires=int(time.time())+3600*d.hours
        with connection(True) as c:
            get(c,d.terminal_code)
            c.execute('INSERT INTO operator_invites(digest,terminal_code,expires,created_by) VALUES (?,?,?,?)',(digest(code),d.terminal_code,expires,u['id']))
            audit(c,u['id'],'operator_invite_created',{'terminal':d.terminal_code,'expires':expires})
        return {'code':code,'terminal_code':d.terminal_code,'expires':expires}
    @r.post('/enrollment/register')
    def register(d:Enrollment,request:Request):
        now=int(time.time());error=None;result=None
        with connection(True) as c:
            ip=request.client.host if request.client else 'unknown'
            allowed=limit(c,'enroll:global',now,60,900) and limit(c,'enroll:'+ip,now,10,900)
            row=c.execute('SELECT * FROM operator_invites WHERE digest=? AND used_by IS NULL AND revoked=0 AND expires>?',(digest(d.code),now)).fetchone() if allowed else None
            if not allowed:error=('Muitas tentativas. Aguarde 15 minutos.',429)
            elif not row:error=('Convite inválido, utilizado ou vencido.',403)
            else:
                get(c,row['terminal_code'])
                role=c.execute("SELECT permissions FROM roles WHERE name='Operador'").fetchone()
                if not role or set(json.loads(role[0]))!={'sell','cash'}:error=('Perfil Operador alterado. Solicite conferência administrativa.',409)
                elif c.execute('SELECT 1 FROM users WHERE lower(username)=lower(?) OR cpf=?',(d.username,d.cpf)).fetchone():error=('Cadastro já existente. Procure a administração.',409)
                else:
                    uid=c.execute("INSERT INTO users(username,password,role,full_name,cpf) VALUES (?,?,'Operador',?,?) RETURNING id",(d.username,hash_password(d.password),d.full_name,d.cpf)).fetchone()[0]
                    c.execute('UPDATE operator_invites SET used_by=? WHERE digest=?',(uid,row['digest']))
                    c.execute('INSERT INTO enrolled_operator_terminals VALUES (?,?)',(uid,row['terminal_code']))
                    audit(c,uid,'operator_enrolled',{'terminal':row['terminal_code'],'authorized_by':row['created_by']})
                    result={'username':d.username,'terminal_code':row['terminal_code'],'role':'Operador'}
        if error:fail(*error)
        return result
    return r
