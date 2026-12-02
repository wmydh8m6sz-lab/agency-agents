# Polityka bezpieczeństwa – imos-ix-2023-expert

## Faza 1 (read-only) – co jest dozwolone
- Odczyt plików z folderów wskazanych w `IMOS_FILES_ROOTS` (najlepiej **kopie** zleceń).
- `SELECT` przez `mssql-readonly-mcp` na snapshot/kopii bazy, login bez ról, GRANT per tabela.
- Uruchomienie przez użytkownika skryptu `Invoke-ImosInventory.ps1` (pisze tylko raport).
- Tworzenie **nowych** plików raportów w folderze wyjściowym poza katalogami imos.

## Zakazane (do odwołania na piśmie)
- INSERT/UPDATE/DELETE/DDL/EXEC w jakiejkolwiek bazie imos, także „tylko poprawka nazwy”.
- Zapis, przenoszenie, zmiana nazwy plików w `IMORDERPATH`, `CONFIG`, bibliotekach, katalogach.
- Edycja `IMOS.INI`, rejestru, profili AutoCAD, postprocesorów, workflowów iXCAM, iBotów.
- Wysyłanie plików na maszyny CNC / piły / okleiniarki.
- Uruchamianie poleceń imos/AutoCAD na stacji produkcyjnej (COM, LISP, IPC, SendCommand).
- Instalacja komponentów (MCP, pluginy, sterowniki) bez zatwierdzonego planu.

## Plan instalacji – wymagane pola
1. Komponent, wersja, źródło (URL + commit/tag), licencja, hash SHA-256.
2. Gdzie (stacja/serwer), jakie uprawnienia, jakie połączenia sieciowe.
3. Konfiguracja tylko do odczytu i jak to zweryfikowano.
4. Wpływ na imos/AutoCAD (ładowane DLL? autoload?), plan wycofania.
5. Zgoda: imię osoby zatwierdzającej + data.

## Przegląd komponentów zewnętrznych (wynik analizy)
| Komponent | Licencja | Werdykt |
|---|---|---|
| ezdxf 1.4.x | MIT | OK – czysty Python, tylko do odczytu w naszym użyciu |
| mssql-readonly-mcp v0.1.x | MIT | OK warunkowo – wczesna wersja; przypiąć release + hash; Windows auth nietestowane u autora; 1 baza na proces |
| bimwright/dwg-mcp v2.5.x | Apache-2.0 | Tylko jako wzorzec kodu do fazy 3; NIE instalować w całości – `dwg_send_code` (eval C#) domyślnie włączony i bez izolacji na net48 |
| andagni/autocad-mcp | GPL-3.0 | Nie używać – brak obsługi OEM, nie ładuje imos, licencja copyleft |

## Checklist przed każdym zapytaniem SQL
- [ ] baza = kopia/snapshot? (`SELECT DB_NAME()`)
- [ ] pojedynczy SELECT, z `TOP`/limitem
- [ ] bez danych osobowych, jeśli nie są potrzebne (adresy klientów)

## Checklist przed fazą zapisu (3–4)
- [ ] środowisko TEST z kopią bazy i zleceń
- [ ] dry-run + diff pokazany użytkownikowi
- [ ] log audytowy (kto, co, kiedy, hash wejścia/wyjścia)
- [ ] możliwość wycofania (backup / wersja zlecenia)
