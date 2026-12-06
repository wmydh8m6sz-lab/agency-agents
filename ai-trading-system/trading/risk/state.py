"""Stan systemu: tryb pracy, KILL SWITCH, automatyczne wstrzymanie handlu.

Zasady:
- Kill switch: aktywacja natychmiastowa (bez 2FA, każdym kanałem: panel,
  CLI, plik-flaga). Zwolnienie wymaga 2FA właściciela.
- Wstrzymanie automatyczne (halt): ustawiane przez system przy nieaktualnych
  danych, awarii API, przekroczeniu limitów, niezgodności stanu rachunku.
  Zwolnienie wymaga człowieka (2FA).
- Tryby LIVE wymagają: ATS_ENV=prod, ATS_LIVE_TRADING_ENABLED=true, brokera
  rzeczywistego oraz osobnej zgody właściciela z 2FA i frazą potwierdzającą.
"""

from __future__ import annotations

import datetime as dt
import hashlib

from sqlalchemy.orm import Session

from ..audit.log import audit
from ..config import Environment, Settings, TradingMode
from ..db import get_state, set_state, utcnow

LIVE_CONFIRMATION_PHRASE = "WŁĄCZAM HANDEL RZECZYWISTY"


class TradingBlocked(Exception):
    pass


def kill_switch_active(s: Session, settings: Settings) -> bool:
    if settings.kill_switch_file.exists():
        return True
    return bool(get_state(s, "kill_switch").get("active", False))


def activate_kill_switch(s: Session, settings: Settings, actor: str, reason: str) -> None:
    settings.kill_switch_file.parent.mkdir(parents=True, exist_ok=True)
    settings.kill_switch_file.write_text(f"{utcnow().isoformat()} {actor}: {reason}\n")
    set_state(s, "kill_switch", {"active": True, "by": actor, "reason": reason, "at": utcnow().isoformat()})
    audit(s, actor, "KILL_SWITCH_ON", {"reason": reason})


def release_kill_switch(s: Session, settings: Settings, actor: str, totp_ok: bool) -> None:
    if not totp_ok:
        raise TradingBlocked("Zwolnienie kill switcha wymaga poprawnego kodu 2FA.")
    settings.kill_switch_file.unlink(missing_ok=True)
    set_state(s, "kill_switch", {"active": False, "by": actor, "at": utcnow().isoformat()})
    audit(s, actor, "KILL_SWITCH_OFF", {})


def halt_state(s: Session) -> dict:
    return get_state(s, "halt", {"active": False})


def halt_trading(s: Session, actor: str, reason: str) -> None:
    cur = halt_state(s)
    if cur.get("active") and cur.get("reason") == reason:
        return
    set_state(s, "halt", {"active": True, "reason": reason, "by": actor, "at": utcnow().isoformat()})
    audit(s, actor, "TRADING_HALTED", {"reason": reason})


def resume_trading(s: Session, actor: str, totp_ok: bool) -> None:
    if not totp_ok:
        raise TradingBlocked("Wznowienie handlu wymaga poprawnego kodu 2FA.")
    set_state(s, "halt", {"active": False, "by": actor, "at": utcnow().isoformat()})
    audit(s, actor, "TRADING_RESUMED", {})


def current_mode(s: Session) -> TradingMode:
    return TradingMode(get_state(s, "mode", {"mode": TradingMode.PAPER.value})["mode"])


def mandate_hash(settings: Settings) -> str:
    return hashlib.sha256(settings.mandate_file.read_bytes()).hexdigest()


def mandate_valid(s: Session, settings: Settings) -> tuple[bool, str]:
    approved = get_state(s, "mandate_approval")
    if not approved.get("sha256"):
        return False, "Mandat nie został zatwierdzony."
    if approved["sha256"] != mandate_hash(settings):
        return False, "Plik mandatu zmienił się po zatwierdzeniu — wymagane ponowne zatwierdzenie."
    import yaml

    m = yaml.safe_load(settings.mandate_file.read_text())
    until = m.get("valid_until")
    if until and dt.date.fromisoformat(str(until)) < dt.date.today():
        return False, "Mandat wygasł."
    return True, "OK"


def set_mode(
    s: Session,
    settings: Settings,
    new: TradingMode,
    actor: str,
    totp_ok: bool = False,
    confirmation: str = "",
) -> TradingMode:
    old = current_mode(s)
    if new.is_live:
        problems = []
        if settings.env != Environment.PROD:
            problems.append("środowisko nie jest produkcyjne (ATS_ENV=prod)")
        if not settings.live_trading_enabled:
            problems.append("handel rzeczywisty wyłączony w konfiguracji serwera (ATS_LIVE_TRADING_ENABLED)")
        if settings.broker == "paper":
            problems.append("skonfigurowany broker to symulator paper")
        if not totp_ok:
            problems.append("brak poprawnego kodu 2FA")
        if confirmation.strip() != LIVE_CONFIRMATION_PHRASE:
            problems.append(f"brak frazy potwierdzającej „{LIVE_CONFIRMATION_PHRASE}”")
        if not actor.startswith("user:"):
            problems.append("tryb rzeczywisty może włączyć wyłącznie człowiek")
        if new == TradingMode.LIVE_AUTO:
            ok, why = mandate_valid(s, settings)
            if not ok:
                problems.append(why)
        if problems:
            audit(s, actor, "MODE_CHANGE_REFUSED", {"from": old.value, "to": new.value, "problems": problems})
            raise TradingBlocked("Nie można włączyć trybu rzeczywistego: " + "; ".join(problems))
    elif old.is_live and not actor.startswith("user:") and not actor.startswith("system:"):
        raise TradingBlocked("Agent nie może zmieniać trybu.")
    set_state(s, "mode", {"mode": new.value, "by": actor, "at": utcnow().isoformat()})
    audit(s, actor, "MODE_CHANGED", {"from": old.value, "to": new.value})
    return new


def approve_mandate(s: Session, settings: Settings, actor: str, totp_ok: bool) -> str:
    if not totp_ok or not actor.startswith("user:"):
        raise TradingBlocked("Zatwierdzenie mandatu wymaga właściciela i 2FA.")
    h = mandate_hash(settings)
    set_state(s, "mandate_approval", {"sha256": h, "by": actor, "at": utcnow().isoformat()})
    audit(s, actor, "MANDATE_APPROVED", {"sha256": h})
    return h


def assert_can_trade(s: Session, settings: Settings) -> TradingMode:
    """Bramka wywoływana przez OMS przed każdym zleceniem."""
    mode = current_mode(s)
    if kill_switch_active(s, settings):
        raise TradingBlocked("KILL SWITCH aktywny — składanie zleceń zablokowane.")
    h = halt_state(s)
    if h.get("active"):
        raise TradingBlocked(f"Handel wstrzymany automatycznie: {h.get('reason')}")
    if mode == TradingMode.RESEARCH:
        raise TradingBlocked("Tryb RESEARCH — wyłącznie analiza, bez zleceń.")
    if mode.is_live and (settings.env != Environment.PROD or not settings.live_trading_enabled):
        # Rozjazd konfiguracji: wymuszamy bezpieczny stan.
        halt_trading(s, "system:gate", "Tryb LIVE bez uprawnień serwera — wymuszono wstrzymanie")
        raise TradingBlocked("Tryb LIVE niedozwolony w tej konfiguracji serwera.")
    return mode
