"""Logical tills in a shared database; MAC is a registered reference only."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
import re
from .db import connection
from .service import fail,audit
SCHEMA="""CREATE TABLE IF NOT EXISTS terminals(code TEXT PRIMARY KEY,name TEXT NOT NULL,event TEXT NOT NULL DEFAULT '',discount_bps INTEGER NOT NULL DEFAULT 0,mac TEXT,active INTEGER NOT NULL DEFAULT 1);
INSERT OR IGNORE INTO terminals(code,name) VALUES ('SEDE-01','Livraria — caixa principal');"""
def migrate(c):
    for table,fields in [('sessions',{'terminal_code':"TEXT NOT NULL DEFAULT 'SEDE-01'"}),('registers',{'terminal_code':"TEXT NOT NULL DEFAULT 'SEDE-01'",'terminal_name':'TEXT','event_name':'TEXT','event_discount_bps':'INTEGER NOT NULL DEFAULT 0','opening_ip':'TEXT','closing_ip':'TEXT','terminal_mac':'TEXT'}),('sales',{'terminal_code':"TEXT NOT NULL DEFAULT 'SEDE-01'",'terminal_name':'TEXT','event_name':'TEXT','event_discount_bps':'INTEGER NOT NULL DEFAULT 0','device_ip':'TEXT','terminal_mac':'TEXT'})]:
        existing={x[1] for x in c.execute(f'PRAGMA table_info({table})')}
        for k,v in fields.items():
            if k not in existing:c.execute(f'ALTER TABLE {table} ADD COLUMN {k} {v}')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS one_open_per_terminal ON registers(terminal_code) WHERE closed IS NULL')
def get(c,code):
    t=c.execute('SELECT * FROM terminals WHERE code=? AND active=1',(code,)).fetchone()
    if not t:fail('PDV inexistente ou desativado',422)
    return t
class Terminal(BaseModel):
    code:str=Field(min_length=2,max_length=30,pattern=r'^[A-Z0-9_-]+$')
    name:str=Field(min_length=2,max_length=100)
    event:str=Field(default='',max_length=160)
    discount_bps:int=Field(default=0,ge=0,le=9999)
    mac:str|None=Field(default=None,max_length=17)
    active:bool=True
    mobile_only:bool=False
    restricted:bool=False
    skus:list[str]=Field(default_factory=list,max_length=50000)
    @field_validator('mac')
    @classmethod
    def valid_mac(cls,v):
        if not v:return None
        v=v.upper().replace('-',':')
        if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}',v):raise ValueError('MAC inválido')
        return v
def router(require):
    r=APIRouter(prefix='/api')
    @r.get('/terminals')
    def list_all(u=Depends(require('users'))):
        with connection() as c:return [dict(x)|{'skus':[r[0] for r in c.execute('SELECT sku FROM terminal_products WHERE terminal_code=?',(x['code'],))]} for x in c.execute('SELECT * FROM terminals ORDER BY code')]
    @r.post('/terminals')
    def save(d:Terminal,u=Depends(require('users'))):
        if u['role']!='Administrador':fail('Apenas administrador',403)
        with connection(True) as c:
            if c.execute('SELECT 1 FROM registers WHERE terminal_code=? AND closed IS NULL',(d.code,)).fetchone():fail('Feche o caixa antes de alterar o PDV')
            c.execute('INSERT INTO terminals(code,name,event,discount_bps,mac,active,mobile_only) VALUES (?,?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET name=excluded.name,event=excluded.event,discount_bps=excluded.discount_bps,mac=excluded.mac,active=excluded.active,mobile_only=excluded.mobile_only',(d.code,d.name,d.event,d.discount_bps,d.mac,int(d.active),int(d.mobile_only)))
            if d.restricted and not d.skus:fail('Selecione pelo menos um título',422)
            if any(not c.execute('SELECT 1 FROM products WHERE sku=?',(sku,)).fetchone() for sku in set(d.skus)):fail('SKU inexistente',422)
            c.execute('UPDATE terminals SET restricted=? WHERE code=?',(int(d.restricted),d.code))
            c.execute('DELETE FROM terminal_products WHERE terminal_code=?',(d.code,))
            if d.restricted:c.executemany('INSERT INTO terminal_products VALUES (?,?)',[(d.code,sku) for sku in sorted(set(d.skus))])
            audit(c,u['id'],'terminal_configured',{'code':d.code,'event':d.event,'discount_bps':d.discount_bps})
        return {'ok':True}
    return r
