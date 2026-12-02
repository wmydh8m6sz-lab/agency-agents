# Serwery MCP dla imos iX 2023 (faza 1 – tylko odczyt)

## 1. imos-files (ten katalog)
Python ≥ 3.11. Analiza plików: DXF (formatki, wiercenia, kolizje AABB, XDATA), XML
(struktura, rekordy), CSV/XLSX (listy części, porównanie z Auftrag, reguły), NC (.mpr/.cix).
Żadne narzędzie nie zapisuje plików; dostęp tylko do folderów z `IMOS_FILES_ROOTS`.

**Instalacja (po zatwierdzeniu planu)** – na stacji analitycznej, NIE na serwerze produkcyjnym:
```powershell
py -3.12 -m venv C:\ai\imos-files-venv
C:\ai\imos-files-venv\Scripts\pip install -r requirements.txt
```
Testy (bez imos): `C:\ai\imos-files-venv\Scripts\python -m pytest tests`

## 2. mssql-readonly (zewnętrzny: oguzhanpisgin/mssql-readonly-mcp, MIT)
Pobrać **przypięty** release win-x64, sprawdzić SHA-256, uruchomić z loginem z
`tools/sql/01-create-readonly-login.sql` (GRANT per tabela, bez db_datareader – inaczej
serwer odmówi startu). Jeden proces = jedna baza.

## 3. Konfiguracja Claude Code (`.mcp.json` w katalogu projektu analitycznego)
```json
{
  "mcpServers": {
    "imos-files": {
      "command": "C:\\ai\\imos-files-venv\\Scripts\\python.exe",
      "args": ["-m", "imos_files.server"],
      "cwd": "C:\\ai\\imos-ix-2023-expert\\mcp",
      "env": { "IMOS_FILES_ROOTS": "D:\\imos-copy\\imorder;D:\\imos-copy\\exports" }
    },
    "imos-sql-ro": {
      "command": "C:\\ai\\mssql-readonly-mcp\\MssqlReadOnlyMcp.exe",
      "env": {
        "MSSQL_CONNECTION_STRING": "Server=SRV-SQL\\IMOS;Database=imos_COPY;User ID=imos_ai_ro;Password=${IMOS_AI_RO_PASSWORD};Encrypt=True;TrustServerCertificate=True;ApplicationIntent=ReadOnly",
        "MSSQL_MCP_AUDIT_LOG": "C:\\ai\\logs\\imos-sql-audit.jsonl",
        "MSSQL_MCP_MAX_ROWS": "500"
      }
    }
  }
}
```
Hasło trzymaj w zmiennej środowiskowej/menedżerze sekretów, nie w pliku.
Nazwa pliku exe – zgodnie z pobranym releasem (sprawdzić w archiwum).

## 4. imos-cad-bridge (faza 3)
Projekt: `imos_cad_bridge/DESIGN.md`. Nie wdrożony.
