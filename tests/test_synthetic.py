from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from dtp import db
from dtp.forecast.base import ForecastUnavailable
from dtp.service import DispatchService

D = date(2026, 1, 1)


@pytest.fixture()
def svc(cfg):
    return DispatchService(cfg)


def test_forecast_any_date_and_deterministic(svc):
    a = svc.compute_plan(date(2026, 3, 14), 1, 10)
    b = svc.compute_plan(date(2026, 3, 14), 1, 10)
    c = svc.compute_plan(date(2026, 3, 15), 1, 10)
    assert a.plan_hash == b.plan_hash and a.plan_hash != c.plan_hash
    assert a.summary["n_cells"] == 693
    assert svc.compute_plan(D, 2, 10).source == "Модель XGBoost"  # готовий файл має пріоритет


def test_alerts_status_and_summary(svc, cfg):
    when = datetime(2026, 1, 1, 12, 50, tzinfo=cfg.tz)
    st = svc.alerts.get_status(when)
    assert st.active is True and "12:41" in st.message
    st2 = svc.alerts.get_status(datetime(2026, 1, 1, 15, 0, tzinfo=cfg.tz))
    assert st2.active is False and "12:41–13:26" in st2.message
    assert "12:41–13:26" in svc.alerts.shift_summary(D, 2)
    assert svc.alerts.shift_summary(D, 1) == "У цю зміну тривог не було"


def test_alerts_persist_idempotent(svc, cfg):
    n1 = svc.alerts.persist_range(D, D)
    n2 = svc.alerts.persist_range(D, D)
    assert n1 == 3 and n2 == 0


def test_traffic_shape_and_rush_hour(svc):
    df = svc.traffic.congestion(D + timedelta(days=4), 17 * 60 + 30)  # п'ятниця, вечірній пік
    night = svc.traffic.congestion(D + timedelta(days=4), 3 * 60)
    assert len(df) == 693 and df["congestion"].between(0, 0.92).all()
    assert df["congestion"].mean() > night["congestion"].mean() + 0.1
    m = svc.traffic.shift_mean(D, 2)
    assert len(m) == 693


def test_traffic_persist(svc, cfg):
    added = svc.traffic.persist_day(D, 60)
    assert added == 693 * 3  # 00:00, 00:30, 01:00
    assert svc.traffic.persist_day(D, 60) == 0


def test_accidents_deterministic_and_bounded_by_clock(svc, cfg):
    start = datetime(2026, 1, 1, 0, 0, tzinfo=cfg.tz)
    end = start + timedelta(days=1)
    first = svc.accidents.load_between(start, end)
    second = svc.accidents.load_between(start, end)
    assert first.equals(second)
    now_iso = svc.now().isoformat()
    assert (first["accident_datetime"] <= now_iso).all()
    assert first["cell_id"].between(0, 692).all()


def test_accidents_past_day_stored_once(svc, cfg):
    d = D - timedelta(days=3)
    n1 = svc.accidents.ensure_day(d)
    n2 = svc.accidents.ensure_day(d)
    assert n2 == 0 and n1 >= 0
    with db.session(cfg.db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM accidents").fetchone()[0]
    assert total == n1


def test_prepare_history_runs_all_collectors(svc, cfg):
    svc.prepare_history()
    with db.session(cfg.db_path) as conn:
        rows = {r["key"]: r["last_status"] for r in conn.execute("SELECT key, last_status FROM collector_status")}
    assert {"alerts", "traffic", "accidents", "weather"} <= set(rows) and all(v == "ok" for k, v in rows.items() if k != "scheduler")
