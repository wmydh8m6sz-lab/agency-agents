# 04. Szacunek kosztów miesięcznych

> **Żadna płatna usługa nie została uruchomiona.** Każda pozycja oznaczona 💳 wymaga Twojej decyzji.
> Ceny są orientacyjne na grudzień 2026. Kwoty w USD, przeliczenie po ok. 4,05 PLN/USD.

## 1. Podsumowanie

| Pozycja | Etap paper (teraz) | Etap LIVE (IBKR) | Uwagi |
|---|---|---|---|
| 💳 Claude API (Opus 5.5) | 20–50 USD | 20–50 USD | Twardy budżet w kodzie: `ATS_LLM_MONTHLY_BUDGET_USD=60`. Po jego wyczerpaniu system przechodzi w tryb ilościowy. |
| Dane rynkowe: Alpaca (paper) | 0 | 0 | Darmowy plan: notowania IEX i wiadomości. Wystarczy do analiz dziennych. |
| 💳 Dane rynkowe: IBKR | — | ok. 10 USD | Pakiet US Securities Snapshot & Futures Value Bundle. Zwalniany przy prowizjach ≥ 30 USD/mies. |
| FRED, NBP, SEC EDGAR, Shiller | 0 | 0 | Publiczne. |
| 💳 Serwer VPS (UE) | 0 (lokalnie) | 6–15 USD | 2 vCPU / 4 GB RAM, np. Hetzner CX22 lub OVH. Wymagany dla 24/7. |
| Kopie zapasowe | 0 | ok. 1–2 USD | Snapshot VPS albo zaszyfrowany `pg_dump` do magazynu obiektowego. |
| Powiadomienia (ntfy / Telegram) | 0 | 0 | — |
| Domena + TLS | 0 | 0–1 USD | Opcjonalne. Bezpieczniej jest Tailscale bez publicznego adresu. |
| Prowizje i FX (handel) | 0 (wirtualne) | zob. punkt 3 | Zależą od liczby transakcji. |
| **Razem (bez prowizji)** | **20–50 USD** | **ok. 40–80 USD** | ok. 160–320 PLN |

## 2. Claude API — skąd ta kwota

Ceny Claude Opus 5.5: **4 USD / 1 mln tokenów wejściowych**, **20 USD / 1 mln wyjściowych**, odczyt z cache 0,20 USD.
Rozumowanie modelu liczy się jako tokeny wyjściowe.

| Element | Założenie |
|---|---|
| Kandydaci dziennie | Domyślnie maksymalnie 3. Pre-screening robi kod bez LLM, więc kandydaci bez sygnału nie kosztują nic. |
| Wywołania na kandydata | 9 agentów: fundamentalny, techniczny, wiadomości, sentyment, bull, bear, ryzyko, portfel, CIO |
| Tokeny na wywołanie | ok. 4–6 tys. wejścia (system prompt w cache) oraz 1,5–3 tys. wyjścia (efort `low`; ryzyko i CIO `medium`) |
| Koszt na kandydata | ok. 0,50–0,80 USD |
| Raport makro | 1 wywołanie dziennie, ok. 0,05 USD |
| Audytor | dziennie, tygodniowo, miesięcznie: ok. 1–2 USD/mies. |
| **Miesiąc (21 sesji)** | 21 × 3 × ~0,65 + ~3 ≈ **ok. 45 USD** przy pełnym wykorzystaniu. Realnie mniej, bo często mniej niż 3 kandydatów przechodzi screening. |

Możliwe oszczędności (do Twojej decyzji):
- `ATS_LLM_MODEL=claude-sonnet-5-5` daje ok. 50% kosztu (2/10 USD za 1 mln tokenów) przy nieco słabszej analizie.
- Mniej kandydatów (`max_candidates=1–2`) albo analiza co drugi dzień. Przy strategii średnioterminowej to wystarczy.
- `ATS_LLM_ENABLED=false` oznacza 0 USD: tryb wyłącznie ilościowy.

Faktyczne koszty z dokładnością do wywołania pokazuje panel w zakładce **Audyt → Koszty AI według agentów** (tabela `llm_usage`).

## 3. Koszty transakcyjne (IBKR Ireland, plan Fixed)

| Rynek | Prowizja | Przykład: zlecenie 1 000 USD (5 akcji) |
|---|---|---|
| Akcje i ETF US | 0,005 USD/akcję, min. 1 USD, maks. 1% | 1,00 USD (0,10%) |
| ETF UCITS na LSE (np. CSPX) | 0,05%, min. 3 GBP | ok. 3,80 USD (0,38%) przy 1 000 USD |
| GPW | 0,1%, min. 15 PLN | — |
| Przewalutowanie PLN→USD | ok. 0,002% × kwota, min. 2 USD | 2 USD przy jednorazowej wymianie |

Przy 6–10 transakcjach miesięcznie po ok. 1 000 USD prowizje wynoszą ok. 6–15 USD miesięcznie.
**Wniosek:** przy kapitale 10 000 USD zlecenia nie powinny być mniejsze niż ok. 500–1 000 USD,
bo inaczej minimalne prowizje zjadają wynik. Silnik ryzyka odrzuca zlecenia z kosztem powyżej
`max_total_cost_pct` (0,8%).

## 4. Usługi opcjonalne (nie są potrzebne na start)

| Usługa | Koszt | Kiedy warto |
|---|---|---|
| Dane fundamentalne point-in-time (np. Sharadar, EODHD) | 30–80 USD | Przy backtestach strategii fundamentalnych na pojedynczych spółkach bez błędu przetrwania |
| Alpaca Algo Trader Plus (pełny SIP) | 99 USD | Raczej nie. Przy horyzoncie dziennym dane IEX wystarczą. |
| Dodatkowe pakiety danych IBKR (LSE, GPW) | ok. 2–15 USD | Gdy handel na ETF UCITS lub GPW |

## 5. Decyzje do zatwierdzenia

1. 💳 Klucz Claude API i miesięczny budżet (proponuję 60 USD z twardym limitem w kodzie).
2. Darmowe konto Alpaca (paper) jako źródło danych i drugi symulator.
3. 💳 VPS — dopiero przed testem 24/7. Do tego czasu wystarczy komputer lokalny.
4. 💳 Subskrypcja danych IBKR — dopiero na etapie LIVE.
