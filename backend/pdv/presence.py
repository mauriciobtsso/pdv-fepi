"""Central terminal leases. A browser id is a reference, never a hardware attestation."""
import time, os
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Request
from .db import connection
from .service import fail,audit
TTL=120
SCHEMA='''CREATE TABLE IF NOT EXISTS terminal_presence(session_hash TEXT PRIMARY KEY,device_id TEXT NOT NULL,terminal_code TEXT NOT NULL,user_id INTEGER NOT NULL,ip TEXT,user_agent TEXT NOT NULL,started INTEGER NOT NULL,last_seen INTEGER NOT NULL,ended INTEGER);
CREATE INDEX IF NOT EXISTS presence_terminal ON terminal_presence(terminal_code,last_seen);
CREATE INDEX IF NOT EXISTS presence_device ON terminal_presence(device_id,last_seen);'''
def iso(v):return datetime.fromtimestamp(v,timezone.utc).isoformat() if v is not None else None
def active(c,now):
    return c.execute('''SELECT p.* FROM terminal_presence p JOIN sessions s ON s.token_hash=p.session_hash JOIN users u ON u.id=p.user_id WHERE p.ended IS NULL AND p.last_seen>? AND s.expiry>? AND u.active=1''',(now-TTL,now)).fetchall()
def busy(c,now,terminal,device):
    """Return the session that blocks this terminal or browser, with a safe summary."""
    for p in active(c,now):
        if p['terminal_code']==terminal or (device and p['device_id']==device):
            row=c.execute('SELECT username FROM users WHERE id=?',(p['user_id'],)).fetchone()
            return {'terminal_code':p['terminal_code'],'username':row['username'] if row else 'outro operador','started':iso(p['started']),'last_seen':iso(p['last_seen']),'same_device':bool(device and p['device_id']==device),'session_hash':p['session_hash']}
    return None
def claim(c,session_hash,device,terminal,user,ip,ua,now,takeover=False):
    """Register the session. Without takeover, return the blocking session for a clear message."""
    other=busy(c,now,terminal,device)
    if other:
        if not takeover:return other
        c.execute('UPDATE terminal_presence SET ended=? WHERE session_hash=? AND ended IS NULL',(now,other['session_hash']))
        c.execute('DELETE FROM sessions WHERE token_hash=?',(other['session_hash'],))
        audit(c,user,'terminal_takeover',{'terminal':terminal,'previous_user':other['username']})
    if not device:return None  # compatibility for older integrations; current UI always registers
    # Revoke expired leases for the same terminal/device, but never close their cash registers.
    stale=c.execute('SELECT session_hash FROM terminal_presence WHERE ended IS NULL AND (terminal_code=? OR device_id=?)',(terminal,device)).fetchall()
    for s in stale:
        c.execute('UPDATE terminal_presence SET ended=? WHERE session_hash=?',(now,s[0]));c.execute('DELETE FROM sessions WHERE token_hash=?',(s[0],))
    c.execute('INSERT INTO terminal_presence VALUES (?,?,?,?,?,?,?,?,NULL)',(session_hash,device,terminal,user,ip,ua[:300],now,now))
    audit(c,user,'terminal_connected',{'terminal':terminal,'device_id':device,'ip':ip})
    return None
def verify(c,session_hash,terminal,now=None):
    now=int(time.time()) if now is None else now
    if not c.execute('SELECT 1 FROM terminals WHERE code=? AND active=1',(terminal,)).fetchone():fail('PDV desativado. Entre novamente em um terminal autorizado.',409)
    p=c.execute('SELECT * FROM terminal_presence WHERE session_hash=?',(session_hash,)).fetchone()
    if p is None and os.environ.get('PDV_REQUIRE_DEVICE_ID')=='1':fail('Sessão anterior sem identificação. Entre novamente.',401)
    if p and (p['ended'] is not None or p['last_seen']<=now-TTL):fail('Sessão deste PDV encerrada ou sem comunicação. Entre novamente; o caixa foi preservado.',409)
    if any(x['terminal_code']==terminal and x['session_hash']!=session_hash for x in active(c,now)):fail('PDV já está em uso por outra sessão.',409)
def end(c,session_hash,user):
    now=int(time.time())
    if c.execute('UPDATE terminal_presence SET ended=? WHERE session_hash=? AND ended IS NULL',(now,session_hash)).rowcount:audit(c,user,'terminal_disconnected',{})
def summary(c):
    now=int(time.time());online={p['session_hash'] for p in active(c,now)}
    rows=[]
    for p in c.execute('''SELECT p.*,u.username,t.name,t.event,t.mac FROM terminal_presence p JOIN users u ON u.id=p.user_id JOIN terminals t ON t.code=p.terminal_code ORDER BY p.last_seen DESC LIMIT 200'''):
        is_online=p['session_hash'] in online
        rows.append({'terminal_code':p['terminal_code'],'terminal_name':p['name'],'event':p['event'],'username':p['username'],'device_id':p['device_id'],'ip':p['ip'],'mac_registered':p['mac'],'platform':p['user_agent'],'started':iso(p['started']),'last_seen':iso(p['last_seen']),'status':'online' if is_online else 'closed' if p['ended'] is not None else 'offline','cash_open':bool(c.execute('SELECT 1 FROM registers WHERE terminal_code=? AND closed IS NULL',(p['terminal_code'],)).fetchone())})
    untracked=c.execute('SELECT count(*) FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.expiry>? AND u.active=1 AND NOT EXISTS(SELECT 1 FROM terminal_presence p WHERE p.session_hash=s.token_hash)',(now,)).fetchone()[0]
    return {'active':len(online),'legacy_sessions':untracked,'open_registers':c.execute('SELECT count(*) FROM registers WHERE closed IS NULL').fetchone()[0],'ttl_seconds':TTL,'devices':rows}
def router(current_user,require):
    r=APIRouter(prefix='/api')
    @r.post('/presence/heartbeat')
    def heartbeat(request:Request,u=Depends(current_user)):
        now=int(time.time())
        with connection(True) as c:
            verify(c,u['session_hash'],u['terminal_code'],now)
            c.execute('UPDATE terminal_presence SET last_seen=?,ip=? WHERE session_hash=? AND ended IS NULL',(now,request.client.host if request.client else None,u['session_hash']))
            return {'active':len(active(c,now)),'ttl_seconds':TTL}
    @r.get('/presence')
    def listing(u=Depends(require(('users','reports')))):
        with connection() as c:return summary(c)
    return r
