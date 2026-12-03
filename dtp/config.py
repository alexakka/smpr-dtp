"""Налаштування системи та робота з часом (зміни, системний годинник)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]

# Зміна = 6 годин = 2 часові інтервали (слоти) по 3 години, 4 зміни на добу.
SHIFT_HOURS = 6
SLOT_HOURS = 3
SHIFTS_PER_DAY = 24 // SHIFT_HOURS


def shift_bounds(shift: int) -> tuple[str, str]:
    start = shift * SHIFT_HOURS
    end = start + SHIFT_HOURS
    return f"{start:02d}:00", ("24:00" if end == 24 else f"{end:02d}:00")


def shift_label(shift: int) -> str:
    a, b = shift_bounds(shift)
    return f"{a}–{b}"


def shift_of(dt: datetime) -> int:
    return dt.hour // SHIFT_HOURS


def _tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:  # старі бази часових поясів
        return ZoneInfo("Europe/Kiev")


@dataclass(frozen=True)
class Config:
    root: Path = ROOT
    data_dir: Path = ROOT / "data"
    db_path: Path = ROOT / "data" / "dtp.db"
    zones_csv: Path = ROOT / "data" / "zones.csv"
    forecast_csv: Path = ROOT / "data" / "forecast_2026-01-01.csv"
    model_pkl: Path = ROOT / "data" / "model" / "xgb_until_2025-12-31.pkl"
    model_meta: Path = ROOT / "data" / "model" / "model_meta.json"
    vc_api_key: str = ""
    location: str = "Lviv,UA"
    timezone: str = "Europe/Kyiv"
    system_date: date | None = None
    default_k: int = 10
    max_k: int = 100
    # Межі рангів для рівнів ризику: 1–10 критичний, 11–35 високий, 36–69 середній
    level_ranks: tuple[int, int, int] = (10, 35, 69)
    weather_timeout_s: float = 6.0
    tz: ZoneInfo = field(default_factory=lambda: _tz("Europe/Kyiv"))


def get_config(env_file: Path | None = None, **overrides) -> Config:
    """Читає .env та змінні середовища. Не кешується, щоб тести могли підміняти значення."""
    load_dotenv(env_file or ROOT / ".env", override=False)
    data_dir = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
    demo_raw = (os.getenv("SYSTEM_DATE") or os.getenv("DEMO_DATE") or "2026-01-01").strip()
    tz_name = os.getenv("TIMEZONE", "Europe/Kyiv")
    cfg = Config(
        data_dir=data_dir,
        db_path=Path(os.getenv("DB_PATH", str(data_dir / "dtp.db"))),
        zones_csv=data_dir / "zones.csv",
        forecast_csv=data_dir / "forecast_2026-01-01.csv",
        model_pkl=data_dir / "model" / "xgb_until_2025-12-31.pkl",
        model_meta=data_dir / "model" / "model_meta.json",
        vc_api_key=os.getenv("VISUAL_CROSSING_API_KEY", "").strip(),
        location=os.getenv("LOCATION", "Lviv,UA").strip(),
        timezone=tz_name,
        system_date=date.fromisoformat(demo_raw) if demo_raw and demo_raw.lower() != 'real' else None,
        tz=_tz(tz_name),
    )
    if overrides:
        from dataclasses import replace

        cfg = replace(cfg, **overrides)
    return cfg


def now(cfg: Config) -> datetime:
    """Поточний час системи. Якщо задано SYSTEM_DATE, дата береться з нього, а час доби лишається реальним."""
    real = datetime.now(cfg.tz)
    if cfg.system_date is None:
        return real
    return datetime.combine(cfg.system_date, real.timetz().replace(tzinfo=None), tzinfo=cfg.tz)


def shift_start_dt(cfg: Config, d: date, shift: int) -> datetime:
    return datetime.combine(d, time(hour=shift * SHIFT_HOURS), tzinfo=cfg.tz)
