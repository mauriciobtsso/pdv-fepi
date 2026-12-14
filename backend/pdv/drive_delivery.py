"""Durable delivery of closing files and encrypted backups to Google Drive."""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken

from . import db
from .db import connection
from .marketup_auto import atomic

ACCOUNT = 'igorlinharesarqueo@gmail.com'
FILES = 'https://www.googleapis.com/drive/v3/files'
UPLOAD = 'https://www.googleapis.com/upload/drive/v3/files'
TOKEN = 'https://oauth2.googleapis.com/token'
ID = re.compile(r'[A-Za-z0-9_-]{10,180}')
FIELDS = 'id,name,parents,size,sha256Checksum,webViewLink,trashed'
MAX_SIZE = 64 * 1024 * 1024
SCHEMA = """CREATE TABLE IF NOT EXISTS drive_deliveries(
    name TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('backup','report')),
    checksum TEXT NOT NULL, size INTEGER NOT NULL, remote_id TEXT UNIQUE,
    state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','retry','verified','review')),
    attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0,
    reason TEXT, confirmed_at TEXT, closing_id TEXT);"""


class DriveIssue(Exception):
    def __init__(self, message, review=False):
        super().__init__(message)
        self.review = review


def configured():
    return bool(os.environ.get('PDV_DRIVE_OAUTH_FILE'))


def settings():
    folders = {k: os.environ.get('PDV_DRIVE_'+k.upper()+'_FOLDER','').strip()
               for k in ('backup', 'report')}
    if len(set(folders.values())) != 2 or not all(ID.fullmatch(v) for v in folders.values()):
        raise DriveIssue('Configure os dois IDs de pastas privadas e distintas do Drive.')
    inbox = os.environ.get('PDV_DRIVE_IMPORT_FOLDER','').strip()
    if inbox:
        if not ID.fullmatch(inbox) or inbox in folders.values():
            raise DriveIssue('A entrada do catálogo precisa ter sua própria pasta privada.')
        folders['import'] = inbox
    oauth = Path(os.environ['PDV_DRIVE_OAUTH_FILE'])
    if not oauth.is_absolute():
        raise DriveIssue('Informe o caminho absoluto do arquivo OAuth montado no servidor.')
    try:
        values = json.loads(oauth.read_text(encoding='utf-8'))
        required = {k: values[k] for k in ('client_id','client_secret','refresh_token')}
        if not all(isinstance(v, str) and v.strip() for v in required.values()):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise DriveIssue('Arquivo OAuth ausente ou incompleto.') from None
    return folders, required


