#!/usr/bin/env python3
"""Niezależny watchdog (osobny kontener `watchdog`).

Sprawdza co 60 s, niezależnie od harmonogramu i API:
- heartbeat harmonogramu w bazie (brak > ATS_WATCHDOG_STALE_MIN min ⇒ alarm),
- dostępność API (/api/health),
- połączenie z bazą danych.

Działa wyłącznie w kierunku bezpiecznym: może alarmować i WSTRZYMAĆ handel,
nigdy nie wznawia handlu, nie zmienia limitów i nie składa zleceń.
W trybach LIVE brak heartbeatu ⇒ wstrzymanie handlu (zlecenia ochronne u brokera pozostają).
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trading.config import get_settings  # noqa: E402
from trading.db import get_state, init_engine, session, utcnow  # noqa: E402
from trading.notify.notifier import notify  # noqa: E402
from trading.risk import state as rstate  # noqa: E402

log = logging.getLogger("ats.watchdog")
API = os.environ.get("ATS_WATCHDOG_API", "http://api:8000/api/health")
STALE = dt.timedelta(minutes=int(os.environ.get("ATS_WATCHDOG_STALE_MIN", "5")))
INTERVAL = int(os.environ.get("ATS_WATCHDOG_INTERVAL_S", "60"))
REALERT = dt.timedelta(minutes=30)


class Alerts:
    """Ogranicza powtórne powiadomienia o tym samym problemie (najwyżej co 30 min)."""

    def __init__(self) -> None:
        self.last: dict[str, dt.datetime] = {}
        self.started = utcnow()
        self.api_failures = 0

    def fire(self, key: str, title: str, msg: str) -> None:
        now = utcnow()
        if key not in self.last or now - self.last[key] > REALERT:
            notify(title, msg, "high")
            self.last[key] = now
        log.warning("%s: %s", title, msg)

    def clear(self, key: str, title: str) -> None:
        if self.last.pop(key, None):
            notify(title, "Stan wrócił do normy.")


def check_once(alerts: Alerts) -> None:
    st = get_settings()
    try:
        with session() as s:
            hb = get_state(s, "heartbeat").get("at")
            age = utcnow() - dt.datetime.fromisoformat(hb) if hb else None
            in_grace = utcnow() - alerts.started < STALE  # po wspólnym starcie usług harmonogram potrzebuje chwili
            if (age is None or age > STALE) and not in_grace:
                txt = "brak" if age is None else f"{int(age.total_seconds() // 60)} min temu"
                alerts.fire("hb", "Harmonogram nie odpowiada", f"Ostatni heartbeat: {txt}.")
                if rstate.current_mode(s).is_live and not rstate.halt_state(s).get("active"):
                    rstate.halt_trading(s, "system:watchdog", f"Brak heartbeatu harmonogramu ({txt})")
                    s.commit()
            else:
                alerts.clear("hb", "Harmonogram działa ponownie")
        alerts.clear("db", "Baza danych dostępna")
    except Exception as e:  # noqa: BLE001
        alerts.fire("db", "Baza danych niedostępna", type(e).__name__)
        # Plik-flaga kill switcha działa bez bazy — w trybie produkcyjnym blokujemy nowe zlecenia.
        if st.env.value == "prod":
            st.kill_switch_file.parent.mkdir(parents=True, exist_ok=True)
            st.kill_switch_file.write_text(f"watchdog {utcnow().isoformat()}: baza niedostępna\n")
    try:
        r = httpx.get(API, timeout=10)
        r.raise_for_status()
        alerts.api_failures = 0
        alerts.clear("api", "Panel/API dostępne")
    except Exception as e:  # noqa: BLE001
        # Po restarcie (np. aktualizacja) API startuje kilkanaście sekund — alarm dopiero po
        # dwóch nieudanych sprawdzeniach z rzędu i nie w okresie rozruchu.
        alerts.api_failures += 1
        in_grace = utcnow() - alerts.started < dt.timedelta(minutes=2)
        if alerts.api_failures >= 2 and not in_grace:
            alerts.fire("api", "Panel/API niedostępne", type(e).__name__)
        else:
            log.info("API nie odpowiada (%s), próba %d — czekam", type(e).__name__, alerts.api_failures)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    init_engine()
    alerts = Alerts()
    once = "--once" in sys.argv
    while True:
        check_once(alerts)
        if once:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
