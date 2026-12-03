from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dtp.config import get_config  # noqa: E402


@pytest.fixture()
def cfg(tmp_path):
    from dtp.seed import ensure_seeded

    c = get_config(
        db_path=tmp_path / "t.db",
        vc_api_key="SECRETKEY123",
        system_date=None,
    )
    ensure_seeded(c)
    return c
