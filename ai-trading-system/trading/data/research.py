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


def _sec_raw(url: str, cache: str, max_age_h: float) -> bytes | None:
    """Surowy dokument z SEC (np. XML formularza 4) — z pamięcią podręczną na dysku."""
    ua = get_settings().secret("ATS_SEC_USER_AGENT")
    if not ua:
        return None
    p = _cache_path(cache)
    if p.exists() and (dt.datetime.now().timestamp() - p.stat().st_mtime) < max_age_h * 3600:
        return p.read_bytes()
    try:
        r = httpx.get(url, headers={"User-Agent": ua}, timeout=30)
        r.raise_for_status()
    except httpx.HTTPError as e:
        log.warning("SEC: %s", type(e).__name__)
        return None
    p.write_bytes(r.content)
    return r.content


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


# Pozycje przepływowe, które można sumować/odejmować (kwartał = różnica narastających okresów).
ADDITIVE = ("revenue", "operating_income", "net_income", "operating_cf", "capex")
BALANCE = ("cash", "long_term_debt", "equity")


def _period_facts(gaap: dict, names: list[str], as_of: dt.date) -> dict[tuple[str, str], dict]:
    """Wartości okresowe (10-Q/10-K, złożone ≤ as_of) po (start, end); najnowsze złożenie wygrywa,
    pierwsze pojęcie z listy ma pierwszeństwo, kolejne uzupełniają brakujące okresy."""
    out: dict[tuple[str, str], dict] = {}
    for name in names:
        units = gaap.get(name, {}).get("units", {})
        vals = units.get("USD") or units.get("USD/shares") or units.get("shares") or []
        best: dict[tuple[str, str], dict] = {}
        for v in vals:
            if v.get("form") not in ("10-Q", "10-K") or dt.date.fromisoformat(v["filed"]) > as_of:
                continue
            k = (v.get("start", ""), v["end"])
            if k not in best or v["filed"] > best[k]["filed"]:
                best[k] = v
        for k, v in best.items():
            out.setdefault(k, v)
    return out


