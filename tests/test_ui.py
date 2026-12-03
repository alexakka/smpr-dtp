from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
FAKE_KEY = "TESTKEY-NOT-REAL-123"


@pytest.fixture()
def at(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "ui.db"))
    monkeypatch.setenv("VISUAL_CROSSING_API_KEY", FAKE_KEY)
    monkeypatch.setenv("SYSTEM_DATE", "2026-01-01")
    a = AppTest.from_file(APP, default_timeout=60)
    a.run()
    return a


def test_main_renders_without_exceptions(at):
    assert not at.exception
    assert len(at.tabs) == 5
    assert any("Система моніторингу" in str(m.value) for m in at.markdown)


def test_api_key_never_shown(at):
    # у пісочниці/без мережі сервіс погоди недоступний — повідомлення не повинно містити ключ
    parts = [str(e.value) for e in at.markdown] + [str(e.value) for e in at.caption]
    assert FAKE_KEY not in " ".join(parts)
