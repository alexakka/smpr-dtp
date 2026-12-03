"""Модуль планування: підсумок μ по зміні, ранги, RR, p, рівні ризику, вибір top-k.

Реалізує задачу (3.3): за обмеження |S| ≤ k обрати комірки з найбільшим μ.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from .config import shift_label

LEVEL_CRITICAL = "Критичний"
LEVEL_HIGH = "Високий"
LEVEL_MEDIUM = "Середній"
LEVEL_LOW = "Низький"
LEVELS = [LEVEL_CRITICAL, LEVEL_HIGH, LEVEL_MEDIUM, LEVEL_LOW]

DEFAULT_LEVEL_RANKS = (10, 35, 69)


def level_for_rank(rank: int, bounds: tuple[int, int, int] = DEFAULT_LEVEL_RANKS) -> str:
    """Рівень ризику за рангом комірки (див. таблицю рівнів ризику)."""
    critical, high, medium = bounds
    if rank <= critical:
        return LEVEL_CRITICAL
    if rank <= high:
        return LEVEL_HIGH
    if rank <= medium:
        return LEVEL_MEDIUM
    return LEVEL_LOW


def coord_link(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"


@dataclass
class PlanResult:
    date: date
    shift: int
    k: int
    source: str
    cells: pd.DataFrame  # усі комірки міста, відсортовані за рангом
    summary: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"{self.date.isoformat()} · {shift_label(self.shift)}"

    @property
    def plan_cells(self) -> pd.DataFrame:
        return self.cells[self.cells["in_plan"]]

    @property
    def plan_hash(self) -> str:
        ids = ",".join(str(int(c)) for c in self.plan_cells["cell_id"])
        raw = f"{self.date.isoformat()}|{self.shift}|{self.k}|{ids}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def shift_totals(slots: pd.DataFrame, shift: int) -> pd.DataFrame:
    """μ зміни = сума μ двох її слотів. Повертає cell_id, mu_t1, mu_t2, mu_shift."""
    part = slots[slots["shift"] == shift]
    if part.empty:
        raise ValueError(f"У прогнозі немає даних для зміни {shift}")
    wide = part.pivot_table(index="cell_id", columns="slot", values="mu", aggfunc="sum")
    wide = wide.sort_index(axis=1)
    out = pd.DataFrame({"cell_id": wide.index.astype(int)})
    out["mu_t1"] = wide.iloc[:, 0].to_numpy()
    out["mu_t2"] = wide.iloc[:, 1].to_numpy() if wide.shape[1] > 1 else 0.0
    out["mu_shift"] = out["mu_t1"] + out["mu_t2"]
    return out


def build_plan(
    slots: pd.DataFrame,
    cells: pd.DataFrame,
    d: date,
    shift: int,
    k: int,
    source: str,
    level_ranks: tuple[int, int, int] = DEFAULT_LEVEL_RANKS,
) -> PlanResult:
    """Будує план зміни. `cells`: cell_id, lon, lat, district."""
    if k < 1:
        raise ValueError("k має бути ≥ 1")
    totals = shift_totals(slots, shift)
    df = cells.merge(totals, on="cell_id", how="inner")
    n = len(df)
    if n == 0:
        raise ValueError("Прогноз не збігається з довідником комірок")
    k = min(int(k), n)

    # Стабільне ранжування: за μ спадно, при рівності — за cell_id
    df = df.sort_values(["mu_shift", "cell_id"], ascending=[False, True]).reset_index(drop=True)
    df["rank"] = np.arange(1, n + 1)
    mean_mu = float(df["mu_shift"].mean())
    df["rr"] = df["mu_shift"] / mean_mu if mean_mu > 0 else 0.0
    df["p"] = 1.0 - np.exp(-df["mu_shift"])
    df["level"] = [level_for_rank(int(r), level_ranks) for r in df["rank"]]
    df["in_plan"] = df["rank"] <= k
    df["map_url"] = [coord_link(la, lo) for la, lo in zip(df["lat"], df["lon"])]

    total_mu = float(df["mu_shift"].sum())
    plan_mu = float(df.loc[df["in_plan"], "mu_shift"].sum())
    share = plan_mu / total_mu if total_mu > 0 else 0.0
    summary = {
        "n_cells": int(n),
        "k": int(k),
        "mu_mean": mean_mu,
        "mu_max": float(df["mu_shift"].max()),
        "rr_max": float(df["rr"].max()),
        "expected_city": total_mu,
        "expected_plan": plan_mu,
        "coverage_share": share,
        # Скільки разів план краще за випадковий вибір k комірок (очікуваний індекс A)
        "expected_uplift": share / (k / n) if n else 0.0,
        "p_any_city": 1.0 - math.exp(-total_mu),
        "level_counts": {lv: int((df["level"] == lv).sum()) for lv in LEVELS},
    }
    return PlanResult(date=d, shift=shift, k=k, source=source, cells=df, summary=summary)


def coverage_metrics(plan_cell_ids: set[int] | list[int], accident_cell_ids: list[int], n_cells: int, k: int) -> dict:
    """Ретроспективні показники якості: P (повнота охоплення) та A (індекс точності).

    P = n_S / n_ДТП;  A = (n_S / n_ДТП) / (k / N).  A = 1 — випадковий вибір.
    """
    ids = set(int(c) for c in plan_cell_ids)
    n_total = len(accident_cell_ids)
    n_in = sum(1 for c in accident_cell_ids if int(c) in ids)
    if n_total == 0:
        return {"n_total": 0, "n_in": 0, "P": None, "A": None}
    p = n_in / n_total
    return {"n_total": n_total, "n_in": n_in, "P": p, "A": p / (k / n_cells)}
