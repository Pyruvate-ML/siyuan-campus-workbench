-- 数据库设计 v0.1 · schema_version 1
PRAGMA user_version = 1;

CREATE TABLE IF NOT EXISTS source_state (
    source          TEXT PRIMARY KEY
                    CHECK (source IN ('lms', 'library', 'timetable')),
    last_result     TEXT NOT NULL DEFAULT 'never'
                    CHECK (last_result IN ('never', 'ok', 'partial', 'failed', 'needs_login', 'captcha')),
    last_attempt_at TEXT,
    message         TEXT CHECK (message IS NULL OR length(message) <= 120),
    running         INTEGER NOT NULL DEFAULT 0 CHECK (running IN (0, 1))
);

CREATE TABLE IF NOT EXISTS snapshot (
    source         TEXT PRIMARY KEY
                   REFERENCES source_state (source) ON DELETE CASCADE,
    captured_at    TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('ok', 'partial')),
    schema_version INTEGER NOT NULL,
    payload        TEXT NOT NULL CHECK (json_valid(payload))
);

CREATE TABLE IF NOT EXISTS device (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
    token_hash   TEXT NOT NULL UNIQUE,
    created_at   TEXT NOT NULL,
    last_seen_at TEXT,
    revoked_at   TEXT
);

CREATE TABLE IF NOT EXISTS pairing_code (
    code_hash  TEXT PRIMARY KEY,
    expires_at TEXT NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
    used_at    TEXT
);

CREATE TABLE IF NOT EXISTS setting (
    key        TEXT PRIMARY KEY
               CHECK (key IN ('semester_start', 'period_profile')),
    value      TEXT NOT NULL CHECK (json_valid(value)),
    updated_at TEXT NOT NULL
);
