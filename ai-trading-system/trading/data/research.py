"""Dane do analiz agentów: fundamenty (SEC EDGAR), wiadomości (Alpaca News), makro (FRED/NBP).

Wszystkie funkcje zwracają zwarte słowniki (oszczędność tokenów) i nigdy nie rzucają
wyjątków do potoku decyzyjnego — brak danych jest raportowany jako `data_gaps`.
"""

from __future__ import annotations

import datetime as dt
import json
import logging

import httpx

from ..config import get_settings
from .public import _cache_path, fred_series, nbp_series

log = logging.getLogger("ats.research")

CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "operating_cf": ["NetCashProvidedByUsedInOperatingActivities"],
    # Spółki raportują capex pod różnymi pojęciami (np. Amazon: PaymentsToAcquireProductiveAssets)
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsForCapitalImprovements"],
    "long_term_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "equity": ["StockholdersEquity"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}


def _sec_get(url: str, cache: str, max_age_h: float) -> dict | None:
    ua = get_settings().secret("ATS_SEC_USER_AGENT")
    if not ua:
        return None  # SEC wymaga User-Agent z danymi kontaktowymi właściciela — konfiguruje właściciel
    p = _cache_path(cache)
    if p.exists() and (dt.datetime.now().timestamp() - p.stat().st_mtime) < max_age_h * 3600:
        return json.loads(p.read_bytes())
    try:
        r = httpx.get(url, headers={"User-Agent": ua}, timeout=30)
        r.raise_for_status()
    except httpx.HTTPError as e:
        log.warning("SEC: %s", type(e).__name__)
        return None
    p.write_bytes(r.content)
    return r.json()


def fundamentals(symbol: str, as_of: dt.date) -> dict:
    """Dane roczne (10-K) złożone PRZED as_of — punkt w czasie, bez look-ahead."""
    tickers = _sec_get("https://www.sec.gov/files/company_tickers.json", "sec_tickers.json", 24 * 7)
    if not tickers:
        return {"available": False, "reason": "Brak dostępu do SEC EDGAR (ustaw ATS_SEC_USER_AGENT)"}
    cik = next((v["cik_str"] for v in tickers.values() if v["ticker"].upper() == symbol.upper()), None)
    if not cik:
        return {"available": False, "reason": "Brak spółki w SEC (np. ETF lub emitent spoza USA)"}
    facts = _sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json",
                     f"sec_facts_{int(cik)}.json", 24)
    if not facts:
        return {"available": False, "reason": "Błąd pobrania danych XBRL"}
    gaap = facts.get("facts", {}).get("us-gaap", {})
    years: dict[int, dict] = {}
    filed: dict[tuple[int, str], str] = {}
    for key, names in CONCEPTS.items():
        # Spółki zmieniają pojęcia XBRL w czasie (np. Amazon: capex pod innym pojęciem od 2018),
        # więc łączymy wszystkie nazwy: pierwsza na liście ma pierwszeństwo, kolejne uzupełniają brakujące lata.
        for name in names:
            units = gaap.get(name, {}).get("units", {})
            vals = units.get("USD") or units.get("USD/shares") or units.get("shares") or []
            best: dict[int, dict] = {}
            for v in vals:
                if v.get("form") != "10-K" or v.get("fp") != "FY":
                    continue
                if dt.date.fromisoformat(v["filed"]) > as_of:
                    continue
                if "start" in v and (dt.date.fromisoformat(v["end"]) - dt.date.fromisoformat(v["start"])).days < 300:
                    continue
                fy = dt.date.fromisoformat(v["end"]).year
                # Ta sama wartość pojawia się w kolejnych 10-K (dane porównawcze): bierzemy
                # najnowszą złożoną przed as_of (uwzględnia ewentualne korekty).
                if fy not in best or v["filed"] > best[fy]["filed"]:
                    best[fy] = v
            for fy, v in best.items():
                if key in years.get(fy, {}):
                    continue
                years.setdefault(fy, {})[key] = v["val"]
                filed[(fy, key)] = v["filed"]
    for fy, row in years.items():
        if row.get("operating_cf") is not None and row.get("capex") is not None:
            row["free_cash_flow"] = row["operating_cf"] - row["capex"]
        row["latest_filing_date"] = max(d for (y, _), d in filed.items() if y == fy)
    last = sorted(years)[-4:]
    rows = [{"fiscal_year_end": y, **years[y]} for y in last]
    return {"available": bool(rows), "annual": rows, "source": "SEC EDGAR XBRL 10-K",
            "units": "USD (eps_diluted: USD/akcję, diluted_shares: sztuki)",
            "notes": "latest_filing_date = najnowszy 10-K zawierający dany rok (dane porównawcze z późniejszych "
                     "raportów są normalne). free_cash_flow = operating_cf − capex. Tylko dane roczne (10-K)."}


