"""Спільні типи для колекторів та провайдерів даних."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import pandas as pd


class Collector(ABC):
    """Модуль збору даних із зовнішнього джерела.

    mode: "live" — модуль працює й записує дані у сховище.
    """

    key: str = "collector"
    title: str = "Колектор"
    mode: str = "live"
    schedule: str = "—"

    @abstractmethod
    def run(self) -> str:
        """Виконує один цикл збору. Повертає короткий опис результату."""


@dataclass
class WeatherResult:
    source: str  # live | cache | unavailable
    hours: pd.DataFrame = field(default_factory=pd.DataFrame)
    summary: dict | None = None
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.summary is not None


@dataclass
class AlertStatus:
    active: bool | None  # None — статус невідомий
    source: str
    message: str = ""
