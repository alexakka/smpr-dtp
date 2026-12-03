"""Локальне сховище даних (SQLite)."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS cells (
    cell_id      INTEGER PRIMARY KEY,
    lon          REAL NOT NULL,
    lat          REAL NOT NULL,
    district     TEXT,
    geometry_wkt TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_hash    TEXT NOT NULL,
    mode         TEXT NOT NULL,          -- auto | manual
    date         TEXT NOT NULL,
    shift        INTEGER NOT NULL,
    k            INTEGER NOT NULL,
    source       TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    UNIQUE (plan_hash, mode)
);

CREATE TABLE IF NOT EXISTS plan_cells (
    plan_id INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    cell_id INTEGER NOT NULL,
    rank    INTEGER NOT NULL,
    level   TEXT NOT NULL,
    mu      REAL NOT NULL,
    rr      REAL NOT NULL,
    p       REAL NOT NULL,
    PRIMARY KEY (plan_id, cell_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id      INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL,
    channel      TEXT NOT NULL,
    recipient    TEXT NOT NULL,
    cell_id      INTEGER NOT NULL,
    rank         INTEGER NOT NULL,
    level        TEXT NOT NULL,
    mu           REAL NOT NULL,
    rr           REAL NOT NULL,
    status       TEXT NOT NULL,
    text         TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS weather_cache (
    location     TEXT NOT NULL,
    date         TEXT NOT NULL,
    fetched_at   TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (location, date)
);

-- Журнал повітряних тривог (Львівський район)
CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    level       TEXT,
    area        TEXT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    source      TEXT
);

-- Знімки трафіку TomTom (накопичення для майбутнього дослідження)
CREATE TABLE IF NOT EXISTS traffic_snapshots (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    captured_at            TEXT NOT NULL,
    frc                    TEXT,
    current_speed          REAL,
    free_flow_speed        REAL,
    current_travel_time    REAL,
    free_flow_travel_time  REAL,
    confidence             REAL,
    road_closure           INTEGER,
    coordinates_json       TEXT,
    cell_id                INTEGER
);

-- Історія ДТП (data.gov.ua)
CREATE TABLE IF NOT EXISTS accidents (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    accident_datetime TEXT NOT NULL,
    lat               REAL,
    lon               REAL,
    cell_id           INTEGER,
    accident_type     TEXT,
    main_cause        TEXT,
    severity_json     TEXT
);

-- Службова таблиця: доби, для яких дані вже згенеровано
CREATE TABLE IF NOT EXISTS generated_days (
    kind TEXT NOT NULL,
    day  TEXT NOT NULL,
    PRIMARY KEY (kind, day)
);

CREATE TABLE IF NOT EXISTS collector_status (
    key         TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    mode        TEXT NOT NULL,           -- live
    schedule    TEXT NOT NULL,
    last_run    TEXT,
    last_status TEXT,
    message     TEXT
);

CREATE INDEX IF NOT EXISTS ix_notifications_plan ON notifications(plan_id);
CREATE INDEX IF NOT EXISTS ix_plans_created ON plans(created_at);
"""


def connect(db_path: Path | str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def session(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(db_path: Path | str) -> None:
    with session(db_path) as conn:
        conn.executescript(SCHEMA)
