-- QR Code-Enabled Smart Asset and Assignment Tracking System
-- Database schema v3 (Cycle 3)
--
-- Changes since v2 (Report #2):
--   * users / assets now carry the fields the application actually needs
--   * every relationship is declared with FOREIGN KEY ... REFERENCES
--   * borrow_logs was split into two tables:
--       assignments -> who holds which asset (one row per loan)
--       audit_log   -> every security-relevant event (scans, logins, denials)
--   * each asset has its own random qr_token, so every printed label is unique
--   * a partial unique index allows at most ONE open loan per asset

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    school_no     TEXT    NOT NULL UNIQUE,
    full_name     TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('admin', 'student')),
    password_hash TEXT    NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS assets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_code  TEXT    NOT NULL UNIQUE,              -- human label, e.g. LAB-OSC-01
    name        TEXT    NOT NULL,
    category    TEXT    NOT NULL,
    location    TEXT    NOT NULL,
    qr_token    TEXT    NOT NULL UNIQUE,              -- random, printed inside the QR
    status      TEXT    NOT NULL DEFAULT 'available'
                CHECK (status IN ('available', 'loaned', 'maintenance', 'retired')),
    created_by  INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS assignments (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id       INTEGER NOT NULL REFERENCES assets(id) ON DELETE RESTRICT,
    borrower_id    INTEGER NOT NULL REFERENCES users(id)  ON DELETE RESTRICT,
    issued_by      INTEGER NOT NULL REFERENCES users(id)  ON DELETE RESTRICT,
    checked_out_at TEXT    NOT NULL DEFAULT (datetime('now')),
    due_at         TEXT    NOT NULL,
    returned_at    TEXT,
    received_by    INTEGER REFERENCES users(id) ON DELETE RESTRICT,
    CHECK (returned_at IS NULL OR received_by IS NOT NULL)
);

-- At most one open (not yet returned) assignment per asset.
-- This is the database-level guard against two simultaneous check-outs.
CREATE UNIQUE INDEX IF NOT EXISTS ux_assignments_one_open
    ON assignments(asset_id) WHERE returned_at IS NULL;

CREATE INDEX IF NOT EXISTS ix_assignments_borrower ON assignments(borrower_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id   INTEGER REFERENCES users(id)  ON DELETE SET NULL,
    asset_id   INTEGER REFERENCES assets(id) ON DELETE SET NULL,
    action     TEXT    NOT NULL,
    detail     TEXT,
    ip         TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS ix_audit_created ON audit_log(created_at);
