import os, re, sqlite3, hashlib, secrets
from contextlib import contextmanager
from pathlib import Path

DB = Path(os.environ.get('PDV_DB', 'data/pdv.sqlite3'))
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
POSTGRES = bool(DATABASE_URL)
PERMISSIONS = ['sell','price_override','discount','catalog','cash','reports','users','sync','backup','customers','members_admin','members_receive','profit_admin','profit_view','consignment']
ROLES = {'Administrador': PERMISSIONS, 'Gerente': ['sell','price_override','discount','catalog','cash','reports','sync'], 'Operador': ['sell','cash']}

def columns(c, table):
    """Return table columns on SQLite and PostgreSQL without PRAGMA in cloud code."""
    if POSTGRES:
        rows=c.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=? ORDER BY ordinal_position",(table,)).fetchall()
        return {r[0] if not hasattr(r, 'keys') else r['column_name'] for r in rows}
    return {r[1] for r in c.execute(f'PRAGMA table_info({table})')}

def payment_order(alias='p'):
    """Return the stable payment sequence column for the active backend."""
    column='id' if POSTGRES else 'rowid'
    return f'{alias}.{column}' if alias else column

class HybridRow(dict):
    """Allow existing SQLite-style positional access on PostgreSQL rows."""
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)

def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ':' + hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

def verify_password(password, encoded):
    return secrets.compare_digest(hash_password(password, encoded.split(':')[0]), encoded)

class PostgresCursor:
    """Adapta a interface usada pelo código SQLite para psycopg."""

    _returning_tables = {'audit', 'cash_counts', 'customers', 'registers', 'stock_movements', 'users'}

    def __init__(self, cursor):
        self._cursor = cursor
        self._inserted_id = None

    @staticmethod
    def _replace_sql(sql):
        sql = re.sub(r'\bINSERT\s+OR\s+IGNORE\s+INTO\b', 'INSERT INTO', sql, flags=re.I)
        sql = re.sub(r'\bINSERT\s+OR\s+REPLACE\s+INTO\s+settings\b', 'INSERT INTO settings', sql, flags=re.I)
        sql = re.sub(r'\bPRAGMA\s+journal_mode=WAL\b', 'SELECT 1', sql, flags=re.I)
        match = re.fullmatch(r'\s*PRAGMA\s+table_info\((\w+)\)\s*', sql, flags=re.I)
        if match:
            table = match.group(1)
            return ("SELECT ordinal_position - 1 AS cid, column_name AS name, data_type AS type, "
                    "(is_nullable = 'NO') AS notnull, column_default AS dflt_value, ordinal_position AS pk "
                    "FROM information_schema.columns WHERE table_schema='public' AND table_name=%s "
                    "ORDER BY ordinal_position"), (table,)
        sql = sql.replace('?', '%s')
        if re.search(r'\bINSERT\s+INTO\s+settings\b', sql, flags=re.I) and 'ON CONFLICT' not in sql.upper():
            sql += ' ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value'
        return sql, None

    def execute(self, sql, params=None):
        sql, pragma_params = self._replace_sql(sql)
        params = pragma_params if pragma_params is not None else params
        self._inserted_id = None
        match = re.match(r'\s*INSERT\s+INTO\s+(\w+)', sql, flags=re.I)
        if match and match.group(1).lower() in self._returning_tables and 'RETURNING' not in sql.upper():
            sql += ' RETURNING id'
        self._cursor.execute(sql, params)
        if match and match.group(1).lower() in self._returning_tables:
            row = self._cursor.fetchone()
            self._inserted_id = (row['id'] if hasattr(row, 'keys') else row[0]) if row else None
        return self

    def executemany(self, sql, seq):
        sql, pragma_params = self._replace_sql(sql)
        if pragma_params is not None:
            raise ValueError('PRAGMA não aceita executemany')
        self._cursor.executemany(sql, [tuple(x) for x in seq])
        return self

    def executescript(self, script):
        for statement in script.split(';'):
            if statement.strip():
                self.execute(statement)
        return self

    def fetchone(self):
        row=self._cursor.fetchone()
        return HybridRow(row) if isinstance(row, dict) else row

    def fetchall(self):
        return [HybridRow(row) if isinstance(row, dict) else row for row in self._cursor.fetchall()]

    def __iter__(self):
        return iter(HybridRow(row) if isinstance(row, dict) else row for row in self._cursor)

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        return self._inserted_id


@contextmanager
def connection(write=False):
    if not POSTGRES:
        DB.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA synchronous=FULL')
        cursor = conn
    else:
        import psycopg
        from psycopg.rows import dict_row
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        cursor = PostgresCursor(conn.cursor())
    try:
        if write and not POSTGRES:
            conn.execute('BEGIN IMMEDIATE')
        yield cursor
        if write or POSTGRES:
            conn.commit()
    except BaseException:
        if write or POSTGRES:
            conn.rollback()
        raise
    finally:
        conn.close()

