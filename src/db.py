"""Shared database setup.

Every step of the pipeline opens the database through `connect()`, so they all
agree on which columns exist. Older databases are upgraded in place: missing
columns are added and existing rows are kept.
"""

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT,
    url TEXT,
    career_url TEXT,
    source TEXT,
    description TEXT,
    search_query TEXT,
    score INTEGER DEFAULT 0,
    ats_type TEXT,
    status TEXT DEFAULT 'new',
    cv_path TEXT,
    cover_letter_path TEXT,
    applied_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(title, company)
)
"""

# Columns that databases created by earlier versions may be missing.
ADDED_COLUMNS = {
    "career_url": "TEXT",
    "description": "TEXT",
    "ats_type": "TEXT",
    "cv_path": "TEXT",
    "cover_letter_path": "TEXT",
    "applied_at": "TIMESTAMP",
}


def ensure_schema(conn):
    """Create the jobs table if needed and add any missing columns."""
    conn.execute(SCHEMA)
    existing = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    for column, column_type in ADDED_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} {column_type}")
    conn.commit()


def connect(db_path, timeout=30):
    """Open the database, creating its folder and table when missing."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=timeout)
    ensure_schema(conn)
    return conn
