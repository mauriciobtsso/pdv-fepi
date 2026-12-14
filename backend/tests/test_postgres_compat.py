from pdv.db import PostgresCursor


def test_postgres_converts_qmark_placeholders():
    sql, params = PostgresCursor._replace_sql("SELECT * FROM users WHERE id=?")
    assert sql.endswith("id=%s")
    assert params is None


def test_postgres_maps_table_info_to_information_schema():
    sql, params = PostgresCursor._replace_sql("PRAGMA table_info(users)")
    assert "information_schema.columns" in sql
    assert params == ("users",)


def test_postgres_maps_insert_ignore():
    sql, params = PostgresCursor._replace_sql("INSERT OR IGNORE INTO roles VALUES (?,?)")
    assert sql.startswith("INSERT INTO roles")
    assert "?" not in sql
    assert params is None


def test_postgres_maps_settings_replace():
    sql, params = PostgresCursor._replace_sql("INSERT OR REPLACE INTO settings VALUES (?,?)")
    assert "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value" in sql
    assert params is None
