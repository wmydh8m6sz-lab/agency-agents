"""Kreator pierwszego uruchomienia i wymiana kluczy Alpaca (FastAPI TestClient)."""

import pyotp
import pytest
from fastapi.testclient import TestClient

H = {"X-ATS-Request": "1"}
PK, SK = "PKTESTKEY1234567890", "s" * 40


@pytest.fixture()
def client(env):
    from trading.api.app import app

    with TestClient(app) as c:
        yield c


def _setup(c, **kw):
    sec = c.post("/api/setup/totp", headers=H).json()["secret"]
    body = {"password": "bardzo-dlugie-haslo", "totp": pyotp.TOTP(sec).now(), "alpaca_key": PK, "alpaca_secret": SK,
            "notifications": True, **kw}
    return sec, c.post("/api/setup/complete", json=body, headers=H)


def test_setup_flow_then_locked(client, env):
    from trading.config import get_settings

    assert client.get("/api/setup/status").json() == {"needed": True}
    sec, r = _setup(client)
    assert r.status_code == 200 and r.json()["ntfy_url"].startswith("https://ntfy.sh/ats-")
    st = get_settings()
    assert st.secret("ALPACA_API_KEY") == PK and st.admin_password_hash and st.ntfy_url
    mode = (st.secrets_dir / "alpaca_api_secret").stat().st_mode & 0o777
    assert mode == 0o600
    assert client.get("/api/setup/status").json() == {"needed": False}
    # Kreator trwale wyłączony — nie da się nadpisać hasła ani 2FA.
    assert client.post("/api/setup/totp", headers=H).status_code == 409
    assert _setup_again(client).status_code == 409
    # Logowanie nowymi danymi.
    import time
    time.sleep(0)  # kod 2FA jest jednorazowy — w logowaniu używamy kolejnego okna
    code = pyotp.TOTP(sec).at(int(time.time()) + 30)
    assert client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo", "totp": code}).status_code == 200


def _setup_again(c):
    return c.post("/api/setup/complete", headers=H, json={"password": "inne-haslo-12345", "totp": "123456"})


def test_setup_rejects_bad_code_live_key_and_missing_csrf(client):
    sec = client.post("/api/setup/totp", headers=H).json()["secret"]
    ok_code = pyotp.TOTP(sec).now()
    bad = {"password": "bardzo-dlugie-haslo", "totp": "000000" if ok_code != "000000" else "111111"}
    assert client.post("/api/setup/complete", json=bad, headers=H).status_code == 400
    live = {"password": "bardzo-dlugie-haslo", "totp": ok_code, "alpaca_key": "AKLIVEKEY123456789", "alpaca_secret": SK}
    assert client.post("/api/setup/complete", json=live, headers=H).status_code == 400
    assert client.post("/api/setup/totp").status_code == 403
    assert client.get("/api/setup/status").json() == {"needed": True}


def test_setup_lifts_pre_setup_halt_in_paper(client, s):
    from trading.risk import state as rstate

    rstate.halt_trading(s, "system:scheduler", "Brak kluczy")
    s.commit()
    _, r = _setup(client)
    assert r.status_code == 200
    s.expire_all()
    assert not rstate.halt_state(s).get("active")


def test_key_rotation_requires_2fa(client):
    sec, _ = _setup(client)
    import time
    login_code = pyotp.TOTP(sec).at(int(time.time()) + 30)
    client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo", "totp": login_code})
    r = client.post("/api/settings/alpaca-keys", headers=H, json={"alpaca_key": "PKNEWKEY1234567890", "alpaca_secret": SK, "totp": "000000"})
    assert r.status_code == 403
    code = pyotp.TOTP(sec).at(int(time.time()) - 30)
    r = client.post("/api/settings/alpaca-keys", headers=H, json={"alpaca_key": "PKNEWKEY1234567890", "alpaca_secret": SK, "totp": code})
    assert r.status_code == 200



def test_reveal_ntfy_topic_requires_2fa(client, monkeypatch):
    import time

    import httpx
    sent = []
    monkeypatch.setattr(httpx, "post", lambda url, **kw: sent.append(url))
    sec, r = _setup(client)
    created = r.json()["ntfy_url"]
    client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo",
                                    "totp": pyotp.TOTP(sec).at(int(time.time()) + 30)})
    assert client.post("/api/settings/notifications", headers=H, json={"totp": "000000"}).status_code == 403
    r = client.post("/api/settings/notifications", headers=H, json={"totp": pyotp.TOTP(sec).at(int(time.time()) - 30)})
    assert r.status_code == 200 and r.json()["ntfy_url"] == created and r.json()["topic"].startswith("ats-")
    assert client.post("/api/settings/notifications/test", headers=H).json() == {"ok": True}
    assert sent == [created.rsplit("/", 1)[0]]


