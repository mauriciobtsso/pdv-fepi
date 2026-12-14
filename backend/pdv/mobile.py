"""Mobile checkout requires fresh external reachability and a configured encrypted replica destination."""
import os, re, tempfile
from pathlib import Path
from fastapi import Request
from .db import connection
from .service import fail, mode
from . import connectivity, durability
from cryptography.fernet import Fernet

def mobile_request(request:Request):
    ua=request.headers.get('user-agent','')
    return bool(re.search(r'Android|iPhone|iPad|iPod|Mobile|Tablet',ua,re.I) or request.headers.get('sec-ch-ua-mobile')=='?1' or request.headers.get('x-pdv-mobile')=='1')

def check_mobile(user):
    with connection() as c:
        if mode(c)=='demo':return {'ok':True,'demo':True}
    folder=durability.drive_folder();key_path=durability.backup_key_path()
    if not folder or not folder.is_dir() or not key_path:fail('Venda móvel bloqueada: configure a pasta do Drive e a chave de backup no servidor.',503)
    try:
        key=Path(key_path).expanduser().resolve()
        if key.is_relative_to(folder.resolve()):raise ValueError('Chave na pasta sincronizada')
        Fernet(key.read_bytes().strip())
        # Prove the sync directory is writable before committing. No sale data is transmitted here.
        with tempfile.NamedTemporaryFile(prefix='.pdv-check-',dir=folder):pass
    except (OSError,ValueError):fail('Venda móvel bloqueada: destino de backup indisponível ou chave inválida.',503)
    if not connectivity.probe('https://www.google.com/generate_204')['reachable'] or not connectivity.probe('https://drive.google.com/')['reachable']:
        fail('Venda móvel bloqueada: internet ou Google Drive indisponível. Reconecte antes de receber o pagamento.',503)
    return {'ok':True,'cloud_confirmed':False}
