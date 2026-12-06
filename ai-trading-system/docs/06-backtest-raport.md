# 06. Raport z testów historycznych (backtest)

> Wygenerowano automatycznie: 2026-12-06 (`python -m trading.backtest.report`).
> Wszystkie wyniki to **wyłącznie okresy out-of-sample z walk-forward** — parametry wybierane na
> oknie treningowym wg Sharpe (nie wg stopy zwrotu), testowane na kolejnym, nieznanym oknie.
> Wyniki historyczne nie gwarantują przyszłych.

## 1. Metodologia

| Element | Rozwiązanie |
|---|---|
| Dane dzienne | NASDAQ Composite (FRED `NASDAQCOM`), 1981-02-05 – 2026-12-04 (OOS) |
| Dane miesięczne | S&P 500 z dywidendami, CAPE, zyski, CPI (R. Shiller, Yale), 1960-01-31 – 2023-09-30 (OOS) |
| Stopa wolna od ryzyka | T-bill 3M (FRED `DTB3`, od 1954; dla 1940–1953 przyjęto wartość z 1954 r. ≈1,3% — przybliżenie, realnie stopy były niższe 0,4–1,5%) |
| Kurs USD/PLN | NBP tabela A (od 2002) |
| Look-ahead bias | sygnał z danych ≤ t, pozycja od okresu t+1; CAPE/percentyle liczone *expanding*; zyski Shillera z 3-mies. opóźnieniem publikacji |
| Survivorship bias | testy na indeksach (nie na dzisiejszym składzie spółek) — brak efektu „wybranych zwycięzców” |
| Przeuczenie | małe siatki parametrów, wybór po Sharpe, walk-forward (dzienne: 10 lat trening / 3 lata test; miesięczne: 20 / 5), porównanie IS vs OOS |
| Koszty (bazowe) | prowizja 0,05% + ½ spreadu 0,02% + poślizg 0,05% na stronę (≈ IBKR, płynny ETF) |
| Koszty (stres) | prowizja 0,15% + ½ spreadu 0,05% + poślizg 0,15% + FX 0,25% na transakcję |
| Ograniczenia | brak dźwigni i krótkiej sprzedaży (waga 0–1) — zgodnie z zasadami systemu |

**Zastrzeżenia (ważne):**
- Dla strategii z wagą ciągłą (Value, Growth z „podłogą”, mieszana) kolumna „Transakcje” to liczba rebalansów > 5 pp; Profit Factor i skuteczność nie mają sensu („—”).
- `NASDAQCOM` to indeks **cenowy** (bez dywidend ~0,7–1%/rok) — zaniża B&H i ekspozycję strategii w podobnym stopniu.
- Indeks nie był bezpośrednio inwestowalny przed ETF-ami (QQQ od 1999; UCITS CNDX od 2010).
- Strategie Value i Growth testowane są na poziomie **rynku** (wycena CAPE, dynamika zysków S&P 500),
  nie na pojedynczych spółkach — rzetelny test selekcji spółek wymaga bazy fundamentów
  *point-in-time* z uwzględnieniem spółek wycofanych (np. Sharadar/Compustat — usługa płatna, do Twojej decyzji).
- Podatek Belki (19%) nie jest odliczany; strategie aktywne realizują zyski częściej niż B&H (gorzej dla nich po podatku).
- Dane Shillera w pobranym pliku kończą się 2023-09-30.

## 2. Wyniki — dane dzienne (NASDAQ Composite, walk-forward OOS, koszty bazowe)

| Strategia | CAGR | Stopa zwrotu (łączna) | Maks. obsunięcie | Sharpe | Sortino | Profit Factor | Skuteczność | Transakcje | Ekspozycja | Koszty/rok |
|---|---|---|---|---|---|---|---|---|---|---|
| Buy & Hold (walk-forward OOS) | 11.1% | 12331% | -77.9% | 0.42 | 0.59 | — | 100% | 1 | 100% | 0.00% |
| Trend Following (walk-forward OOS) | 11.4% | 13854% | -50.9% | 0.57 | 0.79 | 3.73 | 32% | 138 | 70% | 0.72% |
| Momentum (walk-forward OOS) | 11.7% | 16099% | -37.9% | 0.59 | 0.80 | 4.55 | 41% | 143 | 67% | 0.75% |
| Mean Reversion (walk-forward OOS) | 2.8% | 262% | -29.3% | -0.09 | -0.12 | 0.95 | 65% | 248 | 11% | 1.30% |
| Strategia mieszana (walk-forward OOS) | 8.2% | 3537% | -35.2% | 0.43 | 0.58 | — | — | 1009 | 51% | 0.89% |