SCHEMA = '''
CREATE TABLE IF NOT EXISTS roles(name TEXT PRIMARY KEY, permissions TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL REFERENCES roles(name), active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS login_attempts(username TEXT PRIMARY KEY, failures INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), expiry INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY, barcode TEXT, name TEXT NOT NULL, price INTEGER NOT NULL CHECK(price>=0), stock INTEGER NOT NULL CHECK(stock>=0), source TEXT NOT NULL, subtitle TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '', edition TEXT NOT NULL DEFAULT '', publication_year INTEGER, language TEXT NOT NULL DEFAULT 'Português', format TEXT NOT NULL DEFAULT '', pages INTEGER, category TEXT NOT NULL DEFAULT '', keywords TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '', supplier TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '', min_stock INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS registers(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), opened TEXT DEFAULT CURRENT_TIMESTAMP, opening INTEGER NOT NULL, closed TEXT, counted INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_register ON registers(user_id) WHERE closed IS NULL;
CREATE TABLE IF NOT EXISTS sales(id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), register_id INTEGER REFERENCES registers(id), created TEXT DEFAULT CURRENT_TIMESTAMP, total INTEGER NOT NULL, fingerprint TEXT NOT NULL, mode TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lines(sale_id TEXT REFERENCES sales(id), sku TEXT REFERENCES products(sku), name TEXT, quantity INTEGER, unit_price INTEGER, discount INTEGER, PRIMARY KEY(sale_id,sku));
CREATE TABLE IF NOT EXISTS payments(sale_id TEXT REFERENCES sales(id), method TEXT, amount INTEGER);
CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, sale_id TEXT UNIQUE REFERENCES sales(id), status TEXT NOT NULL, external_ref TEXT, updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, user_id INTEGER, event TEXT, detail TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS product_history(id INTEGER PRIMARY KEY, sku TEXT NOT NULL, user_id INTEGER, event TEXT NOT NULL, changes TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS product_history_by_sku ON product_history(sku,id);
CREATE TRIGGER IF NOT EXISTS product_history_no_update BEFORE UPDATE ON product_history BEGIN SELECT RAISE(ABORT,'Histórico de produto imutável'); END;
CREATE TRIGGER IF NOT EXISTS product_history_no_delete BEFORE DELETE ON product_history BEGIN SELECT RAISE(ABORT,'Histórico de produto imutável'); END;
CREATE TABLE IF NOT EXISTS cash_movements(id TEXT PRIMARY KEY, register_id INTEGER NOT NULL REFERENCES registers(id), user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL CHECK(kind IN ('withdrawal','reinforcement')), amount INTEGER NOT NULL CHECK(amount>0), reason TEXT NOT NULL, before_balance INTEGER NOT NULL, after_balance INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS cash_counts(id INTEGER PRIMARY KEY, register_id INTEGER NOT NULL REFERENCES registers(id), user_id INTEGER NOT NULL REFERENCES users(id), expected INTEGER NOT NULL, counted INTEGER NOT NULL, reason TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS cash_findings(key TEXT PRIMARY KEY, category TEXT NOT NULL, detail TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, first_seen TEXT DEFAULT CURRENT_TIMESTAMP, last_changed TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TRIGGER IF NOT EXISTS movement_no_update BEFORE UPDATE ON cash_movements BEGIN SELECT RAISE(ABORT,'Movimento imutável'); END;
CREATE TRIGGER IF NOT EXISTS movement_no_delete BEFORE DELETE ON cash_movements BEGIN SELECT RAISE(ABORT,'Movimento imutável'); END;
CREATE TABLE IF NOT EXISTS stock_movements(id INTEGER PRIMARY KEY, sku TEXT NOT NULL REFERENCES products(sku), user_id INTEGER REFERENCES users(id), kind TEXT NOT NULL CHECK(kind IN ('baseline','import','sale')), before_qty INTEGER NOT NULL CHECK(before_qty>=0), after_qty INTEGER NOT NULL CHECK(after_qty>=0), delta INTEGER NOT NULL CHECK(after_qty=before_qty+delta), sale_id TEXT REFERENCES sales(id), created TEXT DEFAULT CURRENT_TIMESTAMP, CHECK((kind='sale' AND sale_id IS NOT NULL AND delta<0) OR (kind<>'sale' AND sale_id IS NULL)));
CREATE INDEX IF NOT EXISTS stock_by_sku ON stock_movements(sku,id);
CREATE UNIQUE INDEX IF NOT EXISTS one_sale_stock_move ON stock_movements(sale_id,sku) WHERE kind='sale';
CREATE TRIGGER IF NOT EXISTS stock_no_update BEFORE UPDATE ON stock_movements BEGIN SELECT RAISE(ABORT,'Movimento de estoque imutável'); END;
CREATE TRIGGER IF NOT EXISTS stock_no_delete BEFORE DELETE ON stock_movements BEGIN SELECT RAISE(ABORT,'Movimento de estoque imutável'); END;
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''

def initialize():
    import json
    with connection() as c:
        if not POSTGRES:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript(SCHEMA)
            from .commerce import SCHEMA as COMMERCE_SCHEMA
            c.executescript(COMMERCE_SCHEMA)
            from .seed import SCHEMA as SEED_SCHEMA
            c.executescript(SEED_SCHEMA)
            from .profit import SCHEMA as PROFIT_SCHEMA
            c.executescript(PROFIT_SCHEMA)
            from .annual import SCHEMA as ANNUAL_SCHEMA
            from .receivables import SCHEMA as RECEIVABLE_SCHEMA
            c.executescript(ANNUAL_SCHEMA)
            c.executescript(RECEIVABLE_SCHEMA)
            from .consignment import SCHEMA as CONSIGNMENT_SCHEMA
            c.executescript(CONSIGNMENT_SCHEMA)
            from .durability import SCHEMA as DURABILITY_SCHEMA
            c.executescript(DURABILITY_SCHEMA)
            from .recovery import SCHEMA as RECOVERY_SCHEMA
            c.executescript(RECOVERY_SCHEMA)
            from .terminals import SCHEMA as TERMINAL_SCHEMA
            c.executescript(TERMINAL_SCHEMA)
            from .enrollment import SCHEMA as ENROLLMENT_SCHEMA
            c.executescript(ENROLLMENT_SCHEMA)
            c.execute('CREATE TABLE IF NOT EXISTS enrolled_operator_terminals(user_id INTEGER PRIMARY KEY REFERENCES users(id), terminal_code TEXT NOT NULL REFERENCES terminals(code))')
        if "backup_drive_state" not in columns(c, 'durability_jobs'):
            c.execute("ALTER TABLE durability_jobs ADD COLUMN backup_drive_state TEXT NOT NULL DEFAULT 'pending'")
    with connection(True) as c:
        from .drive_delivery import SCHEMA as DRIVE_DELIVERY_SCHEMA
        c.execute(DRIVE_DELIVERY_SCHEMA)
        from .erp_intake import PROOF_SCHEMA
        c.execute(PROOF_SCHEMA)
        from .terminals import migrate
        migrate(c)
        if "restricted" not in columns(c, 'terminals'):
            c.execute("ALTER TABLE terminals ADD COLUMN restricted INTEGER NOT NULL DEFAULT 0")
        if "coupon_code" not in columns(c, 'sales'):
            c.execute("ALTER TABLE sales ADD COLUMN coupon_code TEXT NOT NULL DEFAULT ''")
        from .presence import SCHEMA as PRESENCE_SCHEMA
        for statement in PRESENCE_SCHEMA.split(";"):
            if statement.strip(): c.execute(statement)
        from .promotions import SCHEMA as PROMOTION_SCHEMA
        for statement in PROMOTION_SCHEMA.split(";"):
            if statement.strip(): c.execute(statement)
        if 'mobile' not in columns(c, 'sessions'):
            c.execute('ALTER TABLE sessions ADD COLUMN mobile INTEGER NOT NULL DEFAULT 0')
        if 'mobile_only' not in columns(c, 'terminals'):
            c.execute('ALTER TABLE terminals ADD COLUMN mobile_only INTEGER NOT NULL DEFAULT 0')
        if "active" not in columns(c, 'products'):
            c.execute("ALTER TABLE products ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))")
        c.execute('CREATE TABLE IF NOT EXISTS product_history(id INTEGER PRIMARY KEY, sku TEXT NOT NULL, user_id INTEGER, event TEXT NOT NULL, changes TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)')
        c.execute('CREATE INDEX IF NOT EXISTS product_history_by_sku ON product_history(sku,id)')
        if 'deleted' not in columns(c, 'products'):
            c.execute("ALTER TABLE products ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0,1))")
        product_fields={
            'subtitle':'TEXT NOT NULL DEFAULT ''', 'author':'TEXT NOT NULL DEFAULT ''',
            'publisher':'TEXT NOT NULL DEFAULT ''', 'edition':'TEXT NOT NULL DEFAULT ''',
            'publication_year':'INTEGER', 'language':"TEXT NOT NULL DEFAULT 'Português'",
            'format':'TEXT NOT NULL DEFAULT ''', 'pages':'INTEGER', 'category':'TEXT NOT NULL DEFAULT ''',
            'keywords':'TEXT NOT NULL DEFAULT ''', 'description':'TEXT NOT NULL DEFAULT ''',
            'supplier':'TEXT NOT NULL DEFAULT ''', 'location':'TEXT NOT NULL DEFAULT ''',
            'min_stock':'INTEGER NOT NULL DEFAULT 0'
        }
        for field,definition in product_fields.items():
            if field not in columns(c,'products'):
                c.execute(f'ALTER TABLE products ADD COLUMN {field} {definition}')
        if "installments" not in columns(c, 'payments'):
            c.execute("ALTER TABLE payments ADD COLUMN installments INTEGER NOT NULL DEFAULT 1 CHECK(installments BETWEEN 1 AND 12)")
        if 'verified_register' not in columns(c, 'sessions'):
            c.execute('ALTER TABLE sessions ADD COLUMN verified_register INTEGER REFERENCES registers(id)')
        if 'cpf' not in columns(c, 'customers'):
            c.execute('ALTER TABLE customers ADD COLUMN cpf TEXT')
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS customer_cpf_unique ON customers(cpf) WHERE cpf IS NOT NULL")
        c.execute("INSERT INTO settings VALUES ('export_account',?) ON CONFLICT(key) DO NOTHING",('FEPI-PDV-'+secrets.token_hex(8),))
        if 'customer_id' not in columns(c, 'sales'):
            c.execute('ALTER TABLE sales ADD COLUMN customer_id INTEGER REFERENCES customers(id)')
        if 'seller_id' not in columns(c, 'sales'):
            c.execute('ALTER TABLE sales ADD COLUMN seller_id INTEGER REFERENCES users(id)')
        if 'stock_audited' not in columns(c, 'sales'):
            c.execute('ALTER TABLE sales ADD COLUMN stock_audited INTEGER NOT NULL DEFAULT 0 CHECK(stock_audited IN (0,1))')
        for table, fields in [('users',[('full_name','TEXT'),('cpf','TEXT')]),('sales',[('seller_name_snapshot','TEXT'),('operator_name_snapshot','TEXT'),('seller_cpf_masked','TEXT'),('operator_cpf_masked','TEXT'),('customer_cpf_masked','TEXT'),('customer_name_snapshot','TEXT')])]:
            cols=columns(c, table)
            for name,kind in fields:
                if name not in cols:c.execute(f'ALTER TABLE {table} ADD COLUMN {name} {kind}')
        register_columns=columns(c, 'registers')
        for name,kind in [('previous_id','INTEGER REFERENCES registers(id)'),('opening_reference','INTEGER'),('opening_reason','TEXT'),('closing_expected','INTEGER'),('closing_reason','TEXT')]:
            if name not in register_columns: c.execute(f'ALTER TABLE registers ADD COLUMN {name} {kind}')
        for name, permissions in ROLES.items():
            c.execute('INSERT INTO roles VALUES (?,?) ON CONFLICT(name) DO NOTHING',(name,json.dumps(permissions)))
        c.execute("UPDATE roles SET permissions=? WHERE name='Administrador'",(json.dumps(PERMISSIONS),))
        if not c.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            password_file = os.environ.get('PDV_ADMIN_PASSWORD_FILE')
            password = (Path(password_file).read_text(encoding='utf-8').rstrip('\r\n')
                        if password_file else os.environ.get('PDV_ADMIN_PASSWORD'))
            from .passwords import validate_password
            try: validate_password(password)
            except ValueError as e: raise RuntimeError(str(e)) from None
            c.execute('INSERT INTO users(username,password,role) VALUES (?,?,?)',('admin',hash_password(password),'Administrador'))
        mode = os.environ.get('PDV_MODE','demo')
        if mode not in ('demo','contingencia'): raise RuntimeError('PDV_MODE inválido')
        existing = c.execute("SELECT value FROM settings WHERE key='mode'").fetchone()
        if existing and existing['value']!=mode: raise RuntimeError('Use outro banco para mudar de modo.')
        c.execute("INSERT INTO settings VALUES ('mode',?) ON CONFLICT(key) DO NOTHING",(mode,))
        from .seed import load as load_initial_catalog
        load_initial_catalog(c)
        if mode=='demo' and not c.execute('SELECT 1 FROM products LIMIT 1').fetchone() and not c.execute("SELECT 1 FROM settings WHERE key='stock_ledger_initialized'").fetchone():
            c.executemany('INSERT INTO products(sku,barcode,name,price,stock,source) VALUES (?,?,?,?,?,?)', [('DEMO-01','9780000000001','Livro demonstrativo — estudo',3500,20,'demo'),('DEMO-02','9780000000002','Livro demonstrativo — reflexão',2800,15,'demo'),('DEMO-03','', 'Marcador de páginas',500,50,'demo')])

        from .stock import initialize_ledger
        initialize_ledger(c)
        from .profit import init as init_profit
        init_profit(c)
        from .annual import initialize as init_annual
        init_annual(c)