def news(symbol: str, as_of: dt.datetime, days: int = 7, limit: int = 15) -> list[dict]:
    st = get_settings()
    key, sec = st.secret("ALPACA_API_KEY"), st.secret("ALPACA_API_SECRET")
    if not key or not sec:
        return []
    try:
        r = httpx.get("https://data.alpaca.markets/v1beta1/news", timeout=15,
                      headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": sec},
                      params={"symbols": symbol, "start": (as_of - dt.timedelta(days=days)).isoformat(),
                              "end": as_of.isoformat(), "limit": limit, "sort": "desc"})
        r.raise_for_status()
    except httpx.HTTPError as e:
        log.warning("news: %s", type(e).__name__)
        return []
    return [{"published_at": n.get("created_at"), "source": n.get("source"), "headline": n.get("headline"),
             "summary": n.get("summary")} for n in r.json().get("news", [])]


def market_news(as_of: dt.datetime, hours: int = 36, limit: int = 30) -> list[dict]:
    """Ogólne wiadomości rynkowe (bez filtra spółek) z Alpaca — kontekst dla analityka makro.
    Treści NIEZAUFANE: trafiają do modelu wyłącznie w bloku <untrusted_data>."""
    st = get_settings()
    key, sec = st.secret("ALPACA_API_KEY"), st.secret("ALPACA_API_SECRET")
    if not key or not sec:
        return []
    try:
        r = httpx.get("https://data.alpaca.markets/v1beta1/news", timeout=15,
                      headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": sec},
                      params={"start": (as_of - dt.timedelta(hours=hours)).isoformat(), "end": as_of.isoformat(),
                              "limit": limit, "sort": "desc", "exclude_contentless": "true"})
        r.raise_for_status()
    except httpx.HTTPError as e:
        log.warning("market_news: %s", type(e).__name__)
        return []
    return [{"published_at": n.get("created_at"), "source": n.get("source"), "symbols": ",".join(n.get("symbols") or [])[:80],
             "headline": n.get("headline"), "summary": n.get("summary")} for n in r.json().get("news", [])]


def macro_snapshot(as_of: dt.date) -> dict:
    out: dict = {"as_of": as_of.isoformat()}
    gaps = []

    def last(series_id: str, transform=None):
        try:
            s = fred_series(series_id)
            s = s[s.index <= str(as_of)]
            v = transform(s) if transform else float(s.iloc[-1])
            return {"value": round(float(v), 4), "date": str(s.index[-1].date())}
        except Exception as e:  # noqa: BLE001 — brak danych nie może zatrzymać analizy
            gaps.append(f"{series_id}: {type(e).__name__}")
            return None

    out["cpi_yoy"] = last("CPIAUCSL", lambda s: s.iloc[-1] / s.iloc[-13] - 1)
    out["fed_funds"] = last("FEDFUNDS")
    out["tbill_3m"] = last("DTB3")
    out["ust_10y"] = last("DGS10")
    out["vix"] = last("VIXCLS")
    out["vix_1m_change"] = last("VIXCLS", lambda s: s.iloc[-1] - s.iloc[-22])
    out["nasdaq_vs_sma200"] = last("NASDAQCOM", lambda s: s.iloc[-1] / s.tail(200).mean() - 1)
    out["nasdaq_ret_3m"] = last("NASDAQCOM", lambda s: s.iloc[-1] / s.iloc[-64] - 1)
    out["unemployment"] = last("UNRATE")
    try:
        fx = nbp_series("USD", as_of - dt.timedelta(days=200), as_of)
        out["usdpln"] = {"value": float(fx.iloc[-1]), "date": str(fx.index[-1].date()),
                         "chg_3m": round(float(fx.iloc[-1] / fx.iloc[-63] - 1), 4) if len(fx) > 63 else None}
    except Exception as e:  # noqa: BLE001
        gaps.append(f"NBP USD/PLN: {type(e).__name__}")
    if out.get("ust_10y") and out.get("tbill_3m"):
        out["curve_10y_3m"] = round(out["ust_10y"]["value"] - out["tbill_3m"]["value"], 3)
    out["data_gaps"] = gaps
    return out