### Wrażliwość na koszty (scenariusz stresowy)

| Strategia | CAGR | Stopa zwrotu (łączna) | Maks. obsunięcie | Sharpe | Sortino | Profit Factor | Skuteczność | Transakcje | Ekspozycja | Koszty/rok |
|---|---|---|---|---|---|---|---|---|---|---|
| Buy & Hold (walk-forward OOS) | 11.1% | 12331% | -77.9% | 0.42 | 0.59 | — | 100% | 1 | 100% | 0.00% |
| Trend Following (walk-forward OOS) | 10.0% | 7880% | -57.9% | 0.48 | 0.66 | 4.12 | 49% | 70 | 70% | 1.82% |
| Momentum (walk-forward OOS) | 8.3% | 3719% | -37.3% | 0.35 | 0.48 | 2.82 | 29% | 134 | 68% | 3.49% |
| Mean Reversion (walk-forward OOS) | -1.4% | -48% | -61.9% | -0.70 | -0.86 | 0.33 | 41% | 191 | 10% | 5.01% |
| Strategia mieszana (walk-forward OOS) | 4.4% | 607% | -37.7% | 0.10 | 0.14 | — | — | 1009 | 51% | 4.46% |

## 3. Wyniki — dane miesięczne (S&P 500 z dywidendami, walk-forward OOS)

| Strategia | CAGR | Stopa zwrotu (łączna) | Maks. obsunięcie | Sharpe | Sortino | Profit Factor | Skuteczność | Transakcje | Ekspozycja | Koszty/rok |
|---|---|---|---|---|---|---|---|---|---|---|
| Buy & Hold (walk-forward OOS) | 10.1% | 46547% | -48.9% | 0.51 | 0.72 | — | 100% | 1 | 100% | 0.00% |
| Value (CAPE) (walk-forward OOS) | 7.9% | 12272% | -35.4% | 0.45 | 0.67 | — | — | 93 | 57% | 0.02% |
| Growth (dynamika zysków) (walk-forward OOS) | 7.6% | 10595% | -39.0% | 0.39 | 0.54 | — | — | 38 | 70% | 0.05% |
| Trend Following (walk-forward OOS) | 10.9% | 73435% | -19.1% | 0.76 | 1.17 | 10.98 | 64% | 42 | 70% | 0.15% |
| Momentum (walk-forward OOS) | 9.1% | 26110% | -25.1% | 0.55 | 0.79 | 7.24 | 66% | 38 | 70% | 0.14% |
| Strategia mieszana (walk-forward OOS) | 9.0% | 23874% | -21.3% | 0.62 | 0.90 | — | — | 154 | 67% | 0.07% |

## 4. Zachowanie w kryzysach (stopa zwrotu w okresie i maks. obsunięcie)

### Dzienne (NASDAQ)
| Strategia | Krach 1987 | Bessa 1990 | Bańka dot-com 2000–02 | Kryzys finansowy 2007–09 | COVID 2020 | Bessa 2022 |
|---|---|---|---|---|---|---|
| Buy & Hold (walk-forward OOS) | -35.5% (DD -35.9%) | -30.5% (DD -30.7%) | -77.9% (DD -77.9%) | -54.5% (DD -55.6%) | -29.5% (DD -30.1%) | -36.1% (DD -36.4%) |
| Trend Following (walk-forward OOS) | -3.9% (DD -5.0%) | -3.6% (DD -5.4%) | -34.9% (DD -35.5%) | -10.6% (DD -14.1%) | -18.4% (DD -19.1%) | -10.8% (DD -12.3%) |
| Momentum (walk-forward OOS) | -5.8% (DD -6.8%) | -5.3% (DD -6.9%) | -25.6% (DD -34.2%) | -11.3% (DD -14.1%) | -35.4% (DD -35.9%) | -19.0% (DD -20.8%) |
| Mean Reversion (walk-forward OOS) | -17.2% (DD -17.9%) | -7.1% (DD -8.5%) | 2.5% (DD -12.4%) | 3.7% (DD -1.8%) | -17.2% (DD -17.2%) | -3.1% (DD -9.5%) |
| Strategia mieszana (walk-forward OOS) | -19.3% (DD -22.0%) | -3.6% (DD -5.1%) | -33.1% (DD -35.2%) | -10.5% (DD -12.7%) | -17.2% (DD -17.6%) | -7.4% (DD -9.9%) |

