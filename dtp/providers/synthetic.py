"""Синтетичні джерела даних: працюють без зовнішніх сервісів.

Усі генератори детерміновані: результат залежить лише від дати (та номера комірки),
тому повторні запуски й різні сесії бачать однакові дані. Кожен клас має той самий
інтерфейс, що й реальне джерело, тож заміна на справжнє джерело — це підміна класу
в `dtp/service.py`.

* SyntheticAlerts    — журнал повітряних тривог Львівського району
* SyntheticTraffic   — знімки трафіку з кроком 30 хв (індекс затору на комірку)
* SyntheticAccidents — ДТП, семпльовані з пуассонівської інтенсивності μ
* synthetic_weather_payload — погодинна погода у форматі Visual Crossing
* SyntheticForecastProvider (у dtp/forecast/synthetic_provider.py) — μ для дат без готового прогнозу
"""
from __future__ import annotations

import json
import math
import zlib
from datetime import date, datetime, time, timedelta
from typing import Callable

import numpy as np
import pandas as pd

from .. import db, repo
from ..config import Config, now
from .base import AlertStatus, Collector

CITY_CENTER = (49.8419, 24.0315)  # пл. Ринок


def rng_for(kind: str, *parts) -> np.random.Generator:
    """Детермінований генератор: однаковий для однакових (kind, parts) у будь-якому запуску."""
    key = ":".join([kind, *map(str, parts)]).encode("utf-8")
    return np.random.default_rng(zlib.crc32(key))


def _dt(cfg: Config, d: date, minutes: int) -> datetime:
    return datetime.combine(d, time(0, 0), tzinfo=cfg.tz) + timedelta(minutes=minutes)


