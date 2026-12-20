"""Kreator pierwszego uruchomienia (obsługa z telefonu, bez terminala) i zmiana kluczy brokera.

Kreator działa WYŁĄCZNIE, dopóki nie ustawiono hasła właściciela. Po zakończeniu jest trwale
wyłączony (odpowiedź 409). Panel jest dostępny tylko w prywatnej sieci Tailscale właściciela
(port 8000 nasłuchuje na 127.0.0.1, publiczne porty serwera zamknięte) — kreatora nie da się
„przejąć” z internetu.

Przebieg: (1) serwer generuje sekret TOTP → telefon dodaje go do aplikacji 2FA (link otpauth://),
(2) właściciel podaje hasło, kod 2FA (dowód poprawnego dodania), klucze Alpaca PAPER,
(3) zapis do var/secrets (pliki 600), audyt, zwrot adresu powiadomień ntfy.
"""

from __future__ import annotations

import secrets as pysecrets

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..audit.log import audit
from ..config import get_settings
from ..db import session
from ..risk import state as rstate
from . import auth

router = APIRouter()
_pending_totp: dict[str, str] = {}


def db():
    with session() as s:
        yield s


def ensure_session_secret() -> None:
    st = get_settings()
    if len(st.session_secret.get_secret_value()) < 32 and not st.secret("ATS_SESSION_SECRET"):
        st.write_secret("ATS_SESSION_SECRET", pysecrets.token_urlsafe(48))
        get_settings.cache_clear()


def _setup_needed() -> bool:
    return not get_settings().admin_password_hash


def _csrf(request: Request) -> None:
    if request.headers.get("X-ATS-Request") != "1":
        raise HTTPException(403, "Brak nagłówka CSRF")


def _check_alpaca_keys(key: str, secret: str) -> None:
    if not key.startswith("PK"):
        raise HTTPException(400, "To nie jest klucz konta PAPER (klucz paper zaczyna się od „PK”).")
    if len(key) < 16 or len(secret) < 20 or any(c.isspace() for c in key + secret):
        raise HTTPException(400, "Klucz lub sekret Alpaca wygląda na niekompletny (sprawdź, czy skopiowano całość).")


@router.get("/api/setup/status")
def setup_status():
    return {"needed": _setup_needed()}


@router.post("/api/setup/totp")
def setup_totp(request: Request):
    _csrf(request)
    if not _setup_needed():
        raise HTTPException(409, "Konfiguracja została już zakończona")
    st = get_settings()
    sec = pyotp.random_base32()
    _pending_totp["secret"] = sec
    return {"secret": sec, "uri": pyotp.TOTP(sec).provisioning_uri(name=st.admin_username, issuer_name="ATS")}


class SetupIn(BaseModel):
    password: str = Field(min_length=12, max_length=256)
    totp: str = Field(min_length=6, max_length=6)
    alpaca_key: str = ""
    alpaca_secret: str = ""
    notifications: bool = True


@router.post("/api/setup/complete")
def setup_complete(body: SetupIn, request: Request, s: Session = Depends(db)):
    _csrf(request)
    if not _setup_needed():
        raise HTTPException(409, "Konfiguracja została już zakończona")
    sec = _pending_totp.get("secret")
    if not sec:
        raise HTTPException(400, "Najpierw wygeneruj klucz 2FA (krok 1)")
    if not pyotp.TOTP(sec).verify(body.totp, valid_window=1):
        raise HTTPException(400, "Kod 2FA nieprawidłowy — sprawdź, czy dodano klucz do aplikacji i czy zegar telefonu jest poprawny")
    key, ask = body.alpaca_key.strip(), body.alpaca_secret.strip()
    if key or ask:
        _check_alpaca_keys(key, ask)
    st = get_settings()
    ntfy = ""
    if body.notifications and not st.ntfy_url:
        ntfy = f"https://ntfy.sh/ats-{pysecrets.token_urlsafe(18)}"
        st.write_secret("ATS_NTFY_URL", ntfy)
    if key:
        st.write_secret("ALPACA_API_KEY", key)
        st.write_secret("ALPACA_API_SECRET", ask)
    st.write_secret("ATS_ADMIN_TOTP_SECRET", sec)
    st.write_secret("ATS_ADMIN_PASSWORD_HASH", auth.hash_password(body.password))  # ostatni: kończy kreator
    _pending_totp.clear()
    get_settings.cache_clear()
    audit(s, "user:setup", "SETUP_COMPLETED", {"alpaca_keys": bool(key), "notifications": bool(ntfy)})
    # Wstrzymanie z czasu przed konfiguracją (np. „brak kluczy”) zdejmujemy tylko w trybie paper
    # i tylko gdy właśnie zweryfikowano kod 2FA. Kill switch pozostaje nietknięty.
    if key and not rstate.current_mode(s).is_live and rstate.halt_state(s).get("active"):
        rstate.resume_trading(s, "user:setup", totp_ok=True)
    s.commit()
    return {"ok": True, "ntfy_url": ntfy or get_settings().ntfy_url}


class AlpacaKeysIn(BaseModel):
    alpaca_key: str
    alpaca_secret: str
    totp: str


@router.post("/api/settings/alpaca-keys")
def set_alpaca_keys(body: AlpacaKeysIn, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    """Wymiana kluczy Alpaca PAPER z panelu (wymaga ponownego kodu 2FA)."""
    if not auth.verify_totp(body.totp):
        raise HTTPException(403, "Nieprawidłowy kod 2FA")
    key, sec = body.alpaca_key.strip(), body.alpaca_secret.strip()
    _check_alpaca_keys(key, sec)
    st = get_settings()
    st.write_secret("ALPACA_API_KEY", key)
    st.write_secret("ALPACA_API_SECRET", sec)
    audit(s, user, "ALPACA_KEYS_UPDATED", {"key_prefix": key[:4]})
    s.commit()
    return {"ok": True}


class TotpIn(BaseModel):
    totp: str


@router.post("/api/settings/notifications")
def reveal_notifications(body: TotpIn, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    """Pokazuje temat ntfy (np. gdy nie zapisano go w kreatorze); tworzy go, jeśli go nie ma. Wymaga 2FA."""
    if not auth.verify_totp(body.totp):
        raise HTTPException(403, "Nieprawidłowy kod 2FA")
    st = get_settings()
    url = st.ntfy_url or st.secret("ATS_NTFY_URL")
    created = not url
    if created:
        url = f"https://ntfy.sh/ats-{pysecrets.token_urlsafe(18)}"
        st.write_secret("ATS_NTFY_URL", url)
    audit(s, user, "NTFY_TOPIC_REVEALED", {"created": created})
    s.commit()
    return {"ntfy_url": url, "topic": url.rsplit("/", 1)[-1]}


@router.post("/api/settings/notifications/test")
def test_notification(user: str = Depends(auth.current_user)):
    from ..notify.notifier import notify

    notify("ATS: test powiadomień", "Powiadomienia działają. Tak będą wyglądać informacje o zleceniach [PAPER].")
    return {"ok": True}
