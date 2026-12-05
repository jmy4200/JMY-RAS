import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("JMY_DATABASE_PATH", "./jmy_ras.db")).expanduser()


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            platform TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            last_seen TEXT,
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
        );
        CREATE TABLE IF NOT EXISTS pairing_codes (
            code_hash TEXT PRIMARY KEY,
            expires_at REAL NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS pairing_attempt_limits (
            client_host TEXT PRIMARY KEY,
            window_started REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS owner_sessions (
            id TEXT PRIMARY KEY,
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            expires_at REAL NOT NULL,
            last_seen TEXT,
            revoked_at TEXT
        );
        CREATE TABLE IF NOT EXISTS owner_login_limits (
            client_host TEXT PRIMARY KEY,
            window_started REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event TEXT NOT NULL,
            device_id TEXT,
            details TEXT NOT NULL DEFAULT '{}',
            timestamp TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sync_events (
            event_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            note TEXT NOT NULL,
            client_created_at TEXT NOT NULL,
            received_at TEXT NOT NULL,
            FOREIGN KEY(device_id) REFERENCES devices(id)
        );
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evidence_items (
            id TEXT PRIMARY KEY,
            original_filename TEXT NOT NULL,
            storage_name TEXT NOT NULL UNIQUE,
            size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
            sha256 TEXT NOT NULL,
            media_type TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            collected_by TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evidence_custody (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evidence_id TEXT NOT NULL,
            action TEXT NOT NULL,
            actor_session_id TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}',
            timestamp TEXT NOT NULL,
            previous_hash TEXT NOT NULL DEFAULT '',
            event_hash TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(evidence_id) REFERENCES evidence_items(id)
        );
        CREATE INDEX IF NOT EXISTS idx_sync_events_received
            ON sync_events(received_at);
        CREATE INDEX IF NOT EXISTS idx_evidence_collected
            ON evidence_items(collected_at);
        CREATE INDEX IF NOT EXISTS idx_evidence_custody_item
            ON evidence_custody(evidence_id, id);
        CREATE INDEX IF NOT EXISTS idx_audit_events_device_id
            ON audit_events(device_id, id);
        """)

        custody_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(evidence_custody)")
        }
        if "previous_hash" not in custody_columns:
            conn.execute(
                "ALTER TABLE evidence_custody ADD COLUMN previous_hash TEXT NOT NULL DEFAULT ''"
            )
        if "event_hash" not in custody_columns:
            conn.execute(
                "ALTER TABLE evidence_custody ADD COLUMN event_hash TEXT NOT NULL DEFAULT ''"
            )

        # Migrate databases created before device revocation was introduced.
        device_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(devices)")
        }
        if "is_active" not in device_columns:
            conn.execute(
                """ALTER TABLE devices
                   ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1
                   CHECK (is_active IN (0, 1))"""
            )
