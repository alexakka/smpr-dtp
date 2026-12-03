import importlib.util
import shutil
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from dtp.config import get_config
from dtp.service import DispatchService

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("swap_cells", ROOT / "scripts" / "swap_cells.py")
swap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swap)


def test_swap_changes_plan_and_is_picked_up_without_restart(tmp_path, monkeypatch):
    csv = tmp_path / "forecast.csv"
    shutil.copy(ROOT / "data" / "forecast_2026-01-01.csv", csv)
    svc = DispatchService(get_config(db_path=tmp_path / "t.db", forecast_csv=csv))
    before = svc.compute_plan(date(2026, 1, 1), 2, 10).plan_cells["cell_id"].tolist()
    assert 407 in before and 120 not in before

    monkeypatch.setattr(sys, "argv", ["swap_cells.py", "--file", str(csv), "--swap", "407:120", "--shift", "2"])
    assert swap.main() == 0

    after = svc.compute_plan(date(2026, 1, 1), 2, 10).plan_cells["cell_id"].tolist()  # той самий екземпляр сервісу
    assert 120 in after and 407 not in after
    assert (tmp_path / "forecast.csv.bak").exists()
    # інша зміна не змінилась
    assert svc.compute_plan(date(2026, 1, 1), 1, 10).plan_cells["cell_id"].tolist()[0] == 407
    # похідні колонки узгоджені
    df = pd.read_csv(csv, encoding="utf-8-sig")
    top = df[df["shift"] == 2].drop_duplicates("cell_id").nsmallest(1, "rank_shift")["cell_id"].iloc[0]
    assert top == 120


def test_editing_only_derived_columns_does_not_change_plan(tmp_path):
    csv = tmp_path / "forecast.csv"
    df = pd.read_csv(ROOT / "data" / "forecast_2026-01-01.csv", encoding="utf-8-sig")
    df.loc[(df.cell_id == 407) & (df["shift"] == 2), ["mu_shift", "rank_shift"]] = [0.0001, 500]
    df.to_csv(csv, index=False, encoding="utf-8-sig")
    svc = DispatchService(get_config(db_path=tmp_path / "t.db", forecast_csv=csv))
    assert svc.compute_plan(date(2026, 1, 1), 2, 10).plan_cells["cell_id"].iloc[0] == 407
