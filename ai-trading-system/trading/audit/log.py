"""Dziennik audytowy z łańcuchem skrótów (tamper-evident).

Każdy wpis zawiera hash poprzedniego wpisu. Modyfikacja lub usunięcie
dowolnego wpisu przerywa łańcuch, co wykrywa `verify_chain`. Dodatkowo
każdy wpis jest dopisywany do pliku JSONL (kopia poza bazą danych).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import ROOT
from ..db import AuditEvent, utcnow

GENESIS = "0" * 64
_LOCK_KEY = 7_316_042  # stały klucz blokady doradczej Postgresa dla dopisywania do dziennika
_SECRET_PATTERNS = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]+|PK[A-Z0-9]{16,}|AK[A-Z0-9]{16,}|(?i:api[_-]?key|secret|password|token)\"?\s*[:=]\s*\"?[^\s\",]+)"
)


def _default(o: Any):
    if isinstance(o, Decimal):
        return str(o)
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


def redact(obj: Any) -> Any:
    """Usuwa wszystko, co wygląda na sekret, zanim trafi do logów."""
    if isinstance(obj, dict):
        return {
            k: ("***" if re.search(r"(?i)key|secret|password|token|totp", str(k)) else redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return _SECRET_PATTERNS.sub("***", obj)
    return obj


def _digest(prev: str, ts: str, actor: str, action: str, payload: dict) -> str:
    body = json.dumps(
        {"prev": prev, "ts": ts, "actor": actor, "action": action, "payload": payload},
        sort_keys=True,
        default=_default,
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode()).hexdigest()


def _append(s: Session, actor: str, action: str, payload: dict) -> AuditEvent:
    last = s.execute(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1)).scalar_one_or_none()
    prev = last.hash if last else GENESIS
    ts = utcnow().replace(microsecond=0)
    h = _digest(prev, ts.isoformat(), actor, action, payload)
    ev = AuditEvent(ts=ts, actor=actor, action=action, payload=payload, prev_hash=prev, hash=h)
    s.add(ev)
    s.flush()
    return ev


def audit(s: Session, actor: str, action: str, payload: dict | None = None) -> AuditEvent:
    payload = json.loads(json.dumps(redact(payload or {}), default=_default))
    bind = s.get_bind()
    engine = getattr(bind, "engine", bind)
    if engine.dialect.name == "postgresql":
        # Wpis w osobnej, krótkiej transakcji pod blokadą: kilka procesów (API, harmonogram,
        # analiza w tle) dopisuje równolegle, a transakcja analizy trwa minuty. Liczenie „poprzedniego”
        # wpisu wewnątrz długiej transakcji rozwidlało łańcuch (dwa wpisy z tym samym prev_hash).
        with Session(engine, expire_on_commit=False) as a:
            a.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
            ev = _append(a, actor, action, payload)
            a.commit()
    else:
        ev = _append(s, actor, action, payload)  # SQLite (testy/dev): jeden zapisujący naraz
    try:
        logf = ROOT / "var" / "audit.jsonl"
        logf.parent.mkdir(exist_ok=True)
        with logf.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"id": ev.id, "ts": ev.ts.isoformat(), "actor": actor, "action": action,
                                "payload": payload, "hash": ev.hash, "prev": ev.prev_hash}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return ev


def chain_report(s: Session) -> dict:
    """Weryfikacja łańcucha.

    critical: pierwszy wpis o zmienionej treści albo wskazujący na nieistniejący poprzednik
              (modyfikacja lub usunięcie wpisu) — None, jeśli brak.
    forks:    wpisy z poprawną treścią, których prev_hash wskazuje na INNY istniejący wcześniejszy
              wpis — ślad równoległego dopisywania (błąd sprzed poprawki), nie modyfikacji.
    """
    prev, seen, forks = GENESIS, {GENESIS}, []
    for ev in s.execute(select(AuditEvent).order_by(AuditEvent.id)).scalars():
        ts = ev.ts.astimezone(dt.UTC).replace(tzinfo=None) if ev.ts.tzinfo else ev.ts
        ts_iso = ts.isoformat() + "+00:00"  # SQLite gubi strefę — normalizujemy do UTC ISO z +00:00
        if _digest(ev.prev_hash, ts_iso, ev.actor, ev.action, ev.payload) != ev.hash:
            return {"critical": ev.id, "forks": forks}
        if ev.prev_hash != prev:
            if ev.prev_hash not in seen:
                return {"critical": ev.id, "forks": forks}
            forks.append(ev.id)
        seen.add(ev.hash)
        prev = ev.hash
    return {"critical": None, "forks": forks}


def verify_chain(s: Session) -> tuple[bool, int | None]:
    """Zwraca (ok, id_pierwszego_uszkodzonego_wpisu); rozwidlenia nie są uszkodzeniem treści."""
    r = chain_report(s)
    return r["critical"] is None, r["critical"]
