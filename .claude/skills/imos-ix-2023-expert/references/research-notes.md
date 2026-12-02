# Analiza repozytoriów i dokumentacji (2026-12-02)

Repozytoria sklonowane płytko i czytane jako dane; nic z nich nie uruchamiano.

## bimwright/dwg-mcp (C#, Apache-2.0, v2.5.2, bardzo aktywne)
- Plugin .NET **w procesie** AutoCAD (osobny build na rok; 2022–2024 → net48, `AutoCAD.NET 24.x`),
  autoload przez `ApplicationPlugins\*.bundle` (`PackageContents.xml`, `SeriesMin/Max`).
- Komunikacja: loopback TCP (2022–2024) / named pipes (2025+), NDJSON, token GUID,
  plik discovery w `%LOCALAPPDATA%`. Wywołania kolejkowane na wątek główny (`Application.Idle`),
  `Document.LockDocument()`, timeout 15 s (`ACAD_BUSY`).
- ~78 narzędzi (query, modify, view, blocks, dims, export DXF, batch atomowy, historia zmian).
- Bezpieczeństwo: `--read-only`, wiązanie PID/dokumentu przed zapisem, LISP zawsze zablokowany,
  allowlista zmiennych systemowych i ścieżek. **Ryzyko:** `dwg_send_code` (Roslyn C#) domyślnie
  włączony; na net48 bez izolacji.
- **Do ponownego użycia w fazie 3:** `src/shared/Transport/*`, `Infrastructure/MainThreadExecutor.cs`,
  `DwgApiExecutor.cs`, `DocumentInvoker.cs`, `CommandDispatcher.cs`; po stronie serwera
  `ReadOnlyPolicy.cs`, `TargetBinding.cs`, `ResponseBudget.cs`. Nie zna edycji OEM.

## andagni/autocad-mcp (Rust, GPL-3.0, preview v0.0.1)
- Nie łączy się z działającym AutoCAD; czyta zamknięte DWG (acadrust), zapis przez
  `accoreconsole.exe` + generowane `.scr/.lsp` (ustawia `SECURELOAD 0`).
- Katalog aktywacji: tylko pełny AutoCAD en-US; **OEM wykluczony**; accoreconsole nie ładuje imos.
- Wartość: wzorce (stale-state guards, read-only domyślnie, sentinel output), referencje AutoLISP.
  Kod – nie (GPL, brak dopasowania).

## oguzhanpisgin/mssql-readonly-mcp (C# .NET 10, MIT, v0.1.1)
- Narzędzia: `list_tables`, `describe_table`, `run_query`.
- Read-only wielowarstwowo: allowlista węzłów AST ScriptDom (tylko jeden SELECT; bez EXEC,
  INTO, zmiennych, UDF, nazw 3/4-członowych, OPENROWSET, FOR XML/JSON), kontrola uprawnień
  loginu przy starcie (odrzuca db_datareader i wszystko ponad SELECT), każda kwerenda w
  transakcji zawsze wycofywanej, `ApplicationIntent=ReadOnly`, log audytowy z łańcuchem hashy.
- Ograniczenia: 1 baza / proces; NOLOCK dozwolony; widoki/synonimy mogą sięgać dalej niż
  widzi parser; Windows auth nietestowane; dane trafiają do dostawcy AI.
- Konfiguracja: `MSSQL_CONNECTION_STRING`, `MSSQL_MCP_AUDIT_LOG`, limity `MSSQL_MCP_MAX_ROWS` (200),
  `MSSQL_MCP_TIMEOUT_SECONDS` (30).

## mozman/ezdxf (Python, MIT, 1.4.5)
- Pełny odczyt DXF R12–R2018, recover, warstwy/bloki/XDATA/extension dict.
- ACIS: odczyt SAT/SAB, siatka tylko dla płaskich ścian (wystarcza dla płyt), brak operacji boolowskich.
- Wymiary (linear/aligned/ordinate/radius…) z `.render()`; rendering do PDF/SVG/PNG.
- `edgeminer`/`edgesmith` – składanie konturów (przydatne do konturów CNC).
- DWG tylko przez ODA File Converter (`odafc`).

## Dokumentacja imos (support.imos3d.com, imos3d.com)
- iX CAD AC 2023 → **AutoCAD 2024**; iX CAD 2023 (OEM) z własną bazą AutoCAD; IS bez AutoCAD.
- SQL 2014–2022, mixed mode; Windows 10/11 Pro; Server 2016–2022. SR2 = 16.0.02.593.
- Integration Server: iBoty, SQL/XML/CSV, import SIM, batch outputów, failover, brak publicznego REST.
- Brak publicznego API/SDK/referencji komend – materiały za logowaniem (Support Center, Academy).
- „Formatyzacja 5” – brak informacji publicznych.

## Źródła zewnętrzne użyte jako [3P]
- PauloCatarino/martelo_orcamentos_v3 (rejestr IMOSACT, tabele IMORDFOLDER/PROADMIN, komendy, IPC)
- atalaymurat/factoryos (hierarchia eksportu cMES JSON)
- LAMNAZZAH/imos-linear-division (składnia podziałów liniowych iX 2023)
