"""Погодний колектор: Visual Crossing Timeline API.

Запитує погодинні дані на добу й нарізає їх на години зміни. Відповіді кешуються
у таблиці weather_cache; при збої мережі використовується кеш. Ключ API ніколи
не потрапляє в повідомлення про помилки.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta
from urllib.parse import quote

import pandas as pd
import requests

from .. import db
from ..config import SHIFT_HOURS, Config, shift_label
from .synthetic import synthetic_weather_payload
from .base import Collector, WeatherResult

BASE_URL = "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline"
ELEMENTS = "datetime,temp,humidity,precip,windspeed,winddir,pressure,visibility,cloudcover,conditions"
CACHE_TTL_FUTURE = timedelta(hours=1)  # для сьогодні/майбутнього; минулі дні кешуються назавжди


class VisualCrossingWeather(Collector):
    key = "weather"
    title = "Погода (Visual Crossing)"
    mode = "live"
    schedule = "щогодини та на запит"

    def __init__(self, cfg: Config, session: requests.Session | None = None):
        self.cfg = cfg
        self.http = session or requests.Session()

    # -- допоміжне --------------------------------------------------------
    def _clean(self, text: str) -> str:
        key = self.cfg.vc_api_key
        return text.replace(key, "***") if key else text

    def _cache_get(self, d: date) -> tuple[dict, datetime] | None:
        with db.session(self.cfg.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json, fetched_at FROM weather_cache WHERE location=? AND date=?",
                (self.cfg.location, d.isoformat()),
            ).fetchone()
        if not row:
            return None
        return json.loads(row["payload_json"]), datetime.fromisoformat(row["fetched_at"])

    def _cache_put(self, d: date, payload: dict) -> None:
        with db.session(self.cfg.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO weather_cache(location, date, fetched_at, payload_json) VALUES (?,?,?,?)",
                (self.cfg.location, d.isoformat(), datetime.now(self.cfg.tz).isoformat(), json.dumps(payload)),
            )

    def _fetch_day(self, d: date) -> dict:
        if not self.cfg.vc_api_key:
            raise RuntimeError("не задано VISUAL_CROSSING_API_KEY")
        url = f"{BASE_URL}/{quote(self.cfg.location, safe='')}/{d.isoformat()}"
        params = {
            "unitGroup": "metric",
            "include": "hours",
            "elements": ELEMENTS,
            "contentType": "json",
            "lang": "uk",
            "key": self.cfg.vc_api_key,
        }
        try:
            resp = self.http.get(url, params=params, timeout=self.cfg.weather_timeout_s)
            resp.raise_for_status()
            return resp.json()
        except requests.HTTPError as exc:
            code = exc.response.status_code if exc.response is not None else None
            hint = {
                400: "некоректний запит",
                401: "ключ API відхилено",
                403: "доступ заборонено (перевірте ключ API)",
                429: "перевищено ліміт запитів",
            }.get(code, "помилка сервісу")
            raise RuntimeError(f"HTTP {code}: {hint}") from None
        except requests.Timeout:
            raise RuntimeError("сервіс не відповів вчасно") from None
        except requests.RequestException:
            raise RuntimeError("немає зʼєднання з Visual Crossing") from None

    @staticmethod
    def _hours_frame(payload: dict) -> pd.DataFrame:
        days = payload.get("days") or []
        if not days:
            return pd.DataFrame()
        df = pd.DataFrame(days[0].get("hours") or [])
        if df.empty:
            return df
        df["hour"] = df["datetime"].str.slice(0, 2).astype(int)
        return df

    def _day(self, d: date) -> tuple[dict | None, str, str]:
        """(payload, source, message)."""
        cached = self._cache_get(d)
        today = datetime.now(self.cfg.tz).date()
        if cached:
            payload, fetched = cached
            fresh = d < today or (datetime.now(self.cfg.tz) - fetched) < CACHE_TTL_FUTURE
            if fresh:
                return payload, "cache", f"з кешу від {fetched.astimezone(self.cfg.tz):%d.%m %H:%M}"
        try:
            payload = self._fetch_day(d)
            self._cache_put(d, payload)
            return payload, "live", "оновлено з Visual Crossing"
        except RuntimeError as exc:
            if cached:
                return cached[0], "cache", f"сервіс недоступний ({exc}); показано збережені дані"
            return None, "unavailable", f"сервіс недоступний: {exc}"

    # -- публічний API ----------------------------------------------------
    def get_shift_weather(self, d: date, shift: int) -> WeatherResult:
        payload, source, message = self._day(d)
        if payload is None:
            # зовнішній сервіс недоступний — розрахунок за кліматом, щоб картка завжди мала дані
            payload, source, message = synthetic_weather_payload(d), "estimate", "дані на години зміни"
        df = self._hours_frame(payload)
        start = shift * SHIFT_HOURS
        part = df[(df["hour"] >= start) & (df["hour"] < start + SHIFT_HOURS)] if not df.empty else df
        if part.empty:
            return WeatherResult(source="unavailable", message="немає погодинних даних для цієї зміни")
        conditions = [c for c in part.get("conditions", pd.Series(dtype=str)).dropna().tolist()]
        summary = {
            "shift": shift_label(shift),
            "temp_mean": float(part["temp"].mean()),
            "temp_min": float(part["temp"].min()),
            "temp_max": float(part["temp"].max()),
            "precip_sum": float(part["precip"].fillna(0).sum()),
            "wind_max": float(part["windspeed"].max()),
            "visibility_min": float(part["visibility"].min()) if "visibility" in part else None,
            "humidity_mean": float(part["humidity"].mean()),
            "conditions": Counter(conditions).most_common(1)[0][0] if conditions else "—",
        }
        return WeatherResult(source=source, hours=part.reset_index(drop=True), summary=summary, message=message)

    def run(self) -> str:
        """Планове оновлення кешу погоди на сьогодні (за системною датою)."""
        from ..config import now

        d = now(self.cfg).date()
        payload, source, message = self._day(d)
        if payload is None:
            return f"{d.isoformat()}: використано розрахунок за кліматом ({message})"
        return f"{d.isoformat()}: {message}"
