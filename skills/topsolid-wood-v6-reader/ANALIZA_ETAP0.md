# topsolid-wood-v6-reader — analiza wykonalności (etap 0)

Status: rozpoznanie. Żadne pliki produkcyjne nie były modyfikowane. Skrypty w `scripts/` są wyłącznie do odczytu i należy je uruchamiać na **kopiach** plików.

## 1. Ustalenia

| Źródło | Wersja TopSolid | Mechanizm | Przydatność dla v6.21 |
|---|---|---|---|
| TopSolidCorporationAPI/MCPServer4TopSolid | 7.19 (`C:\Program Files\TOPSOLID\TopSolid 7.19\bin`) | pythonnet + `TopSolid.Kernel.Automating` | **brak** (API .NET v7), co najwyżej wzorzec FastMCP |
| Julien38300/topsolid-automation-mcp (MIT) | 7.20–7.21 | C#, `TopSolidHost.Connect` po TCP (port 8090) | API **nieprzydatne**; przydatne: ekstrakcja CHM (7z / `hh.exe -decompile`), architektura serwera MCP, wzmianka o imporcie v6 w TopSolid 7 |
| mhammond/pywin32 | — | `win32com.client.Dispatch/GetActiveObject`, `gencache.EnsureDispatch`, `pythoncom.LoadTypeLib` | **kluczowe** dla klienta COM v6 |

Fakty o TopSolid v6 (forum.topsolid.com, FAQ TopSolid):
- v6 jest **serwerem OLE Automation (COM)** z biblioteką typów „TopSolid v6.x Type Library”; klasa `TopSolid.Application` (CLSID `{96DAB3E1-B2C2-4F2A-A175-91AA0275A714}` widziany w v6.18). ProgID — do potwierdzenia w rejestrze.
- Obiekty widziane w kodzie użytkowników: `Application.CurrentDocument`, `Documents.Add/Open`, `Document.Elements`, `Shapes`, `IElement.GetTextProperty("$designation" | "$reference" | "$supplier" | ...)`, `Analyse(topVolume/topArea)`, `Extensions`, `ExecuteMacro(*.lob)` + stos (`PushIntegerOnStack`, `GetDoubleFromStack`).
- Klient zewnętrzny (out-of-process) działa; wymaga poprawnej licencji — błąd `0x80080005` / „tryb demonstracyjny” rozwiązywany plikiem `top.cod` z kodami modułów.
- Luki API rozwiązuje się makrami **TopLip** (`.lip` → `.lob`, osobny moduł licencyjny) wywoływanymi przez `ExecuteMacro`.
- Użytkownicy zgłaszają, że wymiary płyt (długość/grubość) nie są bezpośrednio dostępne przez API — trzeba je liczyć z geometrii/parametrów lub przez TopLip.
- `.top` to zamknięty format binarny (jądro Parasolid wewnątrz). Brak publicznej specyfikacji i znanych prac RE.
- TopSolid 7 (od wersji odpowiadającej v6.21 = 7.14 wzwyż) **importuje** `.top/.dft/.mld/.mat` jednokierunkowo.

## 2. Warianty rozwiązania

| # | Wariant | Co daje | Wykonalność | Ryzyko |
|---|---|---|---|---|
| A | **COM v6 przez pywin32** (TopSolid 6.21 zainstalowany i licencjonowany) | pełna semantyka: elementy, właściwości `$...`, materiały, okleiny/okucia (jeśli wystawione jako elementy/atrybuty), parametry, analiza objętości | **wysoka** — rekomendowany rdzeń | zależność od Windows + licencji; dokładne nazwy metod Wood tylko z CHM/typelib |
| B | **A + makra TopLip** | dostęp do danych, których COM nie wystawia (wymiary płyt, operacje) | średnia | wymaga modułu TopLip i kompilatora `toplip.exe` |
| C | **Eksporty natywne TopSolid'Wood** (lista elementów / nomenklatura Excel/CSV/XML, STEP, DXF, MPR/CIX) parsowane w Pythonie | wymiary, materiały, okleiny, obróbki CNC — bez COM | wysoka, ale półautomatyczna | zależne od konfiguracji eksportu; brak relacji parametrycznych |
| D | **Import do TopSolid 7 + MCP v7** | nowoczesne API .NET, gotowe serwery MCP | tylko jeśli masz licencję v7 | utrata części danych Wood v6 przy imporcie; to nie jest odczyt v6 |
| E | **Bezpośredni parser `.top`** (RE) | odczyt bez TopSolid | **niska** dla geometrii/operacji; średnia dla metadanych tekstowych (nazwy, materiały, atrybuty), jeśli są w postaci jawnej | format zamknięty, Parasolid wewnątrz, możliwe ograniczenia licencyjne (EULA) |

