"""SQLite database initialization and helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from flask import current_app, g


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT,
    upi_vpa TEXT,
    password_hash TEXT NOT NULL,
    app_pin_hash TEXT,
    pin_failed_attempts INTEGER NOT NULL DEFAULT 0,
    pin_locked_until TEXT,
    login_failed_attempts INTEGER NOT NULL DEFAULT 0,
    login_locked_until TEXT,
    preferred_language TEXT NOT NULL DEFAULT 'en',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webauthn_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    credential_id TEXT UNIQUE NOT NULL,
    public_key TEXT NOT NULL,
    sign_count INTEGER NOT NULL DEFAULT 0,
    device_name TEXT,
    transports TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_intents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id TEXT UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK(direction IN ('SENT', 'RECEIVED')),
    recipient_name TEXT,
    recipient_vpa TEXT NOT NULL,
    amount_paise INTEGER NOT NULL,
    note TEXT,
    source TEXT NOT NULL DEFAULT 'MANUAL',
    confirm_token_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING_CONFIRMATION',
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_id TEXT UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idempotency_key TEXT UNIQUE NOT NULL,
    intent_id TEXT REFERENCES payment_intents(intent_id),
    direction TEXT NOT NULL CHECK(direction IN ('SENT', 'RECEIVED')),
    counterparty_name TEXT,
    counterparty_vpa TEXT,
    amount_paise INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    note TEXT,
    provider TEXT NOT NULL,
    provider_order_id TEXT,
    provider_payment_id TEXT,
    provider_payout_id TEXT,
    provider_qr_id TEXT,
    upi_uri TEXT,
    status TEXT NOT NULL,
    status_reason TEXT,
    confirmed_via TEXT NOT NULL DEFAULT 'NONE',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tx_id TEXT,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    language TEXT NOT NULL DEFAULT 'en',
    content TEXT NOT NULL,
    intent_json TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tx_user_created ON transactions(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tx_provider_order ON transactions(provider_order_id);
CREATE INDEX IF NOT EXISTS idx_tx_provider_payment ON transactions(provider_payment_id);
CREATE INDEX IF NOT EXISTS idx_tx_provider_payout ON transactions(provider_payout_id);
CREATE INDEX IF NOT EXISTS idx_notif_user_created ON notifications(user_id, created_at DESC);
"""


def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection with row_factory enabled."""
    if "db" not in g:
        db_path = Path(current_app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        g.db = conn
    return g.db


def close_db(_exc: Any = None) -> None:
    """Close per-request database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app=None) -> None:
    """Create schema tables if they do not exist."""
    if app is not None:
        db_path = Path(app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path))
        try:
            conn.executescript(SCHEMA_SQL)
            conn.commit()
        finally:
            conn.close()
    else:
        db = get_db()
        db.executescript(SCHEMA_SQL)
        db.commit()
