#!/usr/bin/env python3
"""Weryfikacja połączenia z Alpaca PAPER przed startem paper tradingu.

Domyślnie wyłącznie ODCZYT (nie składa i nie anuluje zleceń). Sprawdza:
- czy klucze są kluczami paper (PK…) i działają,
- stan rachunku: status, waluta, gotówka, dźwignia, krótka sprzedaż, PDT,
- dostęp do notowań (feed IEX) i świec dla uniwersum,
- dostęp do wiadomości.
Opcja --harden ustawia po stronie brokera no_shorting=true i max_margin_multiplier=1
(to samo robi harmonogram przy starcie).

Użycie: python scripts/check_alpaca.py [--harden]
Kod wyjścia 0 = gotowe do paper tradingu, 1 = problem (szczegóły w wyniku).
Sekrety: secrets/alpaca_api_key, secrets/alpaca_api_secret lub zmienne ALPACA_API_KEY/ALPACA_API_SECRET.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from trading.brokers.alpaca import AlpacaBroker  # noqa: E402
from trading.brokers.base import BrokerError  # noqa: E402
from trading.config import get_settings  # noqa: E402
from trading.data.providers import AlpacaDataProvider, DataError  # noqa: E402
from trading.risk.service import load_universe  # noqa: E402


def _local_secret(name: str) -> str | None:
    p = ROOT / "secrets" / name.lower()
    return p.read_text().strip() if p.is_file() and p.read_text().strip() else None


def main() -> int:
    st = get_settings()
    key = st.secret("ALPACA_API_KEY") or _local_secret("ALPACA_API_KEY")
    sec = st.secret("ALPACA_API_SECRET") or _local_secret("ALPACA_API_SECRET")
    out: dict = {"ok": False, "checks": []}

    def check(name: str, ok: bool, detail: str = "") -> bool:
        out["checks"].append({"check": name, "ok": ok, "detail": detail})
        print(f"{'✓' if ok else '✗'} {name}: {detail}", file=sys.stderr)
        return ok

    if not (key and sec):
        check("klucze", False, "brak alpaca_api_key / alpaca_api_secret")
        print(json.dumps(out, ensure_ascii=False))
        return 1
    if not check("klucz paper", key.startswith("PK"), "prefiks PK…" if key.startswith("PK") else "klucz nie jest kluczem paper"):
        print(json.dumps(out, ensure_ascii=False))
        return 1

    try:
        b = AlpacaBroker(key, sec, is_live=False)
        r = b._req("GET", "/v2/account")
        if not check("uwierzytelnienie", r.status_code == 200, f"HTTP {r.status_code}"):
            print(json.dumps(out, ensure_ascii=False))
            return 1
        a = r.json()
        check("status rachunku", a.get("status") == "ACTIVE", str(a.get("status")))
        check("waluta", a.get("currency") == "USD", str(a.get("currency")))
        check("handel niezablokowany", not (a.get("trading_blocked") or a.get("account_blocked")), "")
        equity = float(a.get("equity") or 0)
        check("kapitał paper", equity > 0, f"{equity:,.2f} USD (zalecane: reset konta paper na kwotę planowaną dla LIVE)")
        if "--harden" in sys.argv:
            cfg = b.harden_account()
            check("zabezpieczenie rachunku", True, f"no_shorting={cfg.get('no_shorting')}, "
                  f"max_margin_multiplier={cfg.get('max_margin_multiplier')}")
        cfg = b._req("GET", "/v2/account/configurations").json()
        check("brak krótkiej sprzedaży", bool(cfg.get("no_shorting")),
              "OK" if cfg.get("no_shorting") else "wyłączy ją harmonogram przy starcie (lub uruchom z --harden)")
        check("brak dźwigni", str(cfg.get("max_margin_multiplier")) == "1",
              f"max_margin_multiplier={cfg.get('max_margin_multiplier')}")
        pdt_ok = equity >= 25_000 or int(a.get("daytrade_count") or 0) < 3
        check("reguła PDT", pdt_ok, f"daytrade_count={a.get('daytrade_count')} (system nie robi day tradingu)")
        acct = b.get_account()
        check("pozycje i zlecenia", True, f"{len(acct.positions)} pozycji, {len(acct.open_orders)} otwartych zleceń")
    except BrokerError as e:
        check("rachunek", False, str(e))

    data = AlpacaDataProvider(key, sec)
    missing = []
    for sym, inst in load_universe(st.universe_file).items():
        if inst.exchange not in ("NASDAQ", "NYSE", "ARCA", "AMEX", "BATS"):
            check(f"dane {sym}", True, f"pominięte — {inst.exchange} niedostępne w Alpaca (dotyczy IBKR)")
            continue
        q = data.get_quote(sym)
        try:
            bars = data.get_daily_bars(sym, dt.date.today() - dt.timedelta(days=420))
        except DataError as e:
            bars, q = [], None
            missing.append(f"{sym} ({e})")
            continue
        if q is None or len(bars) < 200:
            missing.append(sym)
        else:
            age_h = (dt.datetime.now(dt.UTC) - q.ts).total_seconds() / 3600
            check(f"dane {sym}", True, f"kurs {q.price} ({age_h:.1f} h temu), {len(bars)} świec")
    check("dane rynkowe (IEX)", not missing, ", ".join(missing) or "komplet")

    try:
        r = httpx.get("https://data.alpaca.markets/v1beta1/news", timeout=15,
                      headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": sec},
                      params={"symbols": "AAPL", "limit": 3})
        check("wiadomości", r.status_code == 200, f"HTTP {r.status_code}, {len(r.json().get('news', []))} pozycji"
              if r.status_code == 200 else f"HTTP {r.status_code}")
    except httpx.HTTPError as e:
        check("wiadomości", False, type(e).__name__)

    out["ok"] = all(c["ok"] for c in out["checks"] if c["check"] not in ("brak krótkiej sprzedaży",))
    print(json.dumps(out, ensure_ascii=False))
    print("\nGOTOWE do paper tradingu." if out["ok"] else "\nSą problemy — patrz ✗ powyżej.", file=sys.stderr)
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    os.environ.setdefault("ATS_LLM_ENABLED", "false")
    sys.exit(main())
