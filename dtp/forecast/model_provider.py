"""Провайдер онлайн-прогнозу на основі моделі XGBoost (місце підключення моделі).

Що потрібно зробити для підключення:
1. Реалізувати конструктор ознак (dtp/features.py): для зміни сформувати матрицю
   693 × 2 з тими самими ознаками й порядком, що в `model_meta.json["features"]`.
   Історичні ознаки (cnt_7d, cnt_30d, cnt_365d та їхні варіанти для сусідів/міста)
   рахуються за таблицею `accidents` станом на початок зміни.
2. Завантажити модель: `pickle` із файлу `data/model/xgb_until_2025-12-31.pkl`
   (словник: booster, base_rate, n_rounds, features, trained_until, params).
   Файл pkl потрібно відкривати лише довіреним способом; для метаданих є
   scripts/extract_model_meta.py з обмеженим unpickler.
3. Для кожного слота повернути μ (objective = count:poisson) у форматі
   ForecastProvider.get_slots.
Після додавання погодних ознак і ознаки тривоги (нова версія моделі) оновити
список ознак у конструкторі та перенавчити/замінити pkl.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .base import ForecastProvider, ForecastResult, ForecastUnavailable


class ModelForecastProvider(ForecastProvider):
    name = "model"

    def __init__(self, meta_path: Path, model_path: Path):
        self.meta_path = Path(meta_path)
        self.model_path = Path(model_path)

    def available_dates(self) -> list[date]:
        return []  # онлайн-розрахунок моделі не підключено

    def get_slots(self, d: date) -> ForecastResult:
        raise ForecastUnavailable("онлайн-розрахунок моделі не підключено")

    def describe(self) -> dict:
        info: dict = {"name": self.name, "status": "готовий прогноз", "model_file": self.model_path.name}
        if self.meta_path.exists():
            meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            info.update(
                {
                    "trained_until": meta.get("trained_until"),
                    "n_rounds": meta.get("n_rounds"),
                    "objective": (meta.get("params") or {}).get("objective"),
                    "n_features": meta.get("n_features"),
                    "features": meta.get("features", []),
                    "base_rate": meta.get("base_rate"),
                }
            )
        return info
