# Copyright (C) 2026 Data Quest Consults Ltd. All rights reserved.
"""SQLite storage layer."""
import os
import sqlite3
import threading
from pathlib import Path

DATA_DIR = Path(os.environ.get("DQUEST_DATA", Path(__file__).resolve().parent.parent / "data"))

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    pw_hash TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS invites (
    code TEXT PRIMARY KEY,
    note TEXT DEFAULT '',
    created_by INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    expires_at TEXT NOT NULL,
    used_by INTEGER,
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- single-use links sent by email (password reset, email confirmation); only a hash of the token is kept
CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    email TEXT,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    question TEXT DEFAULT '',
    criteria_include TEXT DEFAULT '',
    criteria_exclude TEXT DEFAULT '',
    highlight_include TEXT DEFAULT '',
    highlight_exclude TEXT DEFAULT '',
    exclusion_reasons TEXT DEFAULT '["Wrong population","Wrong intervention","Wrong comparator","Wrong outcome","Wrong study design","Full text not retrievable","Not in English","Duplicate publication"]',
    reviewers_required INTEGER DEFAULT 2,
    blind INTEGER DEFAULT 1,
    prisma_extra TEXT DEFAULT '{}',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS members (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'reviewer',   -- owner | reviewer
    PRIMARY KEY (project_id, user_id)
);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    filename TEXT,
    source_name TEXT,
    source_type TEXT DEFAULT 'database',  -- database | register | other
    record_count INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS refs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    import_id INTEGER REFERENCES imports(id) ON DELETE SET NULL,
    title TEXT DEFAULT '',
    abstract TEXT DEFAULT '',
    authors TEXT DEFAULT '',
    year TEXT DEFAULT '',
    journal TEXT DEFAULT '',
    volume TEXT DEFAULT '',
    issue TEXT DEFAULT '',
    pages TEXT DEFAULT '',
    doi TEXT DEFAULT '',
    pmid TEXT DEFAULT '',
    url TEXT DEFAULT '',
    keywords TEXT DEFAULT '',
    duplicate_of INTEGER REFERENCES refs(id) ON DELETE SET NULL,
    ta_final TEXT,          -- resolved decision override: include | exclude
    ft_final TEXT,
    ft_final_reason TEXT,
    pdf_name TEXT,
    fulltext TEXT,
    ml_score REAL,
    llm_score REAL,
    llm_decision TEXT,
    llm_reason TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_refs_project ON refs(project_id);

CREATE TABLE IF NOT EXISTS votes (
    id INTEGER PRIMARY KEY,
    ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    stage TEXT NOT NULL,           -- ta | ft
    decision TEXT NOT NULL,        -- include | exclude | maybe
    reason TEXT DEFAULT '',
    note TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ref_id, user_id, stage)
);
CREATE INDEX IF NOT EXISTS idx_votes_ref ON votes(ref_id);

CREATE TABLE IF NOT EXISTS dedup_dismissed (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    a INTEGER NOT NULL,
    b INTEGER NOT NULL,
    PRIMARY KEY (project_id, a, b)
);

CREATE TABLE IF NOT EXISTS rob_templates (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    definition TEXT NOT NULL      -- JSON: {domains:[{key,name,hint}], judgments:[...], overall:[...]}
);

CREATE TABLE IF NOT EXISTS rob_assessments (
    id INTEGER PRIMARY KEY,
    ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,     -- 0 = consensus
    template TEXT NOT NULL,       -- builtin key or 'custom:<id>'
    answers TEXT NOT NULL DEFAULT '{}',   -- {domain_key: {judgment, support}}
    overall TEXT DEFAULT '',
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ref_id, user_id, template)
);

