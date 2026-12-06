# 01. Research GitHub i audyt bezpieczeństwa

> Stan na 2026-12-06. Dane z GitHub REST API (`search/repositories`). Gwiazdki to miara popularności,
> nie jakości ani bezpieczeństwa. Część projektów ma podejrzanie szybko rosnącą liczbę gwiazdek,
> co może oznaczać sztuczne „pompowanie” — zaznaczono to w tabeli.

## 1. Zasada przyjęta w projekcie

Zgodnie z wymaganiem *„Nie instaluj bezkrytycznie znalezionego kodu”*:

1. Żaden zewnętrzny framework agentowy (TradingAgents, FinRobot, ai-hedge-fund itp.) **nie został zainstalowany**.
   Posłużyły jako źródło wzorców architektury (role agentów, debata bull/bear, menedżer ryzyka).
   Kod systemu napisano od zera, z minimalnym zestawem zależności.
2. Biblioteki brokerskie przed użyciem przeszły **audyt statyczny** wydań z PyPI. Pliki `.whl` pobrano
   i rozpakowano do izolowanego katalogu, kodu nie uruchamiano. Wyniki są w punkcie 4.
3. Agenci AI **nie mają dostępu do narzędzi handlowych MCP**. Zlecenia składa wyłącznie deterministyczny
   OMS, po kontroli silnika ryzyka (szczegóły w [03-architektura.md](03-architektura.md)).

## 2. Porównanie projektów