def _quarters(facts: dict[tuple[str, str], dict], additive: bool) -> dict[str, float]:
    """Wartości kwartalne po dacie końca kwartału. Bezpośrednie (okres 80–100 dni) albo —
    dla pozycji addytywnych — różnica dwóch okresów narastających o tym samym początku
    (np. 9M − 6M, rok − 9M = IV kwartał, którego spółki zwykle nie raportują osobno)."""
    days = lambda a, b: (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days  # noqa: E731
    q = {end: v["val"] for (start, end), v in facts.items() if start and 80 <= days(start, end) <= 100}
    if additive:
        by_start: dict[str, list[tuple[str, float]]] = {}
        for (start, end), v in facts.items():
            if start:
                by_start.setdefault(start, []).append((end, v["val"]))
        for lst in by_start.values():
            lst.sort()
            for (e1, v1), (e2, v2) in zip(lst, lst[1:], strict=False):
                if 80 <= days(e1, e2) <= 100 and e2 not in q:
                    q[e2] = v2 - v1
    return q


def _recent(gaap: dict, as_of: dt.date) -> dict:
    """Ostatnie kwartały, suma 4 kwartałów (TTM) i najnowszy bilans — dane z 10-Q, nie tylko z 10-K."""
    qs: dict[str, dict[str, float]] = {}
    for key in (*ADDITIVE, "eps_diluted", "diluted_shares"):
        for end, val in _quarters(_period_facts(gaap, CONCEPTS[key], as_of), key in ADDITIVE).items():
            qs.setdefault(end, {})[key] = val
    ends = sorted(qs)
    rows = []
    for end in ends[-6:]:
        r = {"quarter_end": end, **qs[end]}
        if r.get("operating_cf") is not None and r.get("capex") is not None:
            r["free_cash_flow"] = r["operating_cf"] - r["capex"]
        rows.append(r)
    out: dict = {"quarterly": rows}
    last4 = ends[-4:]
    if len(last4) == 4 and (dt.date.fromisoformat(last4[-1]) - dt.date.fromisoformat(last4[0])).days < 300:
        ttm = {"period_end": last4[-1]}
        for key in ADDITIVE:
            vals = [qs[e].get(key) for e in last4]
            if all(v is not None for v in vals):
                ttm[key] = sum(vals)
        if "operating_cf" in ttm and "capex" in ttm:
            ttm["free_cash_flow"] = ttm["operating_cf"] - ttm["capex"]
        shares = qs[last4[-1]].get("diluted_shares")
        if shares and "net_income" in ttm:
            ttm["eps_diluted_ttm"] = round(ttm["net_income"] / shares, 2)
            ttm["diluted_shares_latest_quarter"] = shares
        out["ttm"] = ttm
    bal: dict = {}
    for key in BALANCE:
        facts = {k: v for k, v in _period_facts(gaap, CONCEPTS[key], as_of).items() if not k[0]}
        if facts:
            end = max(e for _, e in facts)
            bal[key], bal["as_of_end"] = facts[("", end)]["val"], max(end, bal.get("as_of_end", ""))
    if bal:
        out["latest_balance"] = bal
    return out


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
    return {"available": bool(rows), "annual": rows, **_recent(gaap, as_of),
            "source": "SEC EDGAR XBRL 10-K i 10-Q",
            "units": "USD (eps_diluted: USD/akcję, diluted_shares: sztuki)",
            "notes": "annual: lata obrotowe z 10-K; latest_filing_date = najnowszy 10-K zawierający dany rok (dane "
                     "porównawcze z późniejszych raportów są normalne). quarterly: ostatnie kwartały z 10-Q; IV kwartał "
                     "wyliczony jako rok − 9 miesięcy, a przepływy kwartalne jako różnice okresów narastających. "
                     "ttm: suma 4 ostatnich kwartałów; eps_diluted_ttm = zysk netto TTM / akcje rozwodnione z "
                     "ostatniego kwartału. latest_balance: najnowszy bilans (10-Q lub 10-K). "
                     "free_cash_flow = operating_cf − capex. Wycenę (P/E, P/FCF) licz na TTM."}


def _cik(symbol: str) -> int | None:
    tickers = _sec_get("https://www.sec.gov/files/company_tickers.json", "sec_tickers.json", 24 * 7)
    if not tickers:
        return None
    cik = next((v["cik_str"] for v in tickers.values() if v["ticker"].upper() == symbol.upper()), None)
    return int(cik) if cik else None


def earnings_calendar(symbol: str, as_of: dt.date) -> dict:
    """Daty publikacji wyników (8-K pozycja 2.02 w SEC) i szacunek następnej.

    Szacunek: ta sama publikacja sprzed roku + 364 dni (spółki trzymają się rytmu kwartałów);
    zapasowo ostatnia + mediana odstępów. To szacunek (± kilka dni), nie oficjalna data.
    """
    cik = _cik(symbol)
    if not cik:
        return {"available": False, "reason": "Brak spółki w SEC lub brak ATS_SEC_USER_AGENT"}
    sub = _sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", f"sec_sub_{cik}.json", 12)
    if not sub:
        return {"available": False, "reason": "Błąd pobrania listy raportów SEC"}
    r = sub.get("filings", {}).get("recent", {})
    dates = sorted({dt.date.fromisoformat(d) for f, d, it in zip(r.get("form", []), r.get("filingDate", []),
                                                                   r.get("items", []), strict=False)
                    if f == "8-K" and "2.02" in (it or "") and dt.date.fromisoformat(d) <= as_of})
    if len(dates) < 2:
        return {"available": False, "reason": "Za mało historii publikacji wyników"}
    last = dates[-1]
    yearly = [d + dt.timedelta(days=364) for d in dates if d + dt.timedelta(days=364) > last + dt.timedelta(days=45)]
    if yearly:
        nxt, method = min(yearly), "rok wcześniej + 364 dni"
    else:
        gaps = sorted((b - a).days for a, b in zip(dates[-5:], dates[-4:], strict=False))
        nxt, method = last + dt.timedelta(days=gaps[len(gaps) // 2]), "ostatnia + mediana odstępów"
    while nxt < as_of:  # szacunek już minął, a nowej publikacji nie ma — przesuwamy o kwartał
        nxt += dt.timedelta(days=91)
    return {"available": True, "last_release": last.isoformat(), "next_estimate": nxt.isoformat(),
            "days_to_next": (nxt - as_of).days, "method": method,
            "recent_releases": [d.isoformat() for d in dates[-4:]],
            "note": "Data następnej publikacji jest szacunkiem z historii (8-K 2.02), błąd zwykle kilka dni."}


def _form4(xml: bytes) -> list[dict]:
    """Transakcje na akcjach z formularza 4 (bez instrumentów pochodnych)."""
    import xml.etree.ElementTree as ET  # noqa: N817

    # Dokument z zewnątrz: odrzucamy DTD/encje (formularze 4 ich nie używają) — ochrona przed
    # atakami typu XXE / „billion laughs” bez dodatkowej biblioteki.
    if b"<!DOCTYPE" in xml[:2000] or b"<!ENTITY" in xml:
        raise ValueError("XML z deklaracją DTD odrzucony")
    r = ET.fromstring(xml)  # noqa: S314 — wejście sprawdzone powyżej
    name = (r.findtext("reportingOwner/reportingOwnerId/rptOwnerName") or "?")[:60]
    rel = r.find("reportingOwner/reportingOwnerRelationship")
    title = ((rel.findtext("officerTitle") if rel is not None else "") or
             ("Director" if rel is not None and (rel.findtext("isDirector") or "").strip() in ("1", "true") else "")
             or "?")[:60]
    planned = any((e.text or "").strip() in ("1", "true") for e in r.iter("aff10b5One"))
    out = []
    for tr in r.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = tr.findtext("transactionCoding/transactionCode")
        try:
            sh = float(tr.findtext("transactionAmounts/transactionShares/value") or 0)
            px = float(tr.findtext("transactionAmounts/transactionPricePerShare/value") or 0)
        except ValueError:
            continue
        out.append({"insider": name, "title": title, "code": code, "date": tr.findtext("transactionDate/value"),
                    "value": sh * px, "planned_10b5_1": planned})
    return out


def insiders(symbol: str, as_of: dt.date, days: int = 90, max_filings: int = 25) -> dict:
    """Zakupy i sprzedaże insiderów (zarząd, rada) z formularzy 4 w SEC za ostatnie `days` dni."""
    cik = _cik(symbol)
    if not cik:
        return {"available": False, "reason": "Brak spółki w SEC lub brak ATS_SEC_USER_AGENT"}
    sub = _sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", f"sec_sub_{cik}.json", 12)
    if not sub:
        return {"available": False, "reason": "Błąd pobrania listy raportów SEC"}
    r = sub.get("filings", {}).get("recent", {})
    since = as_of - dt.timedelta(days=days)
    docs = [(a, p) for f, d, a, p in zip(r.get("form", []), r.get("filingDate", []), r.get("accessionNumber", []),
                                         r.get("primaryDocument", []), strict=False)
            if f == "4" and since <= dt.date.fromisoformat(d) <= as_of][:max_filings]
    tx = []
    for acc, doc in docs:
        fname = doc.rsplit("/", 1)[-1]  # bez katalogu xsl… = surowy XML
        raw = _sec_raw(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{fname}",
                       f"sec_f4_{acc}.xml", 24 * 365)
        if raw:
            try:
                tx += _form4(raw)
            except Exception as e:  # noqa: BLE001 — pojedynczy wadliwy dokument pomijamy
                log.warning("Form 4 %s: %s", acc, type(e).__name__)
    buys = [x for x in tx if x["code"] == "P"]
    sells = [x for x in tx if x["code"] == "S"]
    sv = sum(x["value"] for x in sells)
    return {
        "available": True, "days": days, "filings_checked": len(docs),
        "open_market_buys": len(buys), "distinct_buyers": len({x["insider"] for x in buys}),
        "buy_value_usd": round(sum(x["value"] for x in buys)),
        "buyers": sorted({f"{x['insider']} ({x['title']})" for x in buys})[:8],
        "open_market_sells": len(sells), "sell_value_usd": round(sv),
        "sell_share_under_10b5_1_plans": round(sum(x["value"] for x in sells if x["planned_10b5_1"]) / sv, 2) if sv else None,
        "note": ("Zakupy na rynku (kod P) przez kilku insiderów naraz to jeden z nielicznych sygnałów z udokumentowaną "
                 "przewagą. Sprzedaże są częste (wynagrodzenie w akcjach, podatki, plany 10b5-1 ustalane z góry) "
                 "i same w sobie mało znaczą. Dane: formularze 4 SEC, maks. 25 najnowszych."),
    }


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
    out["oil_wti"] = last("DCOILWTICO")
    out["oil_wti_3m_change"] = last("DCOILWTICO", lambda s: s.iloc[-1] / s.iloc[-64] - 1)
    out["usd_broad_index"] = last("DTWEXBGS")
    out["usd_broad_3m_change"] = last("DTWEXBGS", lambda s: s.iloc[-1] / s.iloc[-64] - 1)
    out["high_yield_spread"] = last("BAMLH0A0HYM2")  # premia za ryzyko obligacji śmieciowych (pkt %)
    out["high_yield_spread_3m_change"] = last("BAMLH0A0HYM2", lambda s: s.iloc[-1] - s.iloc[-64])
    out["inflation_expect_10y"] = last("T10YIE")  # inflacja oczekiwana przez rynek (breakeven)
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
