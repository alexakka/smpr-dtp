import json
from datetime import date, datetime
from unittest.mock import MagicMock

import pytest
import requests

from dtp import db, repo
from dtp.config import now, shift_of, shift_label, get_config
from dtp.providers.weather import VisualCrossingWeather
from dtp.seed import ensure_seeded
from dtp.service import DispatchService

D = date(2026, 1, 1)


def test_shift_of_and_label():
    assert [shift_of(datetime(2026, 1, 1, h)) for h in (0, 5, 6, 11, 12, 18, 23)] == [0, 0, 1, 1, 2, 3, 3]
    assert shift_label(2) == "12:00–18:00"


def test_system_clock_keeps_time_of_day():
    c = get_config(system_date=D)
    n = now(c)
    assert n.date() == D


def test_seed_idempotent(cfg):
    assert ensure_seeded(cfg) == 693
    assert ensure_seeded(cfg) == 693


def test_shift_job_idempotent_and_notifications(cfg):
    svc = DispatchService(cfg)
    when = datetime(2026, 1, 1, 13, 0, tzinfo=cfg.tz)
    r1 = svc.run_shift_job(when)
    assert r1.plan_created and r1.dispatch.status == "sent" and r1.dispatch.count == 20
    r2 = svc.run_shift_job(when)
    assert not r2.plan_created and r2.plan_id == r1.plan_id
    assert r2.dispatch.status == "duplicate" and r2.dispatch.count == 0
    with db.session(cfg.db_path) as conn:
        assert len(repo.list_notifications(conn, plan_id=r1.plan_id)) == 20
        assert len(repo.list_plans(conn)) == 1


def test_manual_plan_no_notifications(cfg):
    svc = DispatchService(cfg)
    plan = svc.compute_plan(D, 0, 15)
    svc.save_manual_plan(plan)
    svc.save_manual_plan(plan)
    with db.session(cfg.db_path) as conn:
        assert len(repo.list_plans(conn)) == 1
        assert len(repo.list_notifications(conn)) == 0


def test_reset_journal(cfg):
    svc = DispatchService(cfg)
    svc.run_shift_job(datetime(2026, 1, 1, 1, 0, tzinfo=cfg.tz))
    svc.reset_journal()
    with db.session(cfg.db_path) as conn:
        assert len(repo.list_notifications(conn)) == 0


# --- погода -----------------------------------------------------------------
PAYLOAD = {"days": [{"hours": [
    {"datetime": f"{h:02d}:00:00", "temp": float(h), "humidity": 80.0, "precip": 0.5 if h == 13 else 0.0,
     "windspeed": 10.0 + h, "winddir": 90, "pressure": 1000, "visibility": 10.0, "cloudcover": 50,
     "conditions": "Rain" if h >= 12 else "Clear"} for h in range(24)]}]}


def _resp(status=200, payload=None):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload or PAYLOAD
    if status >= 400:
        err = requests.HTTPError(f"{status} for url: ...key=SECRETKEY123")
        err.response = r
        r.raise_for_status.side_effect = err
    return r


def test_weather_parse_and_shift_slice(cfg):
    sess = MagicMock()
    sess.get.return_value = _resp()
    w = VisualCrossingWeather(cfg, session=sess)
    res = w.get_shift_weather(D, 2)
    assert res.source == "live"
    assert list(res.hours["hour"]) == [12, 13, 14, 15, 16, 17]
    assert res.summary["temp_min"] == 12.0 and res.summary["temp_max"] == 17.0
    assert res.summary["precip_sum"] == 0.5
    # другий виклик — з кешу (минула дата кешується назавжди)
    res2 = w.get_shift_weather(D, 2)
    assert res2.source == "cache" and sess.get.call_count == 1


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_weather_http_errors_hide_key(cfg, status):
    sess = MagicMock()
    sess.get.return_value = _resp(status)
    payload, source, message = VisualCrossingWeather(cfg, session=sess)._day(D)
    assert payload is None and source == "unavailable"
    assert "SECRETKEY123" not in message and str(status) in message


def test_weather_connection_error_hides_key(cfg):
    sess = MagicMock()
    sess.get.side_effect = requests.ConnectionError("proxy ... key=SECRETKEY123")
    payload, source, message = VisualCrossingWeather(cfg, session=sess)._day(D)
    assert payload is None and "SECRETKEY123" not in message


def test_weather_timeout(cfg):
    sess = MagicMock()
    sess.get.side_effect = requests.Timeout()
    assert "не відповів" in VisualCrossingWeather(cfg, session=sess)._day(D)[2]


def test_weather_no_key_uses_climate_estimate(tmp_path):
    c = get_config(db_path=tmp_path / "x.db", vc_api_key="")
    ensure_seeded(c)
    res = VisualCrossingWeather(c, session=MagicMock()).get_shift_weather(D, 0)
    assert res.ok and res.source == "estimate" and len(res.hours) == 6


def test_weather_service_down_falls_back_to_estimate(cfg):
    sess = MagicMock()
    sess.get.side_effect = requests.ConnectionError("x")
    res = VisualCrossingWeather(cfg, session=sess).get_shift_weather(D, 2)
    assert res.ok and res.source == "estimate" and "SECRETKEY123" not in res.message
    again = VisualCrossingWeather(cfg, session=sess).get_shift_weather(D, 2)
    assert res.summary == again.summary  # детермінований


def test_weather_cache_fallback_when_service_down(cfg):
    ensure_seeded(cfg)
    w = VisualCrossingWeather(cfg, session=MagicMock())
    w._cache_put(date(2026, 12, 31), PAYLOAD)  # майбутня дата → TTL; підроблюємо застарілий запис
    with db.session(cfg.db_path) as conn:
        conn.execute("UPDATE weather_cache SET fetched_at='2000-01-01T00:00:00+00:00'")
    w.http.get.side_effect = requests.ConnectionError("x")
    res = w.get_shift_weather(date(2026, 12, 31), 1)
    assert res.source == "cache" and res.hours is not None and len(res.hours) == 6