| Projekt | ★ | Ostatni push | Licencja | Ocena i decyzja |
|---|---|---|---|---|
| **TauricResearch/TradingAgents** | 125,6k | 2026-12-04 | Apache-2.0 | Najbardziej znany wieloagentowy framework tradingowy oparty o LangGraph: analitycy, debata bull/bear, trader, ryzyko. To projekt badawczy bez egzekucji u brokera, kontroli limitów w kodzie i panelu. **Wykorzystany jako wzorzec ról**, nie jako zależność. Bardzo szybki wzrost gwiazdek. |
| virattt/ai-hedge-fund | 65k | 2026-11-09 | MIT | Edukacyjny „AI hedge fund” z agentami-inwestorami w stylu Buffetta itd. Autor wprost zastrzega, że nie służy do realnego handlu. **Tylko inspiracja.** |
| microsoft/qlib | 50,9k | 2026-12-04 | MIT | Dojrzała platforma ilościowa ML: dane, modele alfa, backtest. Ciężka (Cython, własny format danych) i przewyższa potrzeby etapu 1. **Kandydat na etap rozwoju** (badania czynników). |
| langchain-ai/langgraph | 45,9k | 2026-12-06 | MIT | Orkiestracja grafów agentów. **Niepotrzebny:** przepływ 13 kroków jest liniowy i deterministyczny, więc prostszy i łatwiejszy do audytu jest zwykły kod Pythona. |
| nautechsystems/nautilus_trader | 32k | 2026-12-06 | LGPL-3.0 | Profesjonalny silnik event-driven (Rust) z adapterem IBKR. Opcja na przyszłość przy częstszym handlu. Dziś nadmiarowy. |
| QuantConnect/Lean | 22,9k | 2026-12-05 | Apache-2.0 | Silnik backtest/live (C#). Duży ekosystem, ale wymaga innego stosu. Odrzucony. |
| mementum/backtrader | 23,9k | **2024-08-19** | GPL-3.0 | **Nieutrzymywany** (brak commitów od ponad 2 lat), a licencja GPL wymusza udostępnienie kodu przy dystrybucji. **Odrzucony.** Napisano własny wektorowy silnik backtestu (ok. 300 linii, pełna kontrola kosztów i look-ahead). |
| kernc/backtesting.py | 9,4k | 2026-08-05 | **AGPL-3.0** | Licencja AGPL jest ryzykowna przy panelu sieciowym. Odrzucony. |
| polakowo/vectorbt | 10k | 2026-11-28 | NOASSERTION (Commons Clause) | Ograniczenia licencyjne dla zastosowań komercyjnych. Odrzucony. |
| pmorissette/bt | 3k | 2026-12-06 | MIT | Lekki i aktywny. Alternatywa, jeśli własny silnik okaże się niewystarczający. |
| AI4Finance-Foundation/FinGPT | 21,8k | 2026-12-06 | MIT | Fine-tuning otwartych LLM na danych finansowych. Wymaga GPU i własnego hostingu, a modele ustępują Claude. Odrzucony. |
| AI4Finance-Foundation/FinRL | 17,3k | 2026-11-27 | MIT | Uczenie ze wzmocnieniem. Wysokie ryzyko przeuczenia, a polityki są nieprzejrzyste (trudny audyt decyzji). **Odrzucony do handlu.** Ewentualnie do badań. |
| AI4Finance-Foundation/FinRobot | 8,5k | 2026-12-02 | Apache-2.0 | Platforma agentów (AutoGen) do analiz i raportów equity research. Inspiracja dla analityka fundamentalnego. |
| freqtrade/freqtrade | 57,6k | 2026-12-06 | GPL-3.0 | Bot wyłącznie dla kryptowalut, które są w systemie zakazane. Nie dotyczy. |
| ranaroussi/yfinance | 26,1k | 2026-12-03 | Apache-2.0 | Nieoficjalny scraper Yahoo. Narusza ToS i jest niestabilny (w testach HTTP 429). **Nie używany** — dane z FRED, Shiller, NBP, SEC i Alpaca. |
| **alpacahq/alpaca-mcp-server** | 1,2k | 2026-11-24 | MIT | Oficjalny serwer MCP Alpaca. Wyniki audytu w punkcie 4. **Opcjonalnie: tylko narzędzia danych** (dla Claude Code i analiz ad-hoc), nigdy handlowe. |
| alpacahq/alpaca-py | 1,6k | 2026-12-06 | Apache-2.0 | Oficjalne SDK. System używa REST API v2 przez `httpx` (mniej zależności, pełna kontrola ponowień). |
| **ib-api-reloaded/ib_async** | 1,8k | 2026-12-05 | BSD-2 | Następca zarchiwizowanego `ib_insync`. Audyt w punkcie 4. **Wybrany** dla adaptera IBKR. |
| erdewit/ib_insync | 3,3k | 2024-03-14 | BSD-2 | **Zarchiwizowany** (autor zmarł w 2024 r.). Nie używać. |
| code-rabi/interactive-brokers-mcp | 228 | — | — | Nieoficjalny MCP IBKR z małą społecznością. Ryzyko: pełny dostęp do konta. **Odrzucony.** |
| rcontesti/IB_MCP, Hellek1/ib-mcp | 141 / 20 | — | — | Jw. Odrzucone. ArjunDivecha/ibkr-mcp jest zarchiwizowany. |
| pedrobraiti/agentic-trading-mcp | 15 | — | — | Marginalny projekt. Odrzucony. |
| tradermonty/claude-trading-skills | 10k | — | — | Zestaw Skills dla Claude (analizy rynkowe). Inspiracja formatu SKILL.md. Gwiazdki prawdopodobnie zawyżone. |
| Jakeschincariol/day-trader-skill, trader-skill | 11,2k / 2,4k | — | — | Skille day-tradingowe z **podejrzanym wzrostem gwiazdek**. Day trading jest sprzeczny z założeniami systemu. Odrzucone. |
| HKUDS/Vibe-Trading, QuantDinger | 39,8k / 14k | — | — | Nowe projekty „vibe trading” i platformy ilościowe. Za młode do zastosowań z realnym kapitałem. Obserwować. |
| **OpenBB** | — | — | — | Pod nazwą `openbq-org/OpenBB` (76k ★, licencja NOASSERTION) — **możliwy typosquatting** oryginalnego `OpenBB-finance/OpenBB` (zwróć uwagę na literę **q**). Jeśli kiedyś potrzebny, instaluj wyłącznie zweryfikowany pakiet PyPI `openbb` i sprawdzaj wydawcę. Obecnie nieużywany. |
| anthropics/claude-agent-sdk-python | 8,7k | 2026-12-05 | MIT | Oficjalne SDK agentów. **Niepotrzebne w rdzeniu:** agenci mają ustrukturyzowane wyjście i nie mają narzędzi, więc wystarcza Messages API (`anthropic`). |

## 3. Wnioski architektoniczne

- **Najlepszy wzorzec ról** to TradingAgents: analitycy, następnie debata, trader i ryzyko. Rozszerzono go o CIO,
  audytora i agenta egzekucji. Dodano też to, czego w nim brakuje: kontrolę ryzyka **w kodzie** (weto, którego
  model nie może pominąć), OMS z idempotencją, kill switch, tryby pracy, audyt i panel.
- **MCP dla brokerów** jest wygodny w pracy interaktywnej, ale daje modelowi bezpośrednie uprawnienia handlowe.
  Narzędzia typu `close_all_positions` i `cancel_all_orders` są wywoływalne przez model. Stoi to w sprzeczności
  z wymaganiem, by limity były egzekwowane poza AI. Dlatego **MCP jest tylko do odczytu albo wcale**.
- **Własny backtest** zamiast backtradera daje aktywne utrzymanie, licencję bez GPL i jawny model kosztów
  oraz przesunięcia sygnału.

## 4. Audyt statyczny bibliotek (PyPI, bez uruchamiania)

Metoda: `pip download --no-deps`, rozpakowanie do pustego katalogu, przegląd kodu i wyszukiwanie wzorców
`eval|exec|compile|subprocess|os.system|pickle|marshal|base64|socket|requests|urllib|telemetry|analytics`
oraz wszystkich adresów URL i hostów.

### alpaca-mcp-server 2.4.1 (MIT)
- Około 2 070 linii Pythona. Brak `eval`/`exec`, brak telemetrii i zaciemnionego kodu.
- Ruch sieciowy wyłącznie do domen `*.alpaca.markets`.
- **Ryzyko funkcjonalne:** serwer udostępnia narzędzia `cancel_all_orders`, `close_all_positions`,
  wykonanie opcji i handel krypto. **Rekomendacja:** jeśli używać, to z kluczem **konta paper** i z włączonymi
  tylko zestawami narzędzi danych (market data, news). Nigdy z kluczem konta rzeczywistego.

### ib_async 3.0.0 (BSD-2)
- Czysta biblioteka protokołu TWS API. `subprocess` występuje wyłącznie w `ibcontroller.py`, który uruchamia
  IBC/Gateway i nie jest używany przez system.
- Brak telemetrii. Połączenie tylko z hostem i portem podanym w konfiguracji.
- **Decyzja:** dopuszczona jako opcjonalna zależność (`requirements-ibkr.txt`), z przypiętą wersją.

### Zależności rdzenia
Tylko szeroko używane pakiety (`anthropic`, `fastapi`, `uvicorn`, `sqlalchemy`, `psycopg`, `pydantic`, `apscheduler`,
`pyotp`, `argon2-cffi`, `itsdangerous`, `httpx`, `pyyaml`, `pandas`, `numpy`, `xlrd`) z przypiętymi wersjami
w `requirements.txt`. Aktualizacje wykonuj ręcznie: przegląd changeloga, potem testy, dopiero potem wdrożenie.

## 5. Źródła danych (stan faktyczny w testach)

| Źródło | Dostęp | Uwagi |
|---|---|---|
| FRED (St. Louis Fed) | ✅ | Indeksy, VIX, krzywa, T-bill. Odrzuca niestandardowy User-Agent. |
| R. Shiller (Yale) `ie_data.xls` | ✅ | S&P z dywidendami, CAPE, zyski od 1871 r. Dane kończą się w 2023-09. |
| NBP API | ✅ | Kursy USD/PLN (tabela A) do raportowania w PLN. |
| SEC EDGAR | ✅ | Fundamenty point-in-time (data złożenia 10-K). Wymaga User-Agent z kontaktem w sekrecie `ats_sec_user_agent`. |
| Alpaca Market Data + News | 🔑 | Notowania, świece, wiadomości. Wymaga darmowego konta i klucza paper. |
| Stooq | ❌ | Wyzwanie JavaScript (anty-bot). |
| Yahoo Finance | ❌ | HTTP 429 i niezgodność z ToS. |
