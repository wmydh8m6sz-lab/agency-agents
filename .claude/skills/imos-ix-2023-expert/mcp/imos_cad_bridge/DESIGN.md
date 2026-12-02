# imos-cad-bridge – projekt (faza 3, NIE wdrożony)

## Warunek wstępny
- Edycja **iX CAD AC 2023** na pełnym AutoCAD 2024 (R24.3). W OEM NETLOAD/COM/LISP
  najpewniej niedostępne → wtedy most CAD odpada, zostają pliki + SQL + Integration Server.
- Środowisko TEST, zgoda na instalację pluginu.

## Architektura (wzorzec: bimwright/dwg-mcp, Apache-2.0)
```
Claude ──stdio──► imos-cad-mcp (proces zewn., .NET 8 lub Python)
                      │ NDJSON, 127.0.0.1:<losowy port>, token z pliku discovery
                      ▼
            ImosBridge.dll (.NET Framework 4.8, NETLOAD / bundle ApplicationPlugins)
              ├─ MainThreadExecutor (Application.Idle) + Document.LockDocument
              ├─ Handlers READ: drawing_info, list_entities(filter), entity_xdata,
              │                 imos_part_info(handle)*, list_layers, list_blocks, extents
              ├─ Handlers CMD (faza 4, whitelist): imosopendwg, imosqsave, eksport DXF/PDF
              └─ Brak: eval C#, LISP, SendStringToExecute z dowolnym tekstem
```
\* `imos_part_info` – odczyt XDATA/Extension Dictionary encji imos; klucze ustalimy po
inwentaryzacji `-DeepDotNet` (namespace’y i typy imos) i analizie przykładowego DWG.

## Zasady
- Tryb `--read-only` domyślnie; handlery zapisu kompilowane tylko w buildzie „write”.
- Każda komenda z allowlisty ma typowane argumenty, walidację ścieżek (tylko kopie zleceń),
  timeout, log audytowy.
- Brak bindowania poza loopback. Token per sesja AutoCAD.
- Plugin nie ładuje się automatycznie na stacjach produkcyjnych (ręczny NETLOAD na TEST).

## Kroki
1. Inwentaryzacja potwierdza AC + listę assembly imos i `[CommandMethod]`.
2. Prototyp read-only na TEST: `drawing_info`, `list_entities`, `entity_xdata`.
3. Mapowanie obiektów imos (custom entities/XDATA) na model Part/Article.
4. Dopiero potem: whitelisted komendy (otwarcie/zapis kopii zlecenia, eksport).
