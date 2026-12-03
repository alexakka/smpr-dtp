"""Інтерфейс джерела прогнозу μ.

Контракт: провайдер повертає таблицю слотів (по 3 год) для доби з колонками
    slot, slot_start, slot_end, shift, cell_id, mu
де μ — очікувана кількість ДТП у комірці за слот.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

import pandas as pd

REQUIRED_COLUMNS = ["slot", "slot_start", "slot_end", "shift", "cell_id", "mu"]


class ForecastUnavailable(Exception):
    """Прогноз для запитаної дати отримати неможливо."""


@dataclass
class ForecastResult:
    slots: pd.DataFrame
    source: str


class ForecastProvider(ABC):
    name: str = "base"

    @abstractmethod
    def available_dates(self) -> list[date]:
        """Дати, для яких провайдер може повернути прогноз."""

    @abstractmethod
    def get_slots(self, d: date) -> ForecastResult:
        """Прогноз μ для доби `d`. Кидає ForecastUnavailable, якщо його немає."""

    def describe(self) -> dict:
        return {"name": self.name}


class ChainForecastProvider(ForecastProvider):
    """Пробує провайдери по черзі: спершу модель, потім готовий файл."""

    name = "chain"

    def __init__(self, providers: list[ForecastProvider]):
        self.providers = providers

    def available_dates(self) -> list[date]:
        out: set[date] = set()
        for p in self.providers:
            out.update(p.available_dates())
        return sorted(out)

    def get_slots(self, d: date) -> ForecastResult:
        reasons: list[str] = []
        for p in self.providers:
            try:
                return p.get_slots(d)
            except ForecastUnavailable as exc:
                reasons.append(str(exc))
        raise ForecastUnavailable("; ".join(reasons))
