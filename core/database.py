"""
Database layer for Contract Risk Analyzer.
Uses SQLite with a schema initialization guard to avoid race conditions
on first run (multiple Streamlit reruns can otherwise attempt CREATE TABLE
concurrently and crash).
"""
import sqlite3
import os
import threading
import json
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.environ.get("DB_PATH", "data/db/app.db")
_init_lock = threading.Lock()
_initialized = False


def _ensure_dir():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)


@contextmanager
def get_connection():
    _ensure_dir()
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT,
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'admin')),
    created_at TEXT NOT NULL,
    last_login TEXT,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_size INTEGER,
    upload_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'processing', 'completed', 'failed')),
    raw_text TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    contract_type TEXT,
    parties TEXT,
    effective_date TEXT,
    expiry_date TEXT,
    payment_terms TEXT,
    renewal_clause TEXT,
    confidentiality_clause TEXT,
    termination_clause TEXT,
    responsibilities TEXT,
    executive_summary TEXT,
    key_obligations TEXT,
    important_dates TEXT,
    important_clauses TEXT,
    recommended_actions TEXT,
    overall_risk_score REAL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS risk_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    risk_type TEXT NOT NULL CHECK(risk_type IN ('missing_clause', 'high_risk_condition', 'ambiguous_statement', 'unusual_payment', 'legal_red_flag')),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('low', 'medium', 'high', 'critical')),
    confidence_score REAL NOT NULL,
    source_excerpt TEXT,
    FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS clause_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB,
    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    format TEXT NOT NULL CHECK(format IN ('pdf', 'docx')),
    file_path TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS system_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    details TEXT,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_user ON documents(user_id);
CREATE INDEX IF NOT EXISTS idx_analyses_document ON analyses(document_id);
CREATE INDEX IF NOT EXISTS idx_findings_analysis ON risk_findings(analysis_id);
CREATE INDEX IF NOT EXISTS idx_chunks_document ON clause_chunks(document_id);
"""


def init_db():
    """
    Idempotent, thread-safe schema initialization.
    Guards against the race condition where multiple Streamlit session
    threads try to create tables simultaneously on cold start.
    """
    global _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        _ensure_dir()
        with get_connection() as conn:
            conn.executescript(SCHEMA)
        _initialized = True


def log_action(user_id, action, details=None):
    init_db()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO system_logs (user_id, action, details, timestamp) VALUES (?, ?, ?, ?)",
            (user_id, action, json.dumps(details) if details else None, datetime.now(timezone.utc).isoformat()),
        )
