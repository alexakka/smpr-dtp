"""Оркестрація: склеює провайдери, планування, сховище та сповіщення."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

from . import db, repo
from .config import Config, get_config, now, shift_of
from .forecast.base import ChainForecastProvider, ForecastProvider, ForecastUnavailable
from .forecast.csv_provider import CsvForecastProvider
from .forecast.model_provider import ModelForecastProvider
from .notify import DispatchResult, NotificationService
from .planning import PlanResult, build_plan
from .providers.base import AlertStatus, Collector, WeatherResult
from .providers.synthetic import SyntheticAccidents, SyntheticAlerts, SyntheticTraffic
from .forecast.synthetic_provider import SyntheticForecastProvider
from .providers.weather import VisualCrossingWeather
from .seed import ensure_seeded


@dataclass
class JobResult:
    plan: PlanResult
    plan_id: int
    plan_created: bool
    dispatch: DispatchResult


class DispatchService:
    def __init__(
        self,
        cfg: Config | None = None,
        forecast: ForecastProvider | None = None,
        weather: VisualCrossingWeather | None = None,
        alerts: SyntheticAlerts | None = None,
        traffic: Collector | None = None,
        accidents: SyntheticAccidents | None = None,
        notifier: NotificationService | None = None,
    ):
        self.cfg = cfg or get_config()
        ensure_seeded(self.cfg)
        self.model_provider = ModelForecastProvider(self.cfg.model_meta, self.cfg.model_pkl)
        self.csv_provider = CsvForecastProvider(self.cfg.forecast_csv)
        self.profile_provider = SyntheticForecastProvider(self.csv_provider)
        self.forecast = forecast or ChainForecastProvider([self.model_provider, self.csv_provider, self.profile_provider])
        self._cells: pd.DataFrame | None = None
        self.weather = weather or VisualCrossingWeather(self.cfg)
        self.alerts = alerts or SyntheticAlerts(self.cfg)
        self.traffic = traffic or SyntheticTraffic(self.cfg, self.cells)
        self.accidents = accidents or SyntheticAccidents(self.cfg, self.cells, lambda d: self.forecast.get_slots(d).slots)
        self.notifier = notifier or NotificationService(self.cfg)
        self._register_collectors()

    # --- колектори ----------------------------------------------------------
    @property
    def collectors(self) -> list[Collector]:
        return [self.weather, self.alerts, self.traffic, self.accidents]

    def _register_collectors(self) -> None:
        with db.session(self.cfg.db_path) as conn:
            for c in self.collectors:
                repo.upsert_collector(conn, c.key, c.title, c.mode, c.schedule)

    def run_collector(self, key: str) -> tuple[bool, str]:
        coll = next(c for c in self.collectors if c.key == key)
        at = datetime.now(self.cfg.tz)
        try:
            msg = coll.run()
            ok = True
        except Exception as exc:  # збій одного колектора не повинен валити решту
            msg, ok = str(exc), False
        with db.session(self.cfg.db_path) as conn:
            repo.record_run(conn, key, "ok" if ok else "помилка", msg, at)
        return ok, msg

    def prepare_history(self) -> None:
        """Первинне наповнення сховища: тривоги, трафік, ДТП, погода. Ідемпотентно, збої колекторів не фатальні."""
        for key in ("alerts", "traffic", "accidents", "weather"):
            self.run_collector(key)

    # --- довідники ----------------------------------------------------------
    def now(self) -> datetime:
        return now(self.cfg)

    def cells(self) -> pd.DataFrame:
        if self._cells is None:
            with db.session(self.cfg.db_path) as conn:
                self._cells = repo.load_cells(conn)
        return self._cells

    def available_dates(self) -> list[date]:
        return self.forecast.available_dates()

    # --- планування ---------------------------------------------------------
    def compute_plan(self, d: date, shift: int, k: int | None = None) -> PlanResult:
        """Обчислює план без побічних ефектів. Кидає ForecastUnavailable."""
        res = self.forecast.get_slots(d)
        cells = self.cells()[["cell_id", "lon", "lat", "district"]]
        return build_plan(
            res.slots, cells, d, shift, k or self.cfg.default_k, res.source, self.cfg.level_ranks
        )

    def run_shift_job(self, when: datetime | None = None, k: int | None = None) -> JobResult:
        """Режим «поточна зміна»: розрахунок, збереження плану й сповіщення.

        Ідемпотентно: повторний запуск для тієї самої зміни не створює нового
        плану і не надсилає повідомлень вдруге. Викликається планувальником на
        початку кожної зміни та при старті застосунку (на випадок пропуску).
        """
        when = when or self.now()
        plan = self.compute_plan(when.date(), shift_of(when), k)
        created_at = datetime.now(self.cfg.tz).isoformat(timespec="seconds")
        with db.session(self.cfg.db_path) as conn:
            plan_id, created = repo.save_plan(conn, plan, "auto", created_at)
        result = self.notifier.dispatch(plan, plan_id)
        with db.session(self.cfg.db_path) as conn:
            repo.upsert_collector(conn, "scheduler", "Планувальник змін", "live", "початок кожної зміни (00/06/12/18)")
            repo.record_run(
                conn,
                "scheduler",
                "ok",
                f"{plan.label}: {result.reason}",
                datetime.now(self.cfg.tz),
            )
        return JobResult(plan, plan_id, created, result)

    def save_manual_plan(self, plan: PlanResult) -> int:
        """Режим «вибір зміни»: план зберігається в історії, сповіщення не надсилаються."""
        created_at = datetime.now(self.cfg.tz).isoformat(timespec="seconds")
        with db.session(self.cfg.db_path) as conn:
            plan_id, _ = repo.save_plan(conn, plan, "manual", created_at)
        return plan_id

    # --- контекст зміни -----------------------------------------------------
    def shift_weather(self, d: date, shift: int) -> WeatherResult:
        return self.weather.get_shift_weather(d, shift)

    def alert_status(self) -> AlertStatus:
        return self.alerts.get_status(self.now())

    def reset_journal(self) -> None:
        with db.session(self.cfg.db_path) as conn:
            repo.reset_journal(conn)
