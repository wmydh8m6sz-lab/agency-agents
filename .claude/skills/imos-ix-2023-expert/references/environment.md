# Środowisko klienta – imos iX 2023

> Wypełnić na podstawie `imos-inventory.json`. Każdy wpis oznaczyć [P] (potwierdzone) i datą.
> Do czasu wypełnienia traktować wszystkie wartości jako NIEZNANE.

| Pozycja | Wartość | Źródło / data |
|---|---|---|
| Edycja CAD (AC / OEM) | ? | |
| AutoCAD (release, product key) | ? (AC wymaga 2024 / R24.3) | |
| Build imos | ? | |
| `IMOS` (katalog roboczy) | ? | |
| `IMORDERPATH` | ? | |
| `CONFIG` | ? | |
| SQL Server / instancja / baza | ? | |
| Integration Server (host, usługa, iBoty) | ? | |
| Sales Import Manager | ? | |
| iX Organizer / Production Manager | ? | |
| iXCAM – postprocesory / maszyny | ? | |
| Optymalizacja cięcia / Formatyzacja 5 | ? | |
| Komendy .NET imos (`[CommandMethod]`) | ? | |
| Komendy LISP / makra CUIX | ? | |
| Lokalna dokumentacja (CHM/PDF) | ? | |
| Schematy XSD | ? | |

## Mapa tabel SQL (wypełnić po analizie kopii)
| Tabela | Znaczenie | Klucz | Zweryfikowano |
|---|---|---|---|
| dbo.IMORDFOLDER | drzewo zleceń [3P] | DIR_ID | |
| dbo.PROADMIN | dane zlecenia [3P] | PRODUCTIONID | |

## Formaty plików (wypełnić)
| Plik | Lokalizacja | Root XML / nagłówki | Parser |
|---|---|---|---|
