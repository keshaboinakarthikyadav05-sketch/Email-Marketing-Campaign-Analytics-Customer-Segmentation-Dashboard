import sqlite3
from pathlib import Path
from flask import current_app, g


def get_db_path() -> str:
    return current_app.config["DATABASE_PATH"]


def connect_db(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_db(get_db_path())
    return g.db


def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_schema(db_path: str, schema_path: str):
    """Create tables if they do not already exist. Never drops existing data."""
    conn = connect_db(db_path)
    try:
        with open(schema_path, "r", encoding="utf-8") as f:
            sql = f.read()
        conn.executescript(sql)
        conn.commit()
    finally:
        conn.close()


def log_audit(
    conn: sqlite3.Connection,
    user_id: int | None,
    entity_type: str,
    entity_id: int | str | None,
    action: str,
    details: str = "",
):
    conn.execute(
        """
        INSERT INTO audit_logs (user_id, entity_type, entity_id, action, details)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, entity_type, str(entity_id) if entity_id is not None else None, action, details),
    )


def init_app(app):
    app.teardown_appcontext(close_db)
