"""Uwierzytelnianie panelu: hasło (argon2) + obowiązkowe TOTP (2FA), podpisane ciasteczko sesji.

- Logowanie zawsze wymaga kodu TOTP.
- Operacje krytyczne (wznowienie handlu, zwolnienie kill switcha, poluzowanie limitów,
  tryb LIVE, zatwierdzanie zleceń LIVE) wymagają PONOWNEGO kodu TOTP (step-up).
- Ochrona przed brute-force: limit prób logowania na IP.
- CSRF: ciasteczko SameSite=Strict + wymagany nagłówek X-ATS-Request dla zapytań zmieniających stan.
"""

from __future__ import annotations

import time
from collections import defaultdict

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner

from ..config import get_settings

COOKIE = "ats_session"
SESSION_TTL = 8 * 3600
_ph = PasswordHasher()
_attempts: dict[str, list[float]] = defaultdict(list)
_used_totp: dict[str, float] = {}


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def _signer() -> TimestampSigner:
    sec = get_settings().session_secret.get_secret_value()
    if len(sec) < 32:
        raise HTTPException(503, "Brak skonfigurowanego ATS_SESSION_SECRET (min. 32 znaki)")
    return TimestampSigner(sec, salt="ats-session")


def verify_totp(code: str | None) -> bool:
    secret = get_settings().admin_totp_secret.get_secret_value()
    if not secret or not code or not code.isdigit():
        return False
    ok = pyotp.TOTP(secret).verify(code, valid_window=1)
    if ok:  # jednorazowość kodu (ochrona przed powtórzeniem)
        now = time.time()
        for k, t in list(_used_totp.items()):
            if now - t > 120:
                del _used_totp[k]
        if code in _used_totp:
            return False
        _used_totp[code] = now
    return ok


def check_login(ip: str, username: str, password: str, totp: str) -> bool:
    now = time.time()
    _attempts[ip] = [t for t in _attempts[ip] if now - t < 900]
    if len(_attempts[ip]) >= 5:
        raise HTTPException(429, "Zbyt wiele prób logowania — spróbuj za 15 minut")
    st = get_settings()
    ok = username == st.admin_username and bool(st.admin_password_hash)
    if ok:
        try:
            _ph.verify(st.admin_password_hash, password)
        except VerificationError:
            ok = False
    ok = ok and verify_totp(totp)
    if not ok:
        _attempts[ip].append(now)
    else:
        _attempts.pop(ip, None)
    return ok


def issue(username: str) -> str:
    return _signer().sign(username.encode()).decode()


def current_user(request: Request) -> str:
    tok = request.cookies.get(COOKIE)
    if not tok:
        raise HTTPException(401, "Wymagane logowanie")
    try:
        user = _signer().unsign(tok, max_age=SESSION_TTL).decode()
    except (BadSignature, SignatureExpired) as e:
        raise HTTPException(401, "Sesja wygasła") from e
    if request.method not in ("GET", "HEAD") and request.headers.get("X-ATS-Request") != "1":
        raise HTTPException(403, "Brak nagłówka CSRF")
    return f"user:{user}"
