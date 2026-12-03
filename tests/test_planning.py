import math
from datetime import date

import pandas as pd
import pytest

from dtp.forecast.csv_provider import CsvForecastProvider
from dtp.forecast.base import ForecastUnavailable
from dtp.planning import build_plan, coverage_metrics, level_for_rank, coord_link
from dtp.config import get_config

CFG = get_config()
D = date(2026, 1, 1)


@pytest.fixture(scope="module")
def raw():
    return pd.read_csv(CFG.forecast_csv, encoding="utf-8-sig")


@pytest.fixture(scope="module")
def slots():
    return CsvForecastProvider(CFG.forecast_csv).get_slots(D).slots


@pytest.fixture(scope="module")
def cells():
    z = pd.read_csv(CFG.zones_csv, encoding="utf-8-sig")
    return z[["cell_id", "lon", "lat"]].assign(district="x")


@pytest.mark.parametrize("rank,level", [(1, "Критичний"), (10, "Критичний"), (11, "Високий"), (35, "Високий"),
                                        (36, "Середній"), (69, "Середній"), (70, "Низький"), (693, "Низький")])
def test_level_boundaries(rank, level):
    assert level_for_rank(rank) == level


def test_693_cells(slots):
    assert slots["cell_id"].nunique() == 693


@pytest.mark.parametrize("shift", [0, 1, 2, 3])
def test_matches_csv_shift_mu_and_rank(slots, raw, cells, shift):
    plan = build_plan(slots, cells, D, shift, 10, "t")
    ref = raw[raw["shift"] == shift].drop_duplicates("cell_id").set_index("cell_id")
    got = plan.cells.set_index("cell_id")
    assert got["mu_shift"].sub(ref["mu_shift"]).abs().max() < 1e-6
    top_ref = set(ref.nsmallest(10, "rank_shift").index)
    assert set(plan.plan_cells["cell_id"]) == top_ref


def test_rr_and_p(slots, cells):
    plan = build_plan(slots, cells, D, 2, 10, "t")
    df = plan.cells
    assert math.isclose(df["rr"].mean(), 1.0, rel_tol=1e-9)
    assert (df["p"] - (1 - (-df["mu_shift"]).map(math.exp))).abs().max() < 1e-12
    assert df["rank"].tolist() == list(range(1, 694))
    assert df["mu_shift"].is_monotonic_decreasing
    assert df["level"].value_counts().to_dict() == {"Критичний": 10, "Високий": 25, "Середній": 34, "Низький": 624}


def test_k_bounds_and_hash(slots, cells):
    assert build_plan(slots, cells, D, 2, 25, "t").summary["k"] == 25
    assert build_plan(slots, cells, D, 2, 5000, "t").summary["k"] == 693
    with pytest.raises(ValueError):
        build_plan(slots, cells, D, 2, 0, "t")
    a = build_plan(slots, cells, D, 2, 10, "t").plan_hash
    assert a == build_plan(slots, cells, D, 2, 10, "t").plan_hash
    assert a != build_plan(slots, cells, D, 2, 11, "t").plan_hash
    assert a != build_plan(slots, cells, D, 1, 10, "t").plan_hash


def test_summary_uplift(slots, cells):
    s = build_plan(slots, cells, D, 2, 10, "t").summary
    assert math.isclose(s["expected_uplift"], s["coverage_share"] / (10 / 693))
    assert 0 < s["coverage_share"] < 1


def test_coverage_metrics():
    m = coverage_metrics({1, 2}, [1, 1, 3, 4], 100, 2)
    assert m["P"] == 0.5 and math.isclose(m["A"], 25.0)
    assert coverage_metrics({1}, [], 100, 1)["P"] is None


def test_coord_link():
    assert coord_link(49.5, 24.0).endswith("49.500000,24.000000")


def test_csv_provider_dates():
    p = CsvForecastProvider(CFG.forecast_csv)
    assert p.available_dates() == [D]
    with pytest.raises(ForecastUnavailable):
        p.get_slots(date(2026, 1, 2))
