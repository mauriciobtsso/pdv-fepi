"""Local, signed update channel. The synced Drive is a delivery medium, never a trust root."""
import base64
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from recover_admin import backup

VERSION = '0.15.0'
MAX_PACKAGE = 2 * 1024**3
FOLDER_URL = os.environ.get('PDV_UPDATES_FOLDER_URL', '')
FIELDS = {'schema','version','platform','file','size','sha256'}


def platform_id():
    arch = platform.machine().lower()
    if sys.platform == 'darwin' and arch in ('arm64','aarch64','x86_64'):
        return 'mac-' + ('arm64' if arch in ('arm64','aarch64') else 'x86_64')
    if sys.platform == 'win32' and arch in ('amd64','x86_64'):
        return 'windows-x64'
    raise ValueError('Plataforma de atualização ainda não suportada.')


def version_tuple(value):
    if not isinstance(value,str) or not re.fullmatch(r'(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})',value):
        raise ValueError('Versão inválida.')
    return tuple(map(int,value.split('.')))


def canonical(payload):
    return json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


def read_json(path):
    with Path(path).open('rb') as f:
        raw = f.read(32769)
    if len(raw)>32768: raise ValueError('Manifesto/configuração excede limite.')
    return json.loads(raw)


def atomic_json(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.tmp-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def configure(base, folder, pem, auto):
    folder=Path(folder).expanduser().resolve(strict=True)
    if not folder.is_dir(): raise ValueError('Selecione a pasta sincronizada de atualizações.')
    with Path(pem).open('rb') as f: raw=f.read(8193)
    if len(raw)>8192: raise ValueError('Chave pública inválida.')
    key=serialization.load_pem_public_key(raw)
    if not isinstance(key,Ed25519PublicKey): raise ValueError('A chave precisa ser Ed25519.')
    pub=key.public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
    config={'folder':str(folder),'public_key':base64.b64encode(pub).decode('ascii'),'auto':bool(auto)}
    previous=Path(base)/'update-config.json'
    if (Path(base)/'updates'/'active-release.json').exists() and previous.exists() and read_json(previous).get('public_key')!=config['public_key']:
        raise ValueError('A troca da chave após ativação exige manutenção autorizada fora do fluxo automático.')
    atomic_json(Path(base)/'update-config.json',config)
    return hashlib.sha256(pub).hexdigest()


def config(base):
    p=Path(base)/'update-config.json'
    return read_json(p) if p.exists() else None


def verify_manifest(envelope, public, target):
    if not isinstance(envelope,dict) or set(envelope)!={'release','signature'}:raise ValueError('Envelope inválido.')
    data=envelope['release']
    if not isinstance(data,dict) or set(data)!=FIELDS or data['schema']!=1:raise ValueError('Manifesto inválido.')
    version_tuple(data['version'])
    if data['platform']!=target:raise ValueError('Plataforma incompatível.')
    names={'mac-arm64':f"PDV_FEPI_{data['version']}_arm64.dmg",'mac-x86_64':f"PDV_FEPI_{data['version']}_x86_64.dmg",'windows-x64':f"PDV_FEPI_{data['version']}.exe"}
    if target not in names or data['file']!=names[target]:raise ValueError('Nome de instalador inválido.')
    if type(data['size']) is not int or not 0<data['size']<=MAX_PACKAGE:raise ValueError('Tamanho inválido.')
    if not isinstance(data['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',data['sha256']):raise ValueError('Hash inválido.')
    try:
        key=Ed25519PublicKey.from_public_bytes(base64.b64decode(public,validate=True))
        key.verify(base64.b64decode(envelope['signature'],validate=True),canonical(data))
    except Exception as exc:raise ValueError('Assinatura digital não reconhecida. Atualização bloqueada.') from exc
    return data


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def verify_file(path, release):
    path=Path(path)
    return path.is_file() and path.stat().st_size==release['size'] and digest(path)==release['sha256']


def stage(base, target=None, current=VERSION):
    """Copy a newer, trusted native artifact atomically. No execution in the Drive folder."""
    base=Path(base);cfg=config(base)
    if not cfg:return {'state':'unconfigured','message':'Configure a pasta do Drive e a chave pública oficial.'}
    target=target or platform_id()
    folder=Path(cfg['folder'])
    if not folder.is_dir():return {'state':'unavailable','message':'Pasta sincronizada indisponível; operação local preservada.'}
    name=f'release-{target}.json';manifest=folder/name
    if not manifest.is_file():return {'state':'no_release','message':'Nenhuma versão nativa publicada neste canal.'}
    envelope=read_json(manifest);release=verify_manifest(envelope,cfg['public_key'],target)
    dest=base/'updates'/'staged'/target;dest.mkdir(parents=True,exist_ok=True)
    previous=dest/name
    if previous.exists():
        try: old=verify_manifest(read_json(previous),cfg['public_key'],target)
        except ValueError: old=None  # a deliberate trust-key change invalidates the old release
        if old and version_tuple(old['version'])>version_tuple(release['version']):
            return {'state':'ready','version':old['version'],'message':'Versão mais recente já preparada; publicação antiga ignorada.'}
        if old and old['version']==release['version'] and old!=release:raise ValueError('A mesma versão foi publicada com outro conteúdo. Exija nova numeração.')
    if version_tuple(release['version'])<=version_tuple(current):return {'state':'current','message':'Nenhuma versão mais recente no canal.'}
    path=dest/release['file']
    if not verify_file(path,release):
        source=folder/release['file']
        if not source.is_file() or source.stat().st_size!=release['size']:raise ValueError('Instalador incompleto ou aguardando sincronização.')
        if shutil.disk_usage(dest).free < release['size']*2:raise ValueError('Espaço insuficiente para atualização segura.')
        fd,tmp=tempfile.mkstemp(prefix='.download-',dir=dest)
        try:
            with source.open('rb') as inp,os.fdopen(fd,'wb') as out:
                remaining=release['size']
                while remaining:
                    block=inp.read(min(1024*1024,remaining))
                    if not block:raise ValueError('Download incompleto.')
                    out.write(block);remaining-=len(block)
                if inp.read(1):raise ValueError('Instalador mudou durante a cópia.')
                out.flush();os.fsync(out.fileno())
            if not verify_file(tmp,release):raise ValueError('Hash divergente. Atualização bloqueada.')
            os.replace(tmp,path)
        finally:Path(tmp).unlink(missing_ok=True)
    atomic_json(dest/name,envelope)
    return {'state':'ready','version':release['version'],'message':f"Versão {release['version']} verificada e preparada para a próxima abertura."}


def staged(base,target=None,current=VERSION):
    base=Path(base);cfg=config(base)
    if not cfg:return None
    target=target or platform_id();folder=base/'updates'/'staged'/target;manifest=folder/f'release-{target}.json'
    if not manifest.exists():return None
    release=verify_manifest(read_json(manifest),cfg['public_key'],target)
    if version_tuple(release['version'])<=version_tuple(current):return None
    path=folder/release['file']
    if not verify_file(path,release):raise ValueError('Cópia local da atualização não passou na integridade.')
    return release,path


def local_databases(base):
    return [p for p in (Path(base)/'pdv-marketup.sqlite3',Path(base)/'pdv-demo.sqlite3') if p.is_file()]


def assert_closed(base):
    for db in local_databases(base):
        with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=3) as c:
            has_registers=c.execute("SELECT 1 FROM sqlite_master WHERE name='registers' AND type='table'").fetchone()
            if has_registers and c.execute('SELECT 1 FROM registers WHERE closed IS NULL LIMIT 1').fetchone():
                raise ValueError('Há caixa aberto. Atualização adiada até o fechamento.')


def snapshot_databases(base, version):
    assert_closed(base)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    return [backup(p,Path(base)/'updates'/'backups'/f'{p.stem}-antes-{version}-{stamp}.sqlite3') for p in local_databases(base)]


def prepare_native(base,release,path):
    """Install side-by-side in user data, preserving the original application and DB."""
    parent=Path(base)/'updates'/'installed';parent.mkdir(parents=True,exist_ok=True)
    target=parent/(release['version']+'-'+release['sha256'][:16])
    windows=release['platform']=='windows-x64'
    relative=Path('PDV_FEPI.exe') if windows else Path('PDV FEPI.app/Contents/MacOS/PDV FEPI')
    if target.exists():
        exe=target/relative
        if not exe.is_file():raise ValueError('Instalação local incompleta. Revisão necessária.')
        if windows and not verify_file(exe,release):raise ValueError('Executável local alterado.')
        if not windows:subprocess.run(['codesign','--verify','--deep','--strict',str(target/'PDV FEPI.app')],check=True,timeout=60,capture_output=True)
        return exe
    tmp=Path(tempfile.mkdtemp(prefix='.install-',dir=parent))
    try:
        if windows:
            shutil.copyfile(path,tmp/relative)
            if not verify_file(tmp/relative,release):raise ValueError('Falha na cópia do executável.')
        else:
            with tempfile.TemporaryDirectory(prefix='pdv-mount-') as mount:
                subprocess.run(['hdiutil','attach','-readonly','-nobrowse','-mountpoint',mount,str(path)],check=True,timeout=120,capture_output=True)
                try:
                    app=Path(mount)/'PDV FEPI.app'
                    if not (Path(mount)/relative).is_file():raise ValueError('Aplicativo não encontrado no DMG.')
                    subprocess.run(['ditto',str(app),str(tmp/'PDV FEPI.app')],check=True,timeout=180,capture_output=True)
                finally:subprocess.run(['hdiutil','detach',mount],check=True,timeout=60,capture_output=True)
            subprocess.run(['codesign','--verify','--deep','--strict',str(tmp/'PDV FEPI.app')],check=True,timeout=60,capture_output=True)
        if not (tmp/relative).is_file():raise ValueError('Aplicativo incompleto.')
        os.replace(tmp,target)
        return target/relative
    finally:
        if tmp.exists():shutil.rmtree(tmp)


def smoke(exe, version):
    with tempfile.TemporaryDirectory(prefix='pdv-update-test-') as temp:
        result=Path(temp)/'smoke.json'
        env=os.environ.copy();env.update(PDV_CONNECTIVITY_DISABLED='1',PYINSTALLER_RESET_ENVIRONMENT='1')
        subprocess.run([str(exe),'--self-test',str(result)],check=True,timeout=240,env=env,capture_output=True)
        if not result.exists():raise ValueError('A nova versão não gerou o resultado do teste.')
        report=read_json(result)
        if report.get('ok') is not True or report.get('version')!=version:raise ValueError('A nova versão falhou no teste isolado ou não corresponde ao manifesto.')


def active_item(base, target=None):
    base=Path(base);cfg=config(base)
    marker=base/'updates'/'active-release.json'
    if not marker.exists():return None
    if not cfg:raise ValueError('Canal de atualização removido; abra a versão mais recente instalada.')
    target=target or platform_id()
    release=verify_manifest(read_json(marker),cfg['public_key'],target)
    path=base/'updates'/'staged'/target/release['file']
    if not verify_file(path,release):raise ValueError('Instalador da versão ativada não está íntegro. Não abra uma versão antiga no banco migrado.')
    return release,path


def next_application(base, *, manual=False):
    base=Path(base);cfg=config(base)
    if not cfg:
        if (base/'updates'/'active-release.json').exists():raise ValueError('Canal removido; abra a versão mais recente instalada.')
        return None
    active=active_item(base)
    active_is_newer=active and version_tuple(active[0]['version'])>version_tuple(VERSION)
    try:
        item=staged(base) if manual or cfg.get('auto') else None
        if item and (not active or version_tuple(item[0]['version'])>version_tuple(active[0]['version'])):
            release,path=item
            assert_closed(base)
            exe=prepare_native(base,release,path)
            smoke(exe,release['version'])
            snapshot_databases(base,release['version'])
            manifest=path.parent/f"release-{release['platform']}.json"
            envelope=read_json(manifest)
            if verify_manifest(envelope,cfg['public_key'],release['platform'])!=release:raise ValueError('Publicação mudou durante a ativação.')
            atomic_json(base/'updates'/'active-release.json',envelope)
            return exe
    except Exception:
        if not active_is_newer:raise
        return prepare_native(base,*active)
    if active_is_newer:return prepare_native(base,*active)
    return None