**Rekomendacja:** A jako główny tor (skill + serwer MCP w Pythonie na stacji z TopSolid 6.21), C jako tor zapasowy/walidacyjny, E jedynie jako sonda (`probe_top_file.py`) do odczytu metadanych, jeśli okażą się jawne.

## 3. Proponowana architektura docelowa

```
skills/topsolid-wood-v6-reader/
  SKILL.md                 # instrukcje dla Claude: kiedy/jak czytać, model danych JSON
  scripts/                 # etap 0 (obecny): sondy read-only
  reader/                  # etap 1: biblioteka Python
    com_session.py         #   attach (GetActiveObject) / start; tryb tylko-odczyt (Open bez Save, Close bez zapisu)
    extract.py             #   elementy, wymiary, materiały, okleiny, okucia, parametry, operacje -> JSON
    exports.py             #   parsery eksportów (BOM/CSV/XML, MPR/CIX)
  mcp_server/              # etap 2 (jeśli potrzebny): FastMCP, transport stdio, narzędzia read-only
```

Zasady bezpieczeństwa: praca wyłącznie na kopiach, zakaz `Save/SaveAs` na oryginale, dokument otwierany i zamykany bez zapisu, lista dozwolonych metod COM (whitelist get*/Analyse).

## 4. Czego potrzebuję od użytkownika

1. `TopSolidAPI.chm` (oraz ewentualnie `TopLIP.doc`, inne `*.chm` z `C:\Missler\V621\`).
2. Wynik `discover_topsolid_com.py --install-dir C:\Missler\V621 --attach` (JSON) — uruchomiony na stacji z TopSolid 6.21 (TopSolid uruchomiony, dowolny pusty dokument).
3. 3–5 **kopii** plików `.top` o rosnącej złożoności: (a) pojedyncza płyta z okleiną, (b) korpus szafki z okuciami i wierceniami, (c) projekt z parametrami/sterowaniem, ewentualnie (d) dokument z operacjami WoodCam. Najlepiej bez danych poufnych klientów.
4. Dla tych samych plików — eksporty referencyjne z TopSolid: lista elementów/debit (Excel/CSV/XML), nomenklatura, STEP, ewentualnie program CNC (MPR/CIX/inne) + zrzut ekranu drzewa/właściwości jednej płyty (wymiary, materiał, okleiny). To jest „wzorzec prawdy” do testów.
5. Raporty `probe_top_file.py` dla tych kopii (lub same kopie).
6. Informacje: wersja Windows i bitowość TopSolid (32/64), posiadane moduły (Wood, WoodCam, TopLip, PDM), czy jest licencja TopSolid 7, jak uruchamiany jest TopSolid (skrót z kodami modułów / `top.cod`), jakie maszyny CNC i formaty wyjściowe, jaki docelowy format danych (JSON, Excel, ERP) i jakie pola są kluczowe.
7. Potwierdzenie, że analiza plików `.top` (RE) nie narusza Waszej umowy licencyjnej z TopSolid.

## 5. Aktualizacja: analiza prawdziwej paczki z TopSolid 6.21 (projekt testowy, wersja 620248)

Bezpośredni odczyt `.top` jest **znacznie bardziej wykonalny**, niż zakładano:

- Kontener: `TOPCOMPRESS_V1.0` + bloki `[u32 rozmiar_po][u32 rozmiar_przed][zlib]` (bloki po 128 KiB) — w pełni dekompresowalny (`scripts/top_extract.py`).
- Teksty: UTF-16LE z prefiksem długości (u32).
- Na początku dokumentu złożenia znajduje się **tabela części** (22 kolumny: OBJECT_TYPE, TEMPLATE_PATH, COMPO_*, NB_OCCURRENCES, DESIGNATION, REFERENCE, MATTER, COATING, SUPPLIER…) — daje od razu listę okuć z ilościami oraz listę formatek (kod, ilość, materiał). Odczyt zweryfikowany na wszystkich plikach paczki.
- Właściwości TopSolid'Wood (`$enclosing_XY_surface`, `$sawing-up_property`, `$nesting_info_property`) zawierają prostopadłościan obejmujący formatki (min/max X/Y/Z w metrach) — np. 3100 × 450 × 18 mm. Do zrobienia: stabilne powiązanie bryły z oznaczeniem formatki.
- Parametry (`D_PARAM*`): nazwa systemowa, `$designation`, wartość double w metrach.
- Okleiny: właściwości krawędzi (`ZWOO_EDGE_ASSOC`) — do zbadania.
- Rysunek `.dft` używa tego samego kontenera; zawiera teksty tabeli (OZNACZENIE/NUMER/NAZWA/ILOŚĆ), opisy i wymiary.