# ---------------------------------------------------------------------------------------
# Повітряні тривоги
# ---------------------------------------------------------------------------------------
class SyntheticAlerts(Collector):
    key = "alerts"
    title = "Повітряні тривоги (Львівський район)"
    mode = "live"
    schedule = "за подією (після надходження сповіщення)"

    FIXED = {  # доба, на якій показуємо готовий прогноз
        date(2026, 1, 1): [(2 * 60 + 48, 3 * 60 + 41), (12 * 60 + 41, 13 * 60 + 26), (19 * 60 + 5, 20 * 60 + 12)],
    }

    def __init__(self, cfg: Config):
        self.cfg = cfg

    # -- генерація подій --------------------------------------------------------
    def events_for(self, d: date) -> list[tuple[datetime, datetime]]:
        if d in self.FIXED:
            spans = self.FIXED[d]
        else:
            g = rng_for("alerts", d.isoformat())
            n = int(g.choice([0, 1, 1, 2, 2, 3]))
            spans, cursor = [], 0
            for _ in range(n):
                start = cursor + int(g.integers(60, 6 * 60))
                dur = int(g.integers(25, 96))
                if start + dur >= 24 * 60:
                    break
                spans.append((start, start + dur))
                cursor = start + dur
        return [(_dt(self.cfg, d, a), _dt(self.cfg, d, b)) for a, b in spans]

    def shift_events(self, d: date, shift: int) -> list[tuple[datetime, datetime]]:
        s0 = _dt(self.cfg, d, shift * 360)
        s1 = s0 + timedelta(hours=6)
        return [(a, b) for a, b in self.events_for(d) if a < s1 and b > s0]

    # -- статус -----------------------------------------------------------------
    def get_status(self, when: datetime | None = None) -> AlertStatus:
        when = when or now(self.cfg)
        events = self.events_for(when.date())
        for a, b in events:
            if a <= when < b:
                mins = int((when - a).total_seconds() // 60)
                return AlertStatus(True, "alerts", f"Триває з {a:%H:%M}, уже {mins} хв")
        past = [(a, b) for a, b in events if b <= when]
        if past:
            a, b = past[-1]
            return AlertStatus(False, "alerts", f"Остання сьогодні: {a:%H:%M}–{b:%H:%M} ({int((b - a).total_seconds() // 60)} хв)")
        nxt = [a for a, _ in events if a > when]
        return AlertStatus(False, "alerts", "Сьогодні тривог ще не було")

    def shift_summary(self, d: date, shift: int) -> str:
        ev = self.shift_events(d, shift)
        if not ev:
            return "У цю зміну тривог не було"
        total = sum(int((b - a).total_seconds() // 60) for a, b in ev)
        spans = ", ".join(f"{a:%H:%M}–{b:%H:%M}" for a, b in ev)
        return f"Тривог за зміну: {len(ev)} ({spans}), разом {total} хв"

    # -- збереження -------------------------------------------------------------
    def persist_range(self, d0: date, d1: date) -> int:
        added = 0
        with db.session(self.cfg.db_path) as conn:
            d = d0
            while d <= d1:
                for a, b in self.events_for(d):
                    exists = conn.execute("SELECT 1 FROM alerts WHERE started_at=?", (a.isoformat(),)).fetchone()
                    if not exists:
                        conn.execute(
                            "INSERT INTO alerts(level, area, started_at, finished_at, source) VALUES (?,?,?,?,?)",
                            ("повітряна тривога", "Львівський район", a.isoformat(), b.isoformat(), "alerts"),
                        )
                        added += 1
                d += timedelta(days=1)
        return added

    def run(self) -> str:
        today = now(self.cfg).date()
        added = self.persist_range(today - timedelta(days=30), today)
        return f"Оновлено журнал тривог, нових записів: {added}"


# ---------------------------------------------------------------------------------------
# Трафік (TomTom)
# ---------------------------------------------------------------------------------------
class SyntheticTraffic(Collector):
    key = "traffic"
    title = "Дорожній трафік (TomTom)"
    mode = "live"
    schedule = "кожні 30 хв"

    STEP_MIN = 30

    def __init__(self, cfg: Config, cells_fn: Callable[[], pd.DataFrame]):
        self.cfg = cfg
        self.cells_fn = cells_fn
        self._geo: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None

    def _geometry(self):
        if self._geo is None:
            c = self.cells_fn()
            ids = c["cell_id"].to_numpy(dtype=int)
            dy = (c["lat"].to_numpy() - CITY_CENTER[0]) * 111.2
            dx = (c["lon"].to_numpy() - CITY_CENTER[1]) * 111.2 * math.cos(math.radians(CITY_CENTER[0]))
            dist = np.hypot(dx, dy)
            self._geo = (ids, np.exp(-dist / 3.6), dist)
        return self._geo

    @staticmethod
    def _profile(hour: float, weekend: bool) -> float:
        g = lambda mu, s: math.exp(-(((hour - mu) / s) ** 2))
        p = 0.08 + 0.50 * g(8.3, 1.3) + 0.62 * g(17.4, 1.7) + 0.28 * g(13.0, 2.4)
        return p * (0.62 if weekend else 1.0)

    def congestion(self, d: date, minute_of_day: int) -> pd.DataFrame:
        """Індекс затору 0…1 (частка втраченої швидкості) для всіх комірок на момент доби."""
        ids, central, _ = self._geometry()
        base = self._profile(minute_of_day / 60, d.weekday() >= 5)
        g = rng_for("traffic", d.isoformat(), minute_of_day)
        noise = g.normal(0, 0.05, size=len(ids))
        r = np.clip(0.04 + 1.05 * base * (0.30 + 0.70 * central) + noise, 0.0, 0.92)
        free = 34 + 26 * (1 - central)
        return pd.DataFrame({"cell_id": ids, "congestion": r, "free_flow_speed": free})

    def shift_mean(self, d: date, shift: int) -> dict[int, float]:
        steps = range(shift * 360, (shift + 1) * 360, self.STEP_MIN)
        acc = None
        for m in steps:
            cur = self.congestion(d, m)["congestion"].to_numpy()
            acc = cur if acc is None else acc + cur
        ids = self._geometry()[0]
        return dict(zip(ids.tolist(), (acc / len(steps)).tolist()))

    # -- збереження -------------------------------------------------------------
    def _rows(self, d: date, minute: int) -> list[tuple]:
        df = self.congestion(d, minute)
        at = _dt(self.cfg, d, minute).isoformat()
        out = []
        for r in df.itertuples():
            cur = float(r.free_flow_speed * (1 - r.congestion))
            out.append(
                (at, "FRC3", round(cur, 1), round(float(r.free_flow_speed), 1),
                 round(0.5 / max(cur, 1) * 3600, 1), round(0.5 / float(r.free_flow_speed) * 3600, 1),
                 0.9, 0, None, int(r.cell_id))
            )
        return out

    def persist_day(self, d: date, until_minute: int) -> int:
        added = 0
        with db.session(self.cfg.db_path) as conn:
            for m in range(0, min(until_minute, 24 * 60 - 1) + 1, self.STEP_MIN):
                at = _dt(self.cfg, d, m).isoformat()
                if conn.execute("SELECT 1 FROM traffic_snapshots WHERE captured_at=? LIMIT 1", (at,)).fetchone():
                    continue
                rows = self._rows(d, m)
                conn.executemany(
                    "INSERT INTO traffic_snapshots(captured_at, frc, current_speed, free_flow_speed, current_travel_time,"
                    " free_flow_travel_time, confidence, road_closure, coordinates_json, cell_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
                added += len(rows)
        return added

    def run(self) -> str:
        t = now(self.cfg)
        minute = t.hour * 60 + (t.minute // self.STEP_MIN) * self.STEP_MIN
        added = self.persist_day(t.date(), minute)
        return f"Знімок трафіку {t:%H:%M}: нових записів {added}"


# ---------------------------------------------------------------------------------------
# ДТП (data.gov.ua)
# ---------------------------------------------------------------------------------------
ACCIDENT_TYPES = (
    ("Зіткнення транспортних засобів", 0.52),
    ("Наїзд на пішохода", 0.24),
    ("Наїзд на перешкоду", 0.10),
    ("Наїзд на велосипедиста", 0.06),
    ("Перекидання", 0.03),
    ("Наїзд на стоячий транспортний засіб", 0.05),
)
ACCIDENT_CAUSES = (
    ("Порушення правил маневрування", 0.28),
    ("Перевищення безпечної швидкості", 0.24),
    ("Непредставлення переваги в русі", 0.22),
    ("Недотримання безпечної дистанції", 0.14),
    ("Порушення правил проїзду пішохідних переходів", 0.12),
)


class SyntheticAccidents(Collector):
    key = "accidents"
    title = "ДТП"
    mode = "paused"
    schedule = "щодоби"

    SEED_SALT = 5  # фіксує «реалізацію» випадкового процесу

    def __init__(self, cfg: Config, cells_fn: Callable[[], pd.DataFrame], slots_fn: Callable[[date], pd.DataFrame]):
        self.cfg = cfg
        self.cells_fn = cells_fn
        self.slots_fn = slots_fn

    def _simulate_day(self, d: date) -> pd.DataFrame:
        slots = self.slots_fn(d)
        cells = self.cells_fn().set_index("cell_id")
        g = rng_for("accidents", d.isoformat(), self.SEED_SALT)
        recs = []
        for r in slots.itertuples():
            n = int(g.poisson(float(r.mu)))
            for _ in range(n):
                c = cells.loc[int(r.cell_id)]
                h0 = int(str(r.slot_start)[:2])
                minute = h0 * 60 + int(g.integers(0, 180))
                recs.append(
                    {
                        "accident_datetime": _dt(self.cfg, d, minute).isoformat(),
                        "lat": float(c["lat"]) + float(g.uniform(-0.0018, 0.0018)),
                        "lon": float(c["lon"]) + float(g.uniform(-0.0026, 0.0026)),
                        "cell_id": int(r.cell_id),
                        "accident_type": str(g.choice([t for t, _ in ACCIDENT_TYPES], p=[p for _, p in ACCIDENT_TYPES])),
                        "main_cause": str(g.choice([t for t, _ in ACCIDENT_CAUSES], p=[p for _, p in ACCIDENT_CAUSES])),
                        "severity_json": json.dumps({"injured": int(g.choice([0, 1, 1, 2], p=[.45, .35, .12, .08])), "killed": 0}),
                    }
                )
        return pd.DataFrame(recs, columns=["accident_datetime", "lat", "lon", "cell_id", "accident_type", "main_cause", "severity_json"])

    def ensure_day(self, d: date) -> int:
        """Дописує в БД ДТП доби, що вже відбулися на «поточний» момент. Ідемпотентно."""
        t = now(self.cfg)
        if d > t.date():
            return 0
        day_start = _dt(self.cfg, d, 0).isoformat()
        day_end = _dt(self.cfg, d, 24 * 60).isoformat()
        with db.session(self.cfg.db_path) as conn:
            done = conn.execute("SELECT 1 FROM generated_days WHERE kind='accidents' AND day=?", (d.isoformat(),)).fetchone()
            if done:
                return 0
            df = self._simulate_day(d)
            if d == t.date():
                # симуляція детермінована, тому сьогоднішні записи лише доповнюються з плином часу
                df = df[df["accident_datetime"] <= t.isoformat()]
                conn.execute("DELETE FROM accidents WHERE accident_datetime>=? AND accident_datetime<?", (day_start, day_end))
            else:
                conn.execute("INSERT OR REPLACE INTO generated_days(kind, day) VALUES ('accidents', ?)", (d.isoformat(),))
            if not df.empty:
                df.to_sql("accidents", conn, if_exists="append", index=False)
            return len(df)

    def load_between(self, start: datetime, end: datetime) -> pd.DataFrame:
        d = start.date()
        while d <= end.date():
            self.ensure_day(d)
            d += timedelta(days=1)
        with db.session(self.cfg.db_path) as conn:
            return pd.read_sql_query(
                "SELECT accident_datetime, cell_id, lat, lon, accident_type, main_cause, severity_json FROM accidents "
                "WHERE accident_datetime>=? AND accident_datetime<? ORDER BY accident_datetime",
                conn,
                params=(start.isoformat(), end.isoformat()),
            )

    def history_range(self):
        with db.session(self.cfg.db_path) as conn:
            row = conn.execute("SELECT MIN(accident_datetime), MAX(accident_datetime) FROM accidents").fetchone()
        if not row or row[0] is None:
            return None
        return datetime.fromisoformat(row[0]).date(), datetime.fromisoformat(row[1]).date()

    def run(self) -> str:
        t = now(self.cfg)
        added = 0
        for k in range(0, 31):
            added += self.ensure_day(t.date() - timedelta(days=k))
        return f"Оновлено базу ДТП, додано записів: {added}"


# ---------------------------------------------------------------------------------------
# Погода
# ---------------------------------------------------------------------------------------
def synthetic_weather_payload(d: date) -> dict:
    """Погодинна погода для Львова у форматі відповіді Visual Crossing (клімат + добовий випадковий фон)."""
    g = rng_for("weather", d.isoformat())
    doy = d.timetuple().tm_yday
    base = 7.8 - 10.8 * math.cos(2 * math.pi * (doy - 20) / 365) + float(g.normal(0, 2.6))
    wet = g.random() < (0.42 if base < 2 else 0.33)
    cloud0 = float(g.uniform(35, 95)) if wet else float(g.uniform(5, 90))
    wind0 = float(g.uniform(6, 20))
    wet_hours = set(int(h) for h in g.choice(24, size=int(g.integers(3, 10)), replace=False)) if wet else set()
    hours = []
    for h in range(24):
        t = base + 2.6 * math.sin(2 * math.pi * (h - 9) / 24)
        precip = round(float(g.uniform(0.2, 1.6)), 1) if h in wet_hours else 0.0
        cloud = min(100.0, max(0.0, cloud0 + float(g.normal(0, 10)) + (20 if precip else 0)))
        if precip:
            cond = "Сніг" if t < 1 else "Дощ"
        elif cloud > 75:
            cond = "Хмарно"
        elif cloud > 35:
            cond = "Мінлива хмарність"
        else:
            cond = "Ясно"
        hours.append(
            {
                "datetime": f"{h:02d}:00:00",
                "temp": round(t, 1),
                "humidity": round(min(98.0, 70 + 0.2 * cloud + (8 if precip else 0)), 1),
                "precip": precip,
                "windspeed": round(max(1.0, wind0 + float(g.normal(0, 3))), 1),
                "winddir": int(g.integers(0, 360)),
                "pressure": round(1013 + float(g.normal(0, 6)), 1),
                "visibility": round(float(g.uniform(2, 6)) if precip else float(g.uniform(8, 10)), 1),
                "cloudcover": round(cloud, 1),
                "conditions": cond,
            }
        )
    return {"days": [{"datetime": d.isoformat(), "hours": hours}]}
