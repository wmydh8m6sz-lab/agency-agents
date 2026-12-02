# imos iX 2023 – wiedza domenowa

Oznaczenia: **[D]** dokumentacja imos3d.com, **[3P]** publiczny kod/źródła zewnętrzne,
**[H]** hipoteza, **[P]** potwierdzone u klienta (uzupełniać).

## Słownik PL / DE / EN

| PL | DE | EN (imos) | Uwagi |
|---|---|---|---|
| zlecenie | Auftrag | Order / imorder | folder `<IMORDERPATH>\<nazwa>` + DWG |
| zlecenie referencyjne | Referenzauftrag | reference order | TYPE 673 [3P] |
| artykuł (mebel, szafka) | Artikel | Article | parametryczny, z katalogu/biblioteki |
| zespół | Baugruppe | Assembly | |
| element / formatka / część | Teil | Part | L×W×T, materiał, okleiny, słoje |
| element wieloczęściowy | Element | Element | Element Manager |
| zasada konstrukcyjna | Konstruktionsprinzip | Construction principle | reguły połączeń, luzów, cofnięć |
| podział liniowy | Linearteilung | Linear division | strefy, C-konstrukcje |
| materiał / płyta | Material / Platte | Material | powierzchnie, okleiny, folie |
| okleina / obrzeże | Kante | Edge / Profile | 4 krawędzie, grubość, naddatek |
| okucie | Beschlag | Fitting / Hardware | BOM + wiercenia |
| łącznik | Verbinder | Connector | parametryczny, przenosi wiercenia/frezy do sąsiadów |
| obróbka | Bearbeitung | Machining | wiercenie, frezowanie, nut |
| cokół | Sockel | Plinth | |
| podcięcie | Ausklinkung / Unterschnitt | Notch / cut-out | |
| słoje | Maserung | Grain orientation | |
| lista cięcia | Zuschnittliste | Cutting list | |
| program CNC | NC-Programm | NC program (iXCAM) | MPR, CIX, … |
| partia produkcyjna | Produktionsauftrag | Production order | Production Manager |

## Moduły
- **iX CAD / iX CAD AC** [D] – projektowanie w AutoCAD: Article Designer, Object/Part
  Designer, Element Manager, biblioteki, katalogi, łączniki, Connection Scan,
  rysunki (rzuty, przekroje, rysunki części – aktualizowane po zmianie), raporty, IFC/VRML/2D DXF.
- **iX Organizer** [D] – Order Manager (projekty, zlecenia, kalkulacja, oferty),
  Production Manager (opcja), Output batches (listy, rysunki, CAM, kody kreskowe,
  transfer danych), dane podstawowe i katalogi (DCO), import/eksport artykułów XML.
- **iXCAM** [D] – generowanie NC przez workflowy; postprocesory: WOODWOP, WOODWOP8, MPRXE,
  BIESSEWORKS/BSOLID, MAESTRO, NCHOPS, IMAWOP, IMA Quicktool, CAMCENTER, GCODE, IPP,
  EMMEGI, 2DDXF, IXNESTING, GENERIC, REPORT, IXREPORT.
- **Integration Server** [D] – usługa tła, iBoty łączone w konektory; SQL/XML/CSV;
  synchronizacja nagłówków zleceń z ERP; podział na zlecenia produkcyjne; batch outputów
  (nocą); importy z iX NET, PlanLink i **SIM** (kompletne zlecenie z pliku XML);
  wiele klientów + failover; konfiguracja i stan w SQL; bez AutoCAD.
- **Sales Import Manager (SIM)** [D/H] – import zleceń z XML; schemat niepubliczny →
  potrzebny przykładowy plik/konfiguracja klienta.
- **Optymalizacja cięcia** [D] – brak wbudowanej; interfejs do Schnitt Profi(t), ARDIS,
  HPO, OptiPlanning, Ottimo, HOMAG intelliDivide (iX Connect). Formatyzacja 5 → [H]
  lista cięcia CSV z output batch + konwerter.

## Instalacja i dane
- `C:\Program Files\imos AG\iX CAD 2023\BIN\` – binaria, `BIN\MSG\imos.msg` [3P]
- `HKLM\SOFTWARE\imos AG\IMOSACT\16\Install` – `ACADPATH`, `ACADPARAM`, `ACADWORKDIR`,
  `IMOS`, `IMORDERPATH`, `CONFIG` (`IMOS.dwt`) [3P]; wspólny `IMOS.INI` na dysku sieciowym.
- Nowe zlecenie = kopia `CONFIG\IMOS.dwt` → `<zlecenie>.dwg` (Organizer) [3P].
- Instalator `iXInstallmanager.exe`; komponenty iX Data, iX CAD AC, iX CAD, IS; silent `/s /f1` [D].
- Klienci CAD potrzebują zmapowanego dysku do katalogu roboczego serwera [D].

## SQL (zweryfikować na kopii!)
- Jedna baza na lokalizację, nazwa nadana przez klienta, ~544 tabel, brak PK/FK [3P].
- `dbo.IMORDFOLDER(DIR_ID, NAME, TYPE, PARENT_ID)` – drzewo; TYPE: 173 zlecenie,
  673 zlecenie referencyjne, 999987 w produkcji, 1000001 folder, 1000032 root „Order” (DIR_ID 120) [3P].
- `dbo.PROADMIN` – dane zlecenia, `PRODUCTIONID = DIR_ID` [3P].
- `dbo.CMSINCIDENTADRESS` (adres klienta – dane osobowe!), `dbo.FAVORITES`, `dbo.DATACHANGELOG` [3P].

Przykład (tylko na kopii, tylko SELECT):
```sql
SELECT f.DIR_ID, f.NAME, f.TYPE, parent.NAME AS PARENT_NAME
FROM dbo.IMORDFOLDER f
LEFT JOIN dbo.IMORDFOLDER parent ON parent.DIR_ID = f.PARENT_ID
WHERE f.TYPE IN (173, 999987) AND f.NAME LIKE N'2026-%'
ORDER BY f.NAME;
```

## Eksport produkcyjny (JSON/XML) [3P]
Hierarchia `#Typ`: 0 Order, 1 Article, 2 Assembly, 3 Part, 4 Material, 7 Edge, 8 Hardware,
9 Program, 10 Element. Pola części: Barcode, CuttingLength/Width/Thickness,
GrainOrientation, CncFlag, NcBarcode1–3, ProductionRoute.

## Komendy CAD [3P – zweryfikować w inwentaryzacji]
`imosopendwg "<ścieżka>"`, `imossave`, `imosqsave` (cichy zapis),
`IMOSENVMODIF DISABLE_LOAD_WARNING 1`. IPC Organizer↔CAD: pamięć współdzielona
`IMOS_MMF_IPC_SERVER`, komunikat `<IMOS_COMMAND><cmd>` (UTF-16), serwer w `imosr25.arx`
(nazwa dla iX 2025), klient `imosLibrary.dll`. **Nie używać** bez fazy 3/4 i środowiska TEST.

## Reguły technologiczne – typowe wartości do weryfikacji z zakładem
- Puszka zawiasu Ø35, głęb. ~11–13 mm, odległość krawędzi puszki od krawędzi frontu 3–6 mm.
- System-32: otwory Ø5, raster 32 mm, oś 37 mm od przedniej krawędzi.
- Kołek Ø8×30/35; konfirmat Ø5/Ø7; minimalna formatka dla piły/okleiniarki – z parku maszyn.
- Plecy HDF 3 mm we wpust lub nakładane; cokół – wysokość standardowa zakładu.
