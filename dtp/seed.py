"""Початкове наповнення довідника комірок (zones.csv + райони з готового прогнозу)."""
from __future__ import annotations

import pandas as pd

from . import db
from .config import Config


def ensure_seeded(cfg: Config) -> int:
    """Створює схему та, якщо треба, завантажує 693 комірки. Ідемпотентно."""
    db.init_schema(cfg.db_path)
    with db.session(cfg.db_path) as conn:
        n = conn.execute("SELECT COUNT(*) FROM cells").fetchone()[0]
        if n:
            return int(n)
        zones = pd.read_csv(cfg.zones_csv, encoding="utf-8-sig")
        districts: dict[int, str] = {}
        if cfg.forecast_csv.exists():
            fc = pd.read_csv(cfg.forecast_csv, encoding="utf-8-sig", usecols=["cell_id", "district"])
            fc = fc.drop_duplicates("cell_id")
            districts = dict(zip(fc["cell_id"].astype(int), fc["district"].fillna("н/д")))
        rows = [
            (int(r.cell_id), float(r.lon), float(r.lat), districts.get(int(r.cell_id), "н/д"), r.geometry)
            for r in zones.itertuples()
        ]
        conn.executemany(
            "INSERT INTO cells(cell_id, lon, lat, district, geometry_wkt) VALUES (?,?,?,?,?)", rows
        )
        return len(rows)
