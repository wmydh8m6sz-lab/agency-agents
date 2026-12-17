import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ATS_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("ATS_KILL_SWITCH_FILE", str(tmp_path / "KILL"))
    monkeypatch.setenv("ATS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATS_SECRETS_DIR", str(tmp_path / "secrets"))
    monkeypatch.setenv("ATS_COOKIE_SECURE", "false")
    monkeypatch.setenv("ATS_ENV", "test")
    monkeypatch.setenv("ATS_LLM_ENABLED", "false")
    for k in list(os.environ):
        if k.startswith(("ALPACA_", "ANTHROPIC_", "ATS_ADMIN_", "ATS_SESSION_", "ATS_NTFY")):
            monkeypatch.delenv(k, raising=False)
    from trading import config, db

    config.get_settings.cache_clear()
    db.init_engine(f"sqlite:///{tmp_path / 'test.db'}")
    yield config.get_settings()
    config.get_settings.cache_clear()


@pytest.fixture()
def s(env):
    from trading import db

    with db.session() as sess:
        yield sess