class Drive:
    def __init__(self, client, folders):
        self.http = client
        self.folders = folders
        self.checked = set()

    def request(self, method, url, *, allow_missing=False, **kwargs):
        response = self.http.request(method, url, **kwargs)
        if allow_missing and response.status_code == 404:
            return None
        if response.status_code in (401, 403):
            raise DriveIssue('O Google Drive recusou a autenticação ou o acesso à pasta.')
        if response.status_code == 409:
            return None
        if response.status_code >= 400:
            raise DriveIssue(f'O Google Drive respondeu com HTTP {response.status_code}.')
        return response

    def json(self, method, url, **kwargs):
        response = self.request(method, url, **kwargs)
        return response.json() if response is not None else None

    def authenticate(self, creds):
        exchange = self.json('POST', TOKEN, data=dict(creds, grant_type='refresh_token'))
        self.http.headers['Authorization'] = 'Bearer '+exchange['access_token']
        user = self.json('GET', 'https://www.googleapis.com/drive/v3/about',
                         params={'fields':'user(emailAddress)'})
        if user.get('user',{}).get('emailAddress','').lower() != ACCOUNT:
            raise DriveIssue('O OAuth do Drive pertence a outra conta. Envio interrompido.', review=True)

    def folder(self, kind, write=True):
        folder = self.folders[kind]
        if (kind,write) in self.checked:
            return folder
        data = self.json('GET', f'{FILES}/{folder}',
                         params={'fields':'id,mimeType,trashed,permissions(type,role,emailAddress),capabilities(canAddChildren)'})
        permissions = data.get('permissions', [])
        if not permissions or any(p['type'] != 'user' or p.get('emailAddress','').lower() != ACCOUNT
                                  for p in permissions):
            raise DriveIssue('A pasta do Drive precisa ter acesso restrito à conta autorizada.', review=True)
        if data.get('mimeType') != 'application/vnd.google-apps.folder' or data.get('trashed'):
            raise DriveIssue('Destino do Drive inválido.', review=True)
        if write and not data.get('capabilities', {}).get('canAddChildren'):
            raise DriveIssue('A conta não pode gravar na pasta do Drive.')
        self.checked.add((kind,write))
        return folder

    def allocate(self):
        data = self.json('GET', f'{FILES}/generateIds', params={'count':1,'space':'drive'})
        identifier = data['ids'][0]
        if not ID.fullmatch(identifier):
            raise DriveIssue('O Drive devolveu um identificador inválido.')
        return identifier

    def metadata(self, identifier):
        return self.json('GET', f'{FILES}/{identifier}', params={'fields':FIELDS},
                         allow_missing=True)

    def media(self, identifier, expected_size):
        with self.http.stream('GET', f'{FILES}/{identifier}', params={'alt':'media'}) as response:
            response.raise_for_status()
            chunks = bytearray()
            for chunk in response.iter_bytes(65536):
                chunks.extend(chunk)
                if len(chunks) > expected_size:
                    raise DriveIssue('Arquivo maior que o tamanho conferido.', review=True)
        if len(chunks) != expected_size:
            raise DriveIssue('O download foi interrompido.')
        return bytes(chunks)

    def upload(self, identifier, folder, name, data):
        boundary = 'fepi-'+uuid4().hex
        metadata = json.dumps({'id':identifier, 'name':name, 'parents':[folder]}).encode()
        delimiter = ('--'+boundary+'\r\n').encode()
        body = (delimiter+b'Content-Type: application/json; charset=UTF-8\r\n\r\n'+metadata+b'\r\n'
                +delimiter+b'Content-Type: application/octet-stream\r\n\r\n'+data+b'\r\n'
                +('--'+boundary+'--\r\n').encode())
        self.request('POST', UPLOAD, params={'uploadType':'multipart','fields':'id'},
                     headers={'Content-Type':f'multipart/related; boundary={boundary}'}, content=body)

    def confirm(self, meta, name, folder, expected_size, expected_hash):
        if not meta:
            raise DriveIssue('O upload ainda não apareceu no Drive.')
        if (meta.get('name') != name or folder not in meta.get('parents',[])
                or meta.get('trashed') or int(meta.get('size',-1)) != expected_size):
            raise DriveIssue('Nome, tamanho ou pasta remota divergente.', review=True)
        digest = meta.get('sha256Checksum')
        if not digest:
            digest = sha256(self.media(meta['id'],expected_size)).hexdigest()
        if digest != expected_hash:
            raise DriveIssue('SHA-256 diferente no Drive. Confira o arquivo publicado.', review=True)


@contextmanager
def remote():
    folders, creds = settings()
    with httpx.Client(timeout=httpx.Timeout(18,connect=5),follow_redirects=False,trust_env=False) as http:
        drive = Drive(http, folders)
        drive.authenticate(creds)
        yield drive


def import_catalog_files(ids):
    if not configured():
        raise DriveIssue('O OAuth do Drive ainda não está configurado.')
    if len(ids)!=3 or len(set(ids))!=3 or not all(ID.fullmatch(x) for x in ids):
        raise DriveIssue('Informe os três IDs dos XLSX exportados do MarketUP.')
    try:
        with remote() as drive:
            if 'import' not in drive.folders:
                raise DriveIssue('Configure a pasta privada de entrada do catálogo no servidor.')
            folder = drive.folder('import',write=False)
            files = []
            for identifier in ids:
                meta = drive.metadata(identifier)
                if not meta or not meta.get('name','').lower().endswith('.xlsx'):
                    raise DriveIssue('O Drive não encontrou o XLSX informado.')
                size = int(meta.get('size',0))
                if not 0<size<=5_000_000 or not meta.get('sha256Checksum'):
                    raise DriveIssue('O XLSX do Drive está sem hash ou acima de 5 MB.')
                drive.confirm(meta,meta['name'],folder,size,meta['sha256Checksum'])
                data = drive.media(identifier,size)
                if sha256(data).hexdigest()!=meta['sha256Checksum']:
                    raise DriveIssue('O XLSX foi alterado durante a transferência.')
                files.append(data)
            return files
    except (httpx.HTTPError,KeyError,ValueError,OSError):
        raise DriveIssue('O Drive não confirmou o download dos três arquivos.') from None


def spool():
    directory = db.DB.parent/'drive-spool'
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    return directory


def cipher():
    from .durability import backup_key_path, drive_folder
    source = backup_key_path()
    if not source:
        raise DriveIssue('Configure a chave de criptografia dos backups no servidor.')
    try:
        path = Path(source).expanduser().resolve(strict=True)
        synced = drive_folder()
        if path.is_relative_to(spool().resolve()) or synced and path.is_relative_to(synced.resolve()):
            raise DriveIssue('Mova a chave para fora das pastas sincronizadas.', review=True)
        return Fernet(path.read_bytes().strip())
    except (OSError,ValueError):
        raise DriveIssue('A chave de backup não pôde ser lida.') from None


