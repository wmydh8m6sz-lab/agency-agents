"""Publiczne, bezpłatne źródła danych (bez kluczy API).

- FRED (St. Louis Fed): indeksy NASDAQ Composite / NASDAQ-100 / S&P 500,
  stopy procentowe (DTB3, DGS10), CPI, VIX — dane makro i do backtestów.
- Robert Shiller (Yale): miesięczny S&P 500 od 1871 z dywidendami, zyskami
  i CAPE — do strategii wartości (valuation) i stopy zwrotu z dywidendami.
- NBP API: kursy średnie USD/PLN, EUR/PLN (tabela A) — przeliczenia na PLN
  i rozliczenia podatkowe (kurs z dnia roboczego poprzedzającego).

Dane są cache'owane na dysku (var/data). Pobierane treści to dane NIEZAUFANE:
parsujemy je ściśle jako liczby, nigdy nie wykonujemy.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
from pathlib import Path

import httpx
import pandas as pd

from ..config import get_settings

UA: dict[str, str] = {}  # FRED odrzuca niestandardowe User-Agenty — zostawiamy domyślny httpx


def _cache_path(name: str) -> Path:
    d = get_settings().data_dir
    d.mkdir(parents=True, exist_ok=True)
    return d / name


log = logging.getLogger("ats.data")


def _fetch(url: str, cache_name: str, max_age_hours: float = 20) -> bytes:
    p = _cache_path(cache_name)
    if p.exists() and (dt.datetime.now().timestamp() - p.stat().st_mtime) < max_age_hours * 3600:
        return p.read_bytes()
    last: Exception | None = None
    for attempt in range(3):
        try:
            r = httpx.get(url, timeout=60, headers=UA, follow_redirects=True)
            r.raise_for_status()
            break
        except httpx.HTTPError as e:  # ponowienia tylko dla ODCZYTU danych — nigdy dla zleceń
            last = e
            import time

            time.sleep(2 * (attempt + 1))
    else:
        if p.exists():
            return p.read_bytes()  # lepsze stare dane niż żadne — ale backtest, nie handel
        # Bez pełnego adresu w komunikacie (może zawierać klucz API w parametrach).
        raise httpx.HTTPError(f"{type(last).__name__}: {url.split('?')[0]}") from None
    p.write_bytes(r.content)
    return r.content


def fred_series(series_id: str, max_age_hours: float = 20) -> pd.Series:
    if not series_id.replace("_", "").isalnum():
        raise ValueError("niepoprawny identyfikator serii")
    key = get_settings().secret("FRED_API_KEY")
    if key:
        # Oficjalne API FRED (bezpłatny klucz) — niezawodne z serwerów; strona fredgraph.csv
        # bywa blokowana przez ochronę antybotową (HTTP 403) dla adresów centrów danych.
        raw = _fetch(f"https://api.stlouisfed.org/fred/series/observations?series_id={series_id}"
                     f"&api_key={key}&file_type=json", f"fredapi_{series_id}.json", max_age_hours)
        obs = json.loads(raw).get("observations", [])
        df = pd.DataFrame([(o.get("date"), o.get("value")) for o in obs], columns=["date", "value"])
    else:
        raw = _fetch(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}",
                     f"fred_{series_id}.csv", max_age_hours)
        df = pd.read_csv(io.BytesIO(raw))
        df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna().set_index("date")["value"].rename(series_id)


def shiller_monthly(max_age_hours: float = 24 * 7) -> pd.DataFrame:
    """Zwraca DataFrame: price, dividend, earnings, cpi, cape (indeks: koniec miesiąca)."""
    raw = _fetch("http://www.econ.yale.edu/~shiller/data/ie_data.xls", "shiller_ie_data.xls", max_age_hours)
    df = pd.read_excel(io.BytesIO(raw), sheet_name="Data", skiprows=7, engine="xlrd")
    df = df.rename(columns={df.columns[0]: "date", df.columns[1]: "price", df.columns[2]: "dividend",
                            df.columns[3]: "earnings", df.columns[4]: "cpi"})
    cape_col = next((c for c in df.columns if str(c).strip().upper() == "CAPE"), None)
    df["cape"] = pd.to_numeric(df[cape_col], errors="coerce") if cape_col else float("nan")
    df = df[pd.to_numeric(df["date"], errors="coerce").notna()].copy()
    d = df["date"].astype(float)
    year = d.astype(int)
    month = ((d - year) * 100).round().astype(int).clip(1, 12)
    df.index = pd.to_datetime({"year": year, "month": month, "day": 1}) + pd.offsets.MonthEnd(0)
    out = df[["price", "dividend", "earnings", "cpi", "cape"]].apply(pd.to_numeric, errors="coerce")
    return out[out["price"].notna()]


def nbp_rate(currency: str, day: dt.date) -> float:
    """Kurs średni NBP z ostatniego dnia roboczego PRZED `day` (zasada podatkowa art. 11a PIT)."""
    if not currency.isalpha() or len(currency) != 3:
        raise ValueError("kod waluty")
    start = day - dt.timedelta(days=10)
    end = day - dt.timedelta(days=1)
    r = httpx.get(
        f"https://api.nbp.pl/api/exchangerates/rates/a/{currency.lower()}/{start}/{end}/?format=json",
        timeout=20, headers=UA,
    )
    r.raise_for_status()
    rates = r.json()["rates"]
    return float(rates[-1]["mid"])


def nbp_series(currency: str, start: dt.date, end: dt.date) -> pd.Series:
    """Szereg kursów NBP (zapytania po max 367 dni)."""
    out = []
    cur = start
    while cur <= end:
        stop = min(cur + dt.timedelta(days=360), end)
        cache = f"nbp_{currency}_{cur}_{stop}.json"
        try:
            raw = _fetch(f"https://api.nbp.pl/api/exchangerates/rates/a/{currency.lower()}/{cur}/{stop}/?format=json",
                         cache, max_age_hours=24 * 365 if stop < dt.date.today() - dt.timedelta(days=5) else 12)
            import json

            out += [(r["effectiveDate"], r["mid"]) for r in json.loads(raw)["rates"]]
        except httpx.HTTPStatusError:
            pass
        cur = stop + dt.timedelta(days=1)
    s = pd.Series({pd.Timestamp(d): v for d, v in out}, name=f"{currency}PLN").sort_index()
    return s


# Posiedzenia FOMC (dzień decyzji o stopach, ogłoszenie 14:00 czasu NY). Zapas na wypadek braku
# dostępu do strony Fed — sprawdzone ze strony federalreserve.gov 27.12.2026.
FOMC_FALLBACK = ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16", "2026-10-28",
                 "2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15",
                 "2027-10-27", "2027-11-17"]
_MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                       "September", "October", "November", "December"], 1)}


def fomc_decision_days() -> list[dt.date]:
    """Dni decyzji FOMC ze strony Fed (cache 7 dni), uzupełnione listą zapasową."""
    import re

    days = {dt.date.fromisoformat(d) for d in FOMC_FALLBACK}
    try:
        html = _fetch("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", "fomc.html", 24 * 7).decode(
            "utf-8", "replace")
        for m in re.finditer(r"(\d{4}) FOMC Meetings", html):
            year, seg = int(m.group(1)), html[m.end():m.end() + 40000]
            nxt = seg.find("FOMC Meetings")
            seg = seg[:nxt] if nxt > 0 else seg
            months = re.findall(r"fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>", seg)
            dates = re.findall(r"fomc-meeting__date[^>]*>([^<]+)<", seg)
            for mon, dd in zip(months, dates, strict=False):
                mon = mon.split("/")[-1].strip()
                last_day = re.findall(r"\d+", dd)
                if mon in _MONTHS and last_day and "notation" not in dd.lower():
                    days.add(dt.date(year, _MONTHS[mon], int(last_day[-1])))
    except Exception as e:  # noqa: BLE001 — zostaje lista zapasowa
        log.warning("Kalendarz FOMC: %s", type(e).__name__)
    return sorted(days)