CREATE TABLE IF NOT EXISTS extraction_fields (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    ftype TEXT NOT NULL DEFAULT 'text',   -- text | longtext | number | select | boolean
    options TEXT DEFAULT '[]',
    hint TEXT DEFAULT '',
    position INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS reporting_items (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    checklist TEXT NOT NULL,
    item TEXT NOT NULL,
    status TEXT DEFAULT '',        -- done | partial | na | ''
    location TEXT DEFAULT '',      -- section / page where reported
    PRIMARY KEY (project_id, checklist, item)
);

CREATE TABLE IF NOT EXISTS grade_outcomes (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    data TEXT NOT NULL DEFAULT '{}',
    position INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ma_analyses (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    data_type TEXT NOT NULL,      -- binary | continuous | proportion | generic
    measure TEXT NOT NULL,        -- OR RR RD MD SMD PLO PFT PRAW GEN GENLOG
    settings TEXT NOT NULL DEFAULT '{}',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ma_rows (
    id INTEGER PRIMARY KEY,
    analysis_id INTEGER NOT NULL REFERENCES ma_analyses(id) ON DELETE CASCADE,
    ref_id INTEGER REFERENCES refs(id) ON DELETE SET NULL,
    label TEXT NOT NULL,
    subgroup TEXT DEFAULT '',
    included INTEGER DEFAULT 1,
    data TEXT NOT NULL DEFAULT '{}',
    position INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS labels (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#2f5fd0',
    UNIQUE (project_id, name)
);
CREATE TABLE IF NOT EXISTS ref_labels (
    ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
    label_id INTEGER NOT NULL REFERENCES labels(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (ref_id, label_id)
);
CREATE TABLE IF NOT EXISTS ai_extractions (
    ref_id INTEGER PRIMARY KEY REFERENCES refs(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',   -- {field_id: {"value": ..., "evidence": ...}}
    source TEXT DEFAULT '',            -- PDF | full text | abstract
    model TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS qual_codes (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES qual_codes(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    position INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS qual_excerpts (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    kind TEXT DEFAULT 'participant',   -- participant | author (quotation or the authors' interpretation)
    location TEXT DEFAULT '',          -- page, section or line
    memo TEXT DEFAULT '',
    created_by INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS qual_excerpt_codes (
    excerpt_id INTEGER NOT NULL REFERENCES qual_excerpts(id) ON DELETE CASCADE,
    code_id INTEGER NOT NULL REFERENCES qual_codes(id) ON DELETE CASCADE,
    PRIMARY KEY (excerpt_id, code_id)
);
CREATE TABLE IF NOT EXISTS qual_findings (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    data TEXT NOT NULL DEFAULT '{}',   -- statement, explanation, code_ids, cerqual components, overall
    position INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS extractions (
    id INTEGER PRIMARY KEY,
    ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,     -- 0 = consensus
    data TEXT NOT NULL DEFAULT '{}',   -- {field_id: value}
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ref_id, user_id)
);

-- personal API keys and single sign-on; see access.py (only hashes of keys and states are kept)
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    key_hash TEXT UNIQUE NOT NULL,
    prefix TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_used_at TEXT
);
CREATE TABLE IF NOT EXISTS sso_states (
    state_hash TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sso_identities (
    issuer TEXT NOT NULL,
    subject TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (issuer, subject)
);

-- organisations own reviews; see orgs.py
CREATE TABLE IF NOT EXISTS orgs (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS org_members (
    org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'member',   -- admin | member | viewer
    PRIMARY KEY (org_id, user_id)
);
"""

_local = threading.local()
_init_lock = threading.Lock()
_initialized = set()   # database paths whose schema and migrations have run in this process


def db_path() -> Path:
    return Path(os.environ.get("DQUEST_DB", DATA_DIR / "dquest.db"))


def get_conn() -> sqlite3.Connection:
    path = str(db_path())
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Each thread has its own connection. Wait up to 30 s for another writer instead of failing
        # with "database is locked", and set up the schema once per process: several threads
        # opening their first connection at the same moment must not all run it concurrently.
        conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA foreign_keys = ON")
        with _init_lock:
            if path not in _initialized:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.executescript(SCHEMA)
                _migrate(conn)
                _initialized.add(path)
        _local.conn = conn
        _local.path = path
    return conn


MIGRATIONS = {
    "projects": [("review_type", "TEXT DEFAULT 'systematic_review'"), ("framework", "TEXT DEFAULT '{}'"),
                 ("stop_sample", "TEXT"), ("registration", "TEXT DEFAULT ''"),
                 ("conflict_rule", "TEXT DEFAULT 'owner'"), ("org_id", "INTEGER")],
    "users": [("is_admin", "INTEGER DEFAULT 0"), ("deleted", "INTEGER DEFAULT 0"), ("agreed_at", "TEXT"),
              ("email", "TEXT"), ("email_verified_at", "TEXT")],
    "imports": [("search_query", "TEXT DEFAULT ''"), ("search_date", "TEXT DEFAULT ''"), ("decisions_from", "TEXT DEFAULT ''")],
    "refs": [("import_note", "TEXT DEFAULT ''")],
}


def _migrate(conn):
    """Add columns introduced after a database was created (keeps old desktop data usable)."""
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, decl in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    conn.commit()


def get_setting(key, default=None):
    r = get_conn().execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_setting(key, value):
    execute("INSERT INTO app_settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def rows(sql, params=()):
    return [dict(r) for r in get_conn().execute(sql, params).fetchall()]


def row(sql, params=()):
    r = get_conn().execute(sql, params).fetchone()
    return dict(r) if r else None


def execute(sql, params=()):
    conn = get_conn()
    cur = conn.execute(sql, params)
    conn.commit()
    return cur
