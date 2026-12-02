/* ============================================================================
   Generates (PRINTS, does not execute) per-table GRANT SELECT statements for
   the read-only AI login. Review the output, remove sensitive tables
   (users, passwords, prices if not needed, licence data) and run it.
   ============================================================================ */
:setvar IMOS_DB "imos_COPY"
:setvar LOGIN   "imos_ai_ro"
USE [$(IMOS_DB)];
SET NOCOUNT ON;

SELECT 'GRANT SELECT ON ' + QUOTENAME(s.name) + '.' + QUOTENAME(o.name) + ' TO [$(LOGIN)];' AS stmt,
       o.type_desc, SUM(p.rows) AS approx_rows
FROM sys.objects o
JOIN sys.schemas s ON s.schema_id = o.schema_id
LEFT JOIN sys.partitions p ON p.object_id = o.object_id AND p.index_id IN (0, 1)
WHERE o.type IN ('U', 'V')
  AND o.is_ms_shipped = 0
  -- exclude obviously sensitive objects; extend this list after review
  AND o.name NOT LIKE '%PASSW%'
  AND o.name NOT LIKE '%LICEN%'
  AND o.name NOT LIKE '%USER%'
GROUP BY s.name, o.name, o.type_desc
ORDER BY s.name, o.name;
