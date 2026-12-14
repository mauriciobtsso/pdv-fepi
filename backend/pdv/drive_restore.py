"""Restore a verified encrypted backup to a separate database."""
import argparse
import hashlib
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from cryptography.fernet import InvalidToken

from .drive_delivery import ID, MAX_SIZE, DriveIssue, cipher, remote


def restore(data, expected, path, decrypt):
    if len(data)>MAX_SIZE or hashlib.sha256(data).hexdigest()!=expected:
        raise DriveIssue('O hash do backup criptografado não confere.')
    if path.exists() or path.is_symlink():
        raise DriveIssue('Escolha um arquivo novo para a restauração.')
    if not path.parent.is_dir():
        raise DriveIssue('Crie primeiro a pasta de restauração isolada.')
    try:
        content = decrypt(data)
    except InvalidToken:
        raise DriveIssue('Chave incompatível ou arquivo criptografado inválido.') from None
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as staging:
        temp = Path(staging.name)
        staging.write(content)
        staging.flush()
        os.fsync(staging.fileno())
    try:
        with closing(sqlite3.connect(temp)) as conn:
            conn.execute('PRAGMA trusted_schema=OFF')
            conn.execute('PRAGMA foreign_keys=ON')
            if (conn.execute('PRAGMA integrity_check').fetchone()[0]!='ok'
                    or conn.execute('PRAGMA foreign_key_check').fetchone()):
                raise DriveIssue('A cópia do banco não passou na verificação de integridade.')
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'sales','sessions','products','users','settings'}<=tables:
                raise DriveIssue('O arquivo não pertence ao PDV FEPI.')
            conn.execute('DELETE FROM sessions')
            conn.commit()
            conn.execute('PRAGMA journal_mode=DELETE')
        os.link(temp,path)
    except sqlite3.Error:
        raise DriveIssue('Não foi possível validar o banco restaurado.') from None
    finally:
        temp.unlink(missing_ok=True)


def main():
    p=argparse.ArgumentParser(description='Restaura backup FEPI em um banco separado')
    p.add_argument('--id',required=True,help='ID do arquivo remoto .fernet')
    p.add_argument('--sha256',required=True,help='SHA-256 exibido no recibo de entrega')
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    try:
        if not ID.fullmatch(args.id) or len(args.sha256)!=64 or any(x not in '0123456789abcdef' for x in args.sha256):
            raise DriveIssue('Identificador ou SHA-256 inválido.')
        with remote() as drive:
            folder = drive.folder('backup',write=False)
            meta = drive.metadata(args.id)
            if not meta or not meta.get('name','').endswith('.sqlite3.fernet'):
                raise DriveIssue('Arquivo criptografado não localizado.')
            size = int(meta.get('size',0))
            if size<=0 or size>MAX_SIZE:
                raise DriveIssue('Tamanho do backup fora do limite.')
            drive.confirm(meta,meta['name'],folder,size,args.sha256)
            data = drive.media(args.id,size)
        restore(data,args.sha256,args.output,cipher().decrypt)
    except (DriveIssue,OSError) as exc:
        p.error(str(exc))
    print('Cópia verificada e restaurada em',args.output)


if __name__=='__main__':
    main()

