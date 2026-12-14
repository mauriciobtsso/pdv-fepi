"""Offline recovery for the authorized owner of the PDV computer. No HTTP endpoint."""
import argparse
import getpass
import hashlib
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def default_base():
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'PDV FEPI'
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'PDV FEPI'
    return Path.home() / '.local/share/pdv-fepi'


def validate(password):
    if not (6 <= len(password) <= 12 and all(ch.isascii() and ch.isprintable() and not ch.isspace() for ch in password) and any(ch.isupper() for ch in password) and any(ch.isdigit() for ch in password) and any(not ch.isalnum() for ch in password)):
        raise ValueError('Use 6 a 12 caracteres, com maiúscula, número e símbolo, sem espaços.')


def connect_existing(path, read_only=False):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError('Banco não encontrado.')
    con = sqlite3.connect(path.as_uri() + ('?mode=ro' if read_only else '?mode=rw'), uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def accounts(path):
    with connect_existing(path, True) as con:
        return [dict(r) for r in con.execute('SELECT username,role,active FROM users ORDER BY username')]


def backup(path, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create prevents replacing an existing backup.
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with connect_existing(path, True) as source, sqlite3.connect(destination) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Falha de integridade da cópia.')
        return destination
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def recover(path, username, password):
    validate(password)
    path = Path(path).resolve(strict=True)
    with connect_existing(path, True) as check:
        row = check.execute("SELECT id FROM users WHERE username=? AND active=1 AND role='Administrador'", (username,)).fetchone()
        if not row:
            raise ValueError('Escolha uma conta de administrador existente e ativa.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    snapshot = backup(path, path.parent / 'recovery-backups' / f'{path.stem}-{stamp}.sqlite3')
    salt = secrets.token_hex(16)
    encoded = salt + ':' + hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    with connect_existing(path) as con:
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('BEGIN IMMEDIATE')
        row = con.execute("SELECT id FROM users WHERE username=? AND active=1 AND role='Administrador'", (username,)).fetchone()
        if not row:
            raise ValueError('A conta mudou durante a operação.')
        uid = row['id']
        con.execute('UPDATE users SET password=? WHERE id=?', (encoded,uid))
        con.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
        con.execute('DELETE FROM login_attempts WHERE username=?', (username.casefold(),))
        con.execute('INSERT INTO audit(user_id,event,detail) VALUES (?,?,?)', (uid,'offline_admin_recovery',json.dumps({'username':username,'backup':snapshot.name,'method':'local_os_access'})))
    return snapshot


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path, help='Caminho explícito do banco local')
    p.add_argument('--demo', action='store_true', help='Banco de demonstração, em vez do acervo real')
    p.add_argument('--list', action='store_true', help='Listar usuários sem alterar dados')
    p.add_argument('--user', default='admin', help='Administrador existente')
    a = p.parse_args()
    path = a.db or default_base() / ('pdv-demo.sqlite3' if a.demo else 'pdv-marketup.sqlite3')
    print('Banco:', path)
    try:
        for row in accounts(path):
            print(row['username'], '|', row['role'], '|', 'ativo' if row['active'] else 'inativo')
        if a.list:
            return
        print('Encerre todas as instâncias do PDV. A recuperação é exclusiva do administrador autorizado deste computador.')
        if input(f'Redefinir a senha de {a.user}? Digite CONFIRMAR: ') != 'CONFIRMAR':
            print('Cancelado. Nenhuma alteração.'); return
        password = getpass.getpass('Nova senha: ')
        if password != getpass.getpass('Repita a nova senha: '):
            raise ValueError('Senhas diferentes. Nenhuma alteração.')
        result = recover(path,a.user,password)
        print('Senha redefinida. Sessões anteriores revogadas. Backup:',result)
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise SystemExit(f'Não foi possível concluir: {exc}') from None


if __name__ == '__main__':
    main()