### Miesięczne (S&P 500)
| Strategia | Bessa 1973–74 | Krach 1987 | Bańka dot-com | Kryzys finansowy | COVID 2020 | Bessa 2022 |
|---|---|---|---|---|---|---|
| Buy & Hold (walk-forward OOS) | -38.3% (DD -38.9%) | -20.1% (DD -25.0%) | -39.3% (DD -39.8%) | -44.3% (DD -45.9%) | -16.1% (DD -18.9%) | -16.4% (DD -16.7%) |
| Value (CAPE) (walk-forward OOS) | -34.7% (DD -35.2%) | -9.6% (DD -12.3%) | -18.7% (DD -19.2%) | -20.9% (DD -21.7%) | -1.7% (DD -2.3%) | -0.4% (DD -1.2%) |
| Growth (dynamika zysków) (walk-forward OOS) | -38.3% (DD -38.9%) | -12.5% (DD -17.8%) | -23.4% (DD -24.1%) | -15.1% (DD -17.6%) | -16.1% (DD -18.9%) | -16.4% (DD -16.7%) |
| Trend Following (walk-forward OOS) | 5.1% (DD -6.3%) | -8.7% (DD -14.6%) | -0.2% (DD -6.4%) | -7.5% (DD -11.2%) | -16.2% (DD -19.0%) | -3.8% (DD -5.0%) |
| Momentum (walk-forward OOS) | -5.9% (DD -11.9%) | -20.3% (DD -25.1%) | -15.7% (DD -16.7%) | -8.0% (DD -11.5%) | -16.1% (DD -18.9%) | -15.3% (DD -16.1%) |
| Strategia mieszana (walk-forward OOS) | -20.5% (DD -21.3%) | -11.7% (DD -15.7%) | -9.7% (DD -10.5%) | -12.6% (DD -14.8%) | -13.2% (DD -15.6%) | -10.0% (DD -10.5%) |

## 5. Wynik w PLN (inwestor z Polski, od 2002, kurs NBP 3.9480 → 4.1175)

| Strategia | CAGR w USD | CAGR w PLN | Maks. obsunięcie w PLN |
|---|---|---|---|
| Buy & Hold (walk-forward OOS) | 10.6% | 10.8% | -50.5% |
| Trend Following (walk-forward OOS) | 7.1% | 7.2% | -54.2% |
| Momentum (walk-forward OOS) | 8.3% | 8.5% | -50.8% |
| Mean Reversion (walk-forward OOS) | 3.7% | 3.9% | -41.0% |
| Strategia mieszana (walk-forward OOS) | 7.6% | 7.7% | -51.5% |

## 6. Kontrola przeuczenia: najlepsze parametry na całej próbie (IS) vs walk-forward (OOS)

| Strategia | Najlepsze parametry (cała próba) | Sharpe IS | CAGR IS | Sharpe OOS | CAGR OOS |
|---|---|---|---|---|---|
| Trend Following | `{'n': 100, 'band': 0.0}` | 0.61 | 11.9% | 0.57 | 11.4% |
| Momentum | `{'lookback': 126, 'skip': 0}` | 0.58 | 11.6% | 0.59 | 11.7% |
| Mean Reversion | `{'entry': 10, 'exit_sma': 10}` | -0.18 | 2.5% | -0.09 | 2.8% |

Stabilność parametrów w kolejnych oknach walk-forward (udział okien z najczęstszym zestawem):

| Strategia (dzienne) | Sharpe trening (śr.) | Sharpe test (śr.) | Stabilność parametrów | Najczęstsze parametry |
|---|---|---|---|---|
| Buy & Hold (walk-forward OOS) | 0.43 | 0.51 | 100% | `{}` |
| Trend Following (walk-forward OOS) | 0.84 | 0.63 | 38% | `{'n': 100, 'band': 0.0}` |
| Momentum (walk-forward OOS) | 0.71 | 0.63 | 56% | `{'lookback': 126, 'skip': 0}` |
| Mean Reversion (walk-forward OOS) | -0.14 | 0.01 | 38% | `{'entry': 5, 'exit_sma': 10}` |
| Strategia mieszana (walk-forward OOS) | 0.32 | 0.41 | 100% | `{}` |

## 7. Wnioski

Wnioski opisowe — patrz sekcja „Interpretacja” w docs/06a-interpretacja-backtestow.md
(przygotowana na podstawie powyższych liczb, z rekomendacją strategii do paper tradingu).
