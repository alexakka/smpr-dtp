"""Зміна ризику комірок у готовому прогнозі (data/forecast_2026-01-01.csv).

Застосунок будує ранги лише з колонки `mu` (очікувана кількість ДТП за 3-годинний слот).
Колонки mu_shift, rank_slot, rank_shift, p_any — похідні: вони перераховуються цим скриптом
і самі по собі на план не впливають, тому правити їх вручну марно.

Приклади (запускайте з кореня проєкту):

  # показати топ-15 комірок обраної зміни
  python scripts/swap_cells.py --top 15 --shift 2

  # обміняти μ комірок 407 і 120, а також 406 і 88 (для всієї доби)
  python scripts/swap_cells.py --swap 407:120 --swap 406:88

  # обміняти лише для зміни 2 (12:00–18:00)
  python scripts/swap_cells.py --swap 407:120 --shift 2

  # зменшити μ комірки 407 у 20 разів і збільшити μ комірки 55 у 6 разів
  python scripts/swap_cells.py --scale 407=0.05 --scale 55=6

Перед записом створюється резервна копія <файл>.bak (лише раз, оригінал не перезаписується).
Застосунок підхоплює зміну файлу без перезапуску.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = ROOT / "data" / "forecast_2026-01-01.csv"


def recompute(df: pd.DataFrame) -> pd.DataFrame:
    """Узгоджує похідні колонки з новими значеннями mu."""
    df["p_any"] = 1.0 - np.exp(-df["mu"])
    df["mu_shift"] = df.groupby(["date", "shift", "cell_id"])["mu"].transform("sum")
    # ранг за слот: μ спадно, при рівності — менший cell_id
    df = df.sort_values(["date", "slot", "mu", "cell_id"], ascending=[True, True, False, True])
    df["rank_slot"] = df.groupby(["date", "slot"]).cumcount() + 1
    shift_tbl = (
        df.drop_duplicates(["date", "shift", "cell_id"])
        .sort_values(["date", "shift", "mu_shift", "cell_id"], ascending=[True, True, False, True])
        .assign(rank_shift=lambda t: t.groupby(["date", "shift"]).cumcount() + 1)[["date", "shift", "cell_id", "rank_shift"]]
    )
    df = df.drop(columns=["rank_shift"], errors="ignore").merge(shift_tbl, on=["date", "shift", "cell_id"], how="left")
    return df.sort_values(["date", "slot", "cell_idx"]).reset_index(drop=True)


def show_top(df: pd.DataFrame, shift: int, n: int) -> None:
    part = df[df["shift"] == shift].drop_duplicates("cell_id").sort_values("rank_shift").head(n)
    print(f"Топ-{n} комірок зміни {shift}:")
    for r in part.itertuples():
        print(f"  {int(r.rank_shift):>3}  комірка {int(r.cell_id):>4}  {r.district:<14} μ за зміну = {r.mu_shift:.5f}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=DEFAULT_FILE, help="CSV з прогнозом")
    ap.add_argument("--swap", action="append", default=[], metavar="A:B", help="обміняти μ двох комірок")
    ap.add_argument("--scale", action="append", default=[], metavar="ID=K", help="помножити μ комірки на K")
    ap.add_argument("--shift", type=int, choices=range(4), help="застосувати лише до цієї зміни (0–3); за замовчуванням уся доба")
    ap.add_argument("--top", type=int, metavar="N", help="показати топ-N і вийти (з --shift, інакше зміна 2)")
    a = ap.parse_args()

    df = pd.read_csv(a.file, encoding="utf-8-sig", dtype={"slot_start": str, "slot_end": str, "shift_start": str})
    ids = set(df["cell_id"].astype(int))

    if a.top:
        show_top(df, a.shift if a.shift is not None else 2, a.top)
        return 0
    if not a.swap and not a.scale:
        ap.print_help()
        return 1

    sel = df["shift"] == a.shift if a.shift is not None else pd.Series(True, index=df.index)
    for pair in a.swap:
        x, y = (int(v) for v in pair.split(":"))
        for c in (x, y):
            if c not in ids:
                sys.exit(f"Комірки {c} немає у файлі (допустимі 0–{max(ids)})")
        # для кожного слота міняємо значення mu місцями
        mx = df[sel & (df.cell_id == x)].set_index(["date", "slot"])["mu"]
        my = df[sel & (df.cell_id == y)].set_index(["date", "slot"])["mu"]
        ix = df[sel & (df.cell_id == x)].set_index(["date", "slot"]).index
        iy = df[sel & (df.cell_id == y)].set_index(["date", "slot"]).index
        df.loc[sel & (df.cell_id == x), "mu"] = my.reindex(ix).to_numpy()
        df.loc[sel & (df.cell_id == y), "mu"] = mx.reindex(iy).to_numpy()
        print(f"Обміняно μ комірок {x} і {y}")
    for item in a.scale:
        c, k = item.split("=")
        c, k = int(c), float(k.replace(",", "."))
        if c not in ids:
            sys.exit(f"Комірки {c} немає у файлі")
        df.loc[sel & (df.cell_id == c), "mu"] *= k
        print(f"μ комірки {c} помножено на {k}")

    df = recompute(df)
    bak = a.file.with_suffix(a.file.suffix + ".bak")
    if not bak.exists():
        shutil.copy2(a.file, bak)
        print(f"Резервну копію збережено: {bak.name}")
    df.to_csv(a.file, index=False, encoding="utf-8-sig")
    print("Файл оновлено.")
    for s in ([a.shift] if a.shift is not None else [2]):
        show_top(df, s, 12)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
