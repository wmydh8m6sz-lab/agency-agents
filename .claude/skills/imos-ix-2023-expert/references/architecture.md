# Architektura rozwiązania imos-ix-2023-expert

## Zasada przewodnia
imos iX 2023 **nie ma publicznego API**. Dlatego budujemy warstwy od najbezpieczniejszych
(pliki, SQL tylko do odczytu) do najbardziej inwazyjnych (sterowanie działającym CAD,
zapis). Każda warstwa ma osobny serwer MCP, osobne uprawnienia i może zostać wyłączona.

```
                    ┌────────────────────────────────────────────┐
                    │ Claude + skill imos-ix-2023-expert (SKILL.md)│
                    └──────┬──────────────┬──────────────┬────────┘
                 MCP stdio │              │              │ (faza 3+)
      ┌────────────────────▼──┐ ┌─────────▼─────────┐ ┌──▼──────────────────────┐
      │ imos-files (Python)   │ │ mssql-readonly-mcp│ │ imos-cad-bridge          │
      │ RO: DXF/XML/CSV/NC    │ │ RO: SELECT (AST)  │ │ MCP server (.NET/Python) │
      │ PathPolicy (roots)    │ │ per-table GRANT   │ │  ⇅ loopback + token      │
      └──────────┬────────────┘ └─────────┬─────────┘ │ plugin .NET 4.8 w acad   │
                 │                        │           │ (tylko edycja AC/2024)   │
   eksporty / IMORDERPATH (kopia)   snapshot bazy imos └──────────┬──────────────┘
                                                                  │ whitelist komend imos
   Faza 4: Integration Server / SIM (XML zleceń) ◄── pliki generowane przez Claude,
           zatwierdzane przez człowieka, wrzucane do folderu importu iBota
```

## Kanały integracji – ocena

| Kanał | Odczyt | Zapis | Edycja OEM | Ryzyko | Decyzja |
|---|---|---|---|---|---|
| Pliki eksportu (XML, DXF, CSV, NC) | ✅ | – | ✅ | niskie | **Faza 1** |
| SQL Server (konto RO na snapshot) | ✅ | ❌ nigdy bezpośrednio | ✅ | niskie przy snapshot | **Faza 1–2** |
| Integration Server / SIM (XML → zlecenie) | ✅ logi | ✅ oficjalna ścieżka | ✅ | średnie | **Faza 4 – preferowana droga zapisu** |
| Output batches Organizera (listy, rysunki, CAM) | ✅ | (generuje imos) | ✅ | niskie | Faza 2–4 |
| Plugin .NET w AutoCAD 2024 (wzorzec dwg-mcp) | ✅ | ✅ (whitelist) | ❌ najpewniej | średnie/wysokie | **Faza 3 – tylko AC** |
| COM AutoCAD.Application | ✅ | ✅ | ❌ (błędy w OEM) | wysokie | odrzucone |
| IPC `IMOS_MMF_IPC_SERVER` (Organizer ↔ CAD) | ? | ✅ | ? | wysokie, nieudokumentowane | odrzucone |
| accoreconsole (autocad-mcp) | – | – | ❌ nie ładuje imos | – | nieprzydatne |
| Bezpośredni zapis do SQL | – | ❌ | – | krytyczne (brak PK/FK, logika w aplikacji) | **zakazane** |

## Mapa celów → kanał

| Cel | Kanał | Faza |
|---|---|---|
| Odczyt projektów | XML/DXF z folderu zlecenia + SQL | 1 |
| Rozpoznawanie brył, elementów, materiałów, okuć, obróbek | XML (hierarchia Order/Article/Part/Edge/Hardware/Program), DXF (XDATA, 3DSOLID), SQL | 1–2 |
| Kontrola oklein, podcięć, cokołów | reguły na listach części + XML obróbek | 1 |
| Kontrola szuflad, zawiasów, okuć | XML Hardware + wiercenia DXF + reguły producenta | 1–2 |
| Wykrywanie kolizji | AABB z DXF (wstępne) → kolizje imos w CAD | 1 / 3 |
| Porównanie z Auftrag | `compare_parts_lists` | 1 |
| Dokumentacja produkcyjna | Output batches imos (oficjalne) + raporty Claude (PDF/XLSX) | 2 |
| Automatyczne wymiarowanie rysunków | imos drawing derivation (oficjalne); ezdxf dla rysunków pomocniczych (nowe pliki) | 3 |
| Programy CNC | iXCAM workflows (oficjalne), Claude tylko weryfikuje | 4 |
| Import zamówień | SIM XML → Integration Server | 4 |
| Zmiana nazw i zapis zleceń | Organizer / Integration Server (archiwizacja), nie przez SQL | 4 |
| Projektowanie od podstaw natywnie | Article Designer + zasady konstrukcyjne; docelowo SIM XML z artykułami katalogowymi lub most CAD (AC) | 3–4 |
| Dane do Formatyzacja 5 | eksport z listy cięcia → konwerter do formatu F5 | 2 |

## Roadmapa

**Faza 1 – rozpoznanie (teraz)**
1. Uruchomienie `Invoke-ImosInventory.ps1 -DeepDotNet` na stacji CAD i serwerze (IS).
2. DBA tworzy snapshot/kopię + login RO; konfiguracja `mssql-readonly-mcp`.
3. Kopia 3–5 reprezentatywnych zleceń (folder zlecenia + PDF Auftrag) do katalogu `IMOS_FILES_ROOTS`.
4. Uzupełnienie `environment.md`, mapy tabel SQL i formatów XML.

**Faza 2 – domenowe API do odczytu**
- Widoki SQL (`ai.v_orders`, `ai.v_parts`, `ai.v_edges`, `ai.v_hardware`, `ai.v_nc_programs`)
  przygotowane i zatwierdzone przez DBA → nowy serwer `imos-domain` z narzędziami
  `find_order`, `get_order_tree`, `get_parts`, `get_hardware`, `check_order` (reguły zakładu).
- Konwerter do Formatyzacja 5 (gdy znany format).

**Faza 3 – most CAD (tylko jeśli edycja AC)**
- Plugin .NET Framework 4.8 dla AutoCAD 2024 wg wzorca dwg-mcp (loopback TCP, token,
  main-thread executor, LockDocument), **bez** eval C#/LISP. Najpierw tylko odczyt
  (encje, XDATA/ExtDict imos, warstwy, bloki), potem whitelisted komendy imos.

**Faza 4 – zapis przez ścieżki oficjalne**
- Generowanie SIM XML → folder importu Integration Server (środowisko testowe imos!).
- Wywoływanie output batches / iXCAM przez IS. Każdy zapis: dry-run, diff, zgoda człowieka,
  log audytowy.

## Środowiska
- **TEST**: osobna instancja SQL z kopią bazy + kopia `IMORDERPATH` + licencja testowa imos
  (zapytać dystrybutora). Wszystko z fazy 3–4 najpierw tutaj.
- **PROD**: tylko odczyt, do odwołania.
