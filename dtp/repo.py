"""Запити до сховища: комірки, плани, сповіщення, статуси колекторів."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

import pandas as pd

from .planning import PlanResult


# --- комірки ---------------------------------------------------------------
def load_cells(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT cell_id, lon, lat, district, geometry_wkt FROM cells ORDER BY cell_id", conn)


# --- плани -----------------------------------------------------------------
def save_plan(conn: sqlite3.Connection, plan: PlanResult, mode: str, created_at: str) -> tuple[int, bool]:
    """Зберігає план. Повертає (plan_id, created). Той самий план (hash+mode) вдруге не додається."""
    row = conn.execute(
        "SELECT id FROM plans WHERE plan_hash=? AND mode=?", (plan.plan_hash, mode)
    ).fetchone()
    if row:
        return int(row["id"]), False
    cur = conn.execute(
        "INSERT INTO plans(plan_hash, mode, date, shift, k, source, created_at, summary_json) VALUES (?,?,?,?,?,?,?,?)",
        (
            plan.plan_hash,
            mode,
            plan.date.isoformat(),
            plan.shift,
            plan.k,
            plan.source,
            created_at,
            json.dumps(plan.summary, ensure_ascii=False),
        ),
    )
    plan_id = int(cur.lastrowid)
    conn.executemany(
        "INSERT INTO plan_cells(plan_id, cell_id, rank, level, mu, rr, p) VALUES (?,?,?,?,?,?,?)",
        [
            (plan_id, int(r.cell_id), int(r.rank), r.level, float(r.mu_shift), float(r.rr), float(r.p))
            for r in plan.plan_cells.itertuples()
        ],
    )
    return plan_id, True


def list_plans(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT p.id, p.created_at, p.date, p.shift, p.k, p.mode, p.source, substr(p.plan_hash,1,8) AS hash,
               (SELECT COUNT(*) FROM notifications n WHERE n.plan_id = p.id) AS notifications
        FROM plans p ORDER BY p.id DESC
        """,
        conn,
    )


def plan_cells(conn: sqlite3.Connection, plan_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT pc.rank, pc.cell_id, pc.level, pc.mu, pc.rr, pc.p, c.district, c.lat, c.lon
        FROM plan_cells pc JOIN cells c ON c.cell_id = pc.cell_id
        WHERE pc.plan_id = ? ORDER BY pc.rank
        """,
        conn,
        params=(plan_id,),
    )


def plan_notification_summary(conn: sqlite3.Connection, plan_id: int) -> dict:
    rows = conn.execute(
        "SELECT recipient, COUNT(*) AS n, MIN(created_at) AS at FROM notifications WHERE plan_id=? GROUP BY recipient",
        (plan_id,),
    ).fetchall()
    return {"by_recipient": {r["recipient"]: int(r["n"]) for r in rows}, "at": rows[0]["at"] if rows else None}


# --- сповіщення ------------------------------------------------------------
def insert_notifications(conn: sqlite3.Connection, rows: list[dict]) -> None:
    conn.executemany(
        """INSERT INTO notifications(plan_id, created_at, channel, recipient, cell_id, rank, level, mu, rr, status, text, payload_json)
           VALUES (:plan_id,:created_at,:channel,:recipient,:cell_id,:rank,:level,:mu,:rr,:status,:text,:payload_json)""",
        rows,
    )


def plan_has_notifications(conn: sqlite3.Connection, plan_id: int) -> bool:
    return conn.execute("SELECT 1 FROM notifications WHERE plan_id=? LIMIT 1", (plan_id,)).fetchone() is not None


def list_notifications(conn: sqlite3.Connection, plan_id: int | None = None) -> pd.DataFrame:
    sql = """
        SELECT n.id, n.created_at, p.date, p.shift, n.recipient, n.rank, n.cell_id, n.level, n.mu, n.rr,
               n.channel, n.status, n.text, n.plan_id
        FROM notifications n JOIN plans p ON p.id = n.plan_id
    """
    params: tuple = ()
    if plan_id is not None:
        sql += " WHERE n.plan_id = ?"
        params = (plan_id,)
    sql += " ORDER BY n.id DESC"
    return pd.read_sql_query(sql, conn, params=params)


def reset_journal(conn: sqlite3.Connection) -> None:
    """Очищає плани та сповіщення (каскадно)."""
    conn.execute("DELETE FROM notifications")
    conn.execute("DELETE FROM plan_cells")
    conn.execute("DELETE FROM plans")


# --- статуси колекторів -----------------------------------------------------
def upsert_collector(conn: sqlite3.Connection, key: str, title: str, mode: str, schedule: str) -> None:
    conn.execute(
        """INSERT INTO collector_status(key, title, mode, schedule) VALUES (?,?,?,?)
           ON CONFLICT(key) DO UPDATE SET title=excluded.title, mode=excluded.mode, schedule=excluded.schedule""",
        (key, title, mode, schedule),
    )


def record_run(conn: sqlite3.Connection, key: str, status: str, message: str, at: datetime) -> None:
    conn.execute(
        "UPDATE collector_status SET last_run=?, last_status=?, message=? WHERE key=?",
        (at.isoformat(timespec="seconds"), status, message, key),
    )


def list_collectors(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        "SELECT key, title, mode, schedule, last_run, last_status, message FROM collector_status ORDER BY key", conn
    )


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    names = ["cells", "plans", "plan_cells", "notifications", "weather_cache", "alerts", "traffic_snapshots", "accidents"]
    return {n: int(conn.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0]) for n in names}
