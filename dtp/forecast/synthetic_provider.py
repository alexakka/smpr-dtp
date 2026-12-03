"""Розрахунковий прогноз μ для дат, на які немає готового файлу.

Беремо просторово-часовий профіль готового прогнозу (комірка × слот) і модулюємо його
днем тижня, сезоном та детермінованим шумом комірки. Так для будь-якої дати виходить
правдоподібна карта з іншим розподілом ризику. Реальну модель підключайте в
`model_provider.py` — вона має пріоритет у ланцюжку провайдерів.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from ..providers.synthetic import rng_for
from .base import REQUIRED_COLUMNS, ForecastProvider, ForecastResult, ForecastUnavailable
from .csv_provider import CsvForecastProvider

DOW_FACTOR = {0: 1.02, 1: 1.05, 2: 1.04, 3: 1.06, 4: 1.13, 5: 0.94, 6: 0.80}


class SyntheticForecastProvider(ForecastProvider):
    name = "profile"

    def __init__(self, base: CsvForecastProvider):
        self.base = base
        self._profile: pd.DataFrame | None = None

    def available_dates(self) -> list[date]:
        return []  # доступна будь-яка дата; перелік не обмежує вибір

    def _load_profile(self) -> pd.DataFrame:
        if self._profile is None:
            dates = self.base.available_dates()
            if not dates:
                raise ForecastUnavailable("немає базового профілю прогнозу")
            self._profile = self.base.get_slots(dates[0]).slots.sort_values(["slot", "cell_id"]).reset_index(drop=True)
        return self._profile

    def get_slots(self, d: date) -> ForecastResult:
        prof = self._load_profile().copy()
        doy = d.timetuple().tm_yday
        season = 1.0 + 0.06 * math.sin(2 * math.pi * (doy - 80) / 365)
        day = DOW_FACTOR[d.weekday()] * season
        cells = np.sort(prof["cell_id"].unique())
        g = rng_for("forecast", d.isoformat())
        cell_noise = dict(zip(cells.tolist(), np.exp(g.normal(0, 0.22, size=len(cells))).tolist()))
        slot_noise = np.exp(g.normal(0, 0.10, size=len(prof)))
        prof["mu"] = prof["mu"].to_numpy() * day * prof["cell_id"].map(cell_noise).to_numpy() * slot_noise
        return ForecastResult(slots=prof[REQUIRED_COLUMNS].reset_index(drop=True), source="Розрахунковий прогноз")
