# 06a. Interpretacja testów historycznych i rekomendacja

Liczby: [06-backtest-raport.md](06-backtest-raport.md). Wszystkie wyniki to okresy **out-of-sample**
z walk-forward, po kosztach. Nie wybieram strategii po najwyższej stopie zwrotu.

## Najważniejsze wnioski

1. **Żadna strategia aktywna nie pokonała wyraźnie Buy & Hold pod względem stopy zwrotu.**
   NASDAQ 1981–2026 (OOS): B&H 11,1% rocznie, Trend Following 11,4%, Momentum 11,7%.
   Na S&P 500 (1960–2023) Trend Following dał 10,9% vs 10,1% dla B&H.
   Różnice mieszczą się w granicach szumu statystycznego.

2. **Strategie trendowe wyraźnie poprawiły profil ryzyka.** Maksymalne obsunięcie spadło
   z −78% do −38/−51% (NASDAQ) i z −49% do −19% (S&P 500). Sharpe wzrósł z 0,42 do 0,57–0,59
   (NASDAQ) i z 0,51 do 0,76 (S&P 500, filtr 10-miesięczny). W kryzysach 1987, 2000–02,
   2008 i 2022 filtr trendu ograniczył straty o 60–90%. **Wyjątek: COVID 2020.** Spadek był za szybki,
   żeby filtr zdążył zareagować. Momentum straciło wtedy więcej niż B&H (−35% vs −30%).

3. **Koszty decydują.** W scenariuszu stresowym (wyższa prowizja i poślizg, przewalutowanie
   0,25% przy każdej transakcji) Momentum spada z 11,7% do 8,3% rocznie. Strategia mieszana
   spada z 8,2% do 4,4%. Wniosek: **rachunek w USD (jedno przewalutowanie), niska rotacja
   i broker z tanim FX** (IBKR: 0,002%). Broker z 0,5% spreadem walutowym i przewalutowaniem
   każdej transakcji zjada przewagę strategii.

4. **Mean Reversion (RSI-2) odrzucona.** Ujemny Sharpe po kosztach bazowych i −1,4% rocznie
   w scenariuszu stresowym. Kandyduje do wyłączenia z systemu.

5. **Value (CAPE) i Growth jako timing rynku obniżają obsunięcia, ale kosztem stopy zwrotu**
   (7,6–7,9% vs 10,1%). Sygnał wyceny działa w horyzoncie wielu lat i długo „za wcześnie”
   wychodzi z rynku. Lepiej traktować go jako czynnik ryzyka dla Macro Analyst niż jako
   samodzielną strategię.

6. **Ryzyko walutowe dla inwestora z PLN (sekcja 5 raportu).** Od 2002 roku strategie trendowe
   w PLN miały obsunięcie podobne do B&H, mimo dużo mniejszego obsunięcia w USD. Powodem są
   gotówka trzymana w USD w czasie „wyjścia z rynku” i umocnienie złotego w latach 2002–2008
   (USD/PLN z ~4,0 do ~2,0). **Wniosek projektowy:** rezerwa gotówkowa systemu i „pozycja poza
   rynkiem” powinny być w PLN, w krótkoterminowych obligacjach skarbowych albo w funduszu
   rynku pieniężnego w PLN. Wymaga to Twojej decyzji (waluta rachunku i instrumenty gotówkowe).

7. **Przeuczenie jest niewielkie.** Sharpe IS (cała próba) 0,61 vs OOS 0,57 dla trendu
   i 0,58 vs 0,59 dla momentum. Parametry są umiarkowanie stabilne (najczęstszy zestaw
   w 38–56% okien). Uwaga na data snooping „na poziomie literatury”: filtr SMA 200/10M jest
   znany od dekad. Przyszła przewaga może być mniejsza.

## Rekomendacja do paper tradingu (do Twojej akceptacji)

| Element | Rekomendacja |
|---|---|
| Rdzeń portfela | ETF UCITS na szeroki indeks (CSPX/CNDX) z **filtrem trendu** (cena > SMA200 dziennie albo > SMA 10 mies.) |
| Część aktywna | Selekcja spółek przez zespół agentów (uniwersum `config/universe.yaml`), wyłącznie gdy reżim rynku jest pozytywny (Macro + filtr trendu) |
| Strategie wyłączone | Mean Reversion (ujemny wynik po kosztach) |
| Częstotliwość | Decyzje raz dziennie przed sesją. Bez handlu intraday. Cel: rotacja < 300%/rok |
| Koszty | Rachunek w USD (IBKR), zlecenia limit, bez przewalutowania przy każdej transakcji |
| Gotówka | Do decyzji: rezerwa w PLN, żeby ograniczyć ryzyko walutowe |
| Oczekiwania | Realistycznie stopa zwrotu zbliżona do rynku przy mniejszych obsunięciach, **nie** „pokonanie rynku” |

## Czego te testy NIE pokazują

- **Selekcji pojedynczych spółek przez agentów LLM.** Rzetelny test wymaga danych point-in-time
  (fundamenty, wiadomości, skład indeksów razem ze spółkami wycofanymi) oraz uruchomienia LLM
  na historii. To kosztowne, a model może „pamiętać” przyszłość ze swojego treningu (look-ahead
  bias w samym modelu). Dlatego weryfikacją agentów ma być **paper trading w czasie rzeczywistym**
  (minimum 3–6 miesięcy), porównany z benchmarkiem i z prostą strategią trendową.
- Podatku (19% Belki). Strategie aktywne realizują zyski częściej, więc po podatku wypadają gorzej
  względem B&H.
- Dywidend na NASDAQ (indeks cenowy). Na S&P 500 dywidendy są uwzględnione.