def test_llm_key_requires_2fa_valid_format_and_check(client, monkeypatch):
    import time

    from trading.api import setup as setup_mod
    from trading.config import get_settings

    checked = []
    monkeypatch.setattr(setup_mod, "_check_anthropic_key", lambda k: checked.append(k))
    sec, _ = _setup(client)
    client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo",
                                    "totp": pyotp.TOTP(sec).at(int(time.time()) + 30)})
    key = "sk-ant-api03-" + "x" * 40
    assert client.post("/api/settings/llm-key", headers=H, json={"api_key": key, "totp": "000000"}).status_code == 403
    r = client.post("/api/settings/llm-key", headers=H,
                    json={"api_key": "nie-klucz", "totp": pyotp.TOTP(sec).at(int(time.time()) - 30)})
    assert r.status_code == 400 and not checked
    r = client.post("/api/settings/llm-key", headers=H, json={"api_key": key, "totp": pyotp.TOTP(sec).now()})
    assert r.status_code == 200 and checked == [key]
    st = get_settings()
    assert st.secret("ANTHROPIC_API_KEY") == key and st.secret("ATS_LLM_SWITCH") == "on"
    assert client.get("/api/status").json()["llm"]["switch"] is True
    # Wyłączenie bez 2FA (zawsze bezpieczne); w audycie brak klucza.
    assert client.post("/api/settings/llm-switch", headers=H, json={"on": False}).status_code == 200
    assert st.secret("ATS_LLM_SWITCH") == "off"
    assert key not in str(client.get("/api/audit").json())


def test_job_runs_endpoint_hides_routine_monitoring(client, s):
    import time

    from trading.db import JobRun, utcnow

    sec, _ = _setup(client)
    client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo",
                                    "totp": pyotp.TOTP(sec).at(int(time.time()) + 30)})
    for job, status, detail in (("monitor", "OK", "x"), ("decision_cycle", "OK", "AAPL:HOLD:NO_ACTION"),
                                ("monitor", "ERROR", "Traceback\nBrokerError: boom")):
        s.add(JobRun(job=job, status=status, detail=detail, started_at=utcnow()))
    s.commit()
    rows = client.get("/api/jobs").json()
    assert [r["job"] for r in rows] == ["monitor", "decision_cycle"]
    assert rows[0]["detail"] == "BrokerError: boom"


def test_analyze_runs_in_background_one_at_a_time(client, monkeypatch):
    import threading
    import time

    from trading.api import app as app_mod

    started, release = threading.Event(), threading.Event()

    def fake_run(symbol, user):
        started.set()
        release.wait(5)
        app_mod._analysis_lock.release()

    monkeypatch.setattr(app_mod, "_run_analysis", fake_run)
    sec, _ = _setup(client)
    client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo",
                                    "totp": pyotp.TOTP(sec).at(int(time.time()) + 30)})
    r = client.post("/api/analyze", headers=H, json={"symbol": "AAPL"})
    assert r.status_code == 202 and started.wait(2)
    assert client.post("/api/analyze", headers=H, json={"symbol": "MSFT"}).status_code == 409
    release.set()
    time.sleep(0.2)
    assert client.post("/api/analyze", headers=H, json={"symbol": "ZZZZ"}).status_code == 400


def test_data_keys_saved_with_2fa_and_validated(client):
    import time

    from trading.config import get_settings

    sec, _ = _setup(client)
    client.post("/api/login", json={"username": "admin", "password": "bardzo-dlugie-haslo",
                                    "totp": pyotp.TOTP(sec).at(int(time.time()) + 30)})
    body = {"fred_api_key": "a" * 32, "sec_contact": "ATS test@example.com"}
    assert client.post("/api/settings/data-keys", headers=H, json={**body, "totp": "000000"}).status_code == 403
    r = client.post("/api/settings/data-keys", headers=H,
                    json={"fred_api_key": "zly", "totp": pyotp.TOTP(sec).at(int(time.time()) - 30)})
    assert r.status_code == 400
    r = client.post("/api/settings/data-keys", headers=H, json={**body, "totp": pyotp.TOTP(sec).now()})
    assert r.json()["saved"] == ["FRED", "SEC"]
    assert get_settings().secret("FRED_API_KEY") == "a" * 32