def queue(name, kind, data, closing_id=None):
    """The first payload is immutable, and retries keep its name and remote ID."""
    if (Path(name).name != name or len(data) > MAX_SIZE
            or kind == 'backup' and not name.endswith('.fernet')):
        raise DriveIssue('O arquivo de entrega não tem nome ou formato permitido.', review=True)
    digest = sha256(data).hexdigest()
    with connection(True) as conn:
        prior = conn.execute('SELECT checksum,state FROM drive_deliveries WHERE name=?',(name,)).fetchone()
        if prior:
            if prior['checksum'] != digest:
                raise DriveIssue('Já existe uma versão diferente na fila.', review=True)
            return prior['state']
        atomic(spool()/name, data)
        conn.execute('INSERT INTO drive_deliveries(name,kind,checksum,size,closing_id) VALUES (?,?,?,?,?)',
                     (name,kind,digest,len(data),closing_id))
    return 'queued'


def backup_replica(path, checksum):
    try:
        box = cipher()
        name = f'{path.stem}-{checksum[:16]}.sqlite3.fernet'
        target = spool()/name
        if target.is_file():
            data = target.read_bytes()
            if sha256(box.decrypt(data)).hexdigest() != checksum:
                raise DriveIssue('Backup criptografado divergente.', review=True)
        else:
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != checksum:
                raise DriveIssue('Backup original divergente.', review=True)
            data = box.encrypt(raw)
        return queue(name,'backup',data)
    except (OSError,InvalidToken,DriveIssue):
        return 'copy_pending'


def record_failure(job, issue):
    count = job['attempts']+1
    with connection(True) as conn:
        conn.execute('UPDATE drive_deliveries SET state=?,reason=?,attempts=?,retry_at=? WHERE name=? AND state<>?',
                     ('review' if issue.review else 'retry',str(issue),count,
                      time.time()+min(3600,30*2**min(count,7)),job['name'],'verified'))


def deliver(drive, job):
    raw = (spool()/job['name']).read_bytes()
    if len(raw) != job['size'] or sha256(raw).hexdigest() != job['checksum']:
        raise DriveIssue('Arquivo local diverge da fila.', review=True)
    dest = drive.folder(job['kind'])
    rid = job['remote_id']
    if not rid:
        rid = drive.allocate()
        with connection(True) as conn:
            conn.execute('UPDATE drive_deliveries SET remote_id=? WHERE name=? AND remote_id IS NULL',
                         (rid,job['name']))
            rid = conn.execute('SELECT remote_id FROM drive_deliveries WHERE name=?',(job['name'],)).fetchone()[0]
    meta = drive.metadata(rid)
    if not meta:
        drive.upload(rid,dest,job['name'],raw)
        meta = drive.metadata(rid)
    drive.confirm(meta,job['name'],dest,job['size'],job['checksum'])
    with connection(True) as conn:
        conn.execute("""UPDATE drive_deliveries SET state='verified',confirmed_at=?,reason=NULL
                        WHERE name=? AND remote_id=?""",
                     (datetime.now(timezone.utc).isoformat(),job['name'],rid))


def retry():
    if not configured():
        return
    with connection() as conn:
        mode = conn.execute("SELECT value FROM settings WHERE key='mode'").fetchone()
        if not mode or mode[0] != 'contingencia':
            return
        jobs = [dict(r) for r in conn.execute("""SELECT * FROM drive_deliveries
            WHERE state IN ('queued','retry') AND retry_at<=? ORDER BY retry_at,name LIMIT 3""",(time.time(),))]
    if not jobs:
        return
    try:
        with remote() as drive:
            for job in jobs:
                try:
                    deliver(drive,job)
                except DriveIssue as exc:
                    record_failure(job,exc)
                except FileNotFoundError:
                    record_failure(job,DriveIssue('Falta o arquivo no servidor.',review=True))
                except (httpx.HTTPError,ValueError,KeyError,OSError):
                    record_failure(job,DriveIssue('Falha de transporte ou de leitura. Nova tentativa agendada.'))
    except DriveIssue as exc:
        # A configuração pode ser corrigida sem reclassificar todos os arquivos como divergentes.
        for job in jobs:
            record_failure(job,DriveIssue(str(exc)))
    except (httpx.HTTPError,ValueError,KeyError,OSError):
        for job in jobs:
            record_failure(job,DriveIssue('Não foi possível validar a conexão autenticada ao Drive.'))


def status():
    with connection() as conn:
        totals = dict(conn.execute('SELECT state,count(*) FROM drive_deliveries GROUP BY state'))
        files = [dict(r) for r in conn.execute("""SELECT name,kind,checksum,size,closing_id,
            state,reason,remote_id,confirmed_at FROM drive_deliveries ORDER BY confirmed_at DESC,name DESC LIMIT 18""")]
    return {'configured':configured(),'counts':totals,'files':files}

