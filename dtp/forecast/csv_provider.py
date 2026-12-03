"""Провайдер готового прогнозу з CSV (поки що лише 2026-01-01)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from .base import REQUIRED_COLUMNS, ForecastProvider, ForecastResult, ForecastUnavailable


class CsvForecastProvider(ForecastProvider):
    name = "csv"

    def __init__(self, path: Path):
        self.path = Path(path)
        self._df: pd.DataFrame | None = None
        self._mtime: float | None = None

    @property
    def version(self) -> str:
        """Ідентифікатор поточної версії файлу (змінюється після редагування)."""
        try:
            return str(self.path.stat().st_mtime_ns)
        except OSError:
            return "missing"

    def _load(self) -> pd.DataFrame:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            mtime = None
        if self._df is not None and mtime != self._mtime:
            self._df = None  # файл змінено — перечитуємо без перезапуску застосунку
        if self._df is None:
            self._mtime = mtime
            if not self.path.exists():
                raise ForecastUnavailable(f"файл прогнозу не знайдено: {self.path.name}")
            df = pd.read_csv(self.path, encoding="utf-8-sig", dtype={"slot_start": str, "slot_end": str})
            missing = [c for c in REQUIRED_COLUMNS + ["date"] if c not in df.columns]
            if missing:
                raise ForecastUnavailable(f"у файлі прогнозу немає колонок: {', '.join(missing)}")
            df["date"] = pd.to_datetime(df["date"]).dt.date
            df["cell_id"] = df["cell_id"].astype(int)
            df["slot"] = df["slot"].astype(int)
            df["shift"] = df["shift"].astype(int)
            df["mu"] = df["mu"].astype(float)
            self._df = df
        return self._df

    def available_dates(self) -> list[date]:
        try:
            return sorted(self._load()["date"].unique().tolist())
        except ForecastUnavailable:
            return []

    def get_slots(self, d: date) -> ForecastResult:
        df = self._load()
        part = df[df["date"] == d]
        if part.empty:
            dates = ", ".join(x.isoformat() for x in self.available_dates()) or "немає"
            raise ForecastUnavailable(f"готового прогнозу на {d.isoformat()} немає (доступно: {dates})")
        return ForecastResult(slots=part[REQUIRED_COLUMNS].reset_index(drop=True), source="Модель XGBoost")

    def describe(self) -> dict:
        dates = self.available_dates()
        return {"name": self.name, "file": self.path.name, "dates": [x.isoformat() for x in dates]}
