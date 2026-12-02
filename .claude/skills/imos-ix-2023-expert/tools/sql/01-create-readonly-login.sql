/* ============================================================================
   imos iX 2023 - READ-ONLY SQL login for AI / MCP analysis
   ----------------------------------------------------------------------------
   RUN BY: your DBA / IT administrator (NOT by Claude). Review before running.
   WHERE : preferably on a RESTORED COPY or a DATABASE SNAPSHOT of the imos
           database - never point an AI tool at the live production DB first.

   Compatible with oguzhanpisgin/mssql-readonly-mcp, which REFUSES logins that
   are members of db_datareader or hold SELECT on the whole database. Therefore
   SELECT is granted per table/view (script 02 generates the GRANT list).
   ============================================================================ */

-- 0) Parameters -------------------------------------------------------------
--    Replace <IMOS_DB> with your imos database name (e.g. imos_XYZ or its copy)
--    Replace the password with a long random one and keep it in a secret store.
:setvar IMOS_DB   "imos_COPY"
:setvar LOGIN     "imos_ai_ro"

-- 1) Optional but recommended: work on a snapshot (point-in-time, read-only).
--    Find logical file names first:  SELECT name, physical_name FROM sys.master_files WHERE database_id = DB_ID('<live db>');
-- CREATE DATABASE [imos_COPY] ON (NAME = '<logical data file>', FILENAME = 'D:\SQLSnap\imos_COPY.ss') AS SNAPSHOT OF [<live db>];

-- 2) Login (SQL auth - imos requires mixed mode anyway). For Windows auth use
--    CREATE LOGIN [DOMAIN\svc-imos-ai] FROM WINDOWS;
USE [master];
IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = '$(LOGIN)')
    CREATE LOGIN [$(LOGIN)] WITH PASSWORD = N'<<CHANGE-ME-LONG-RANDOM>>',
        DEFAULT_DATABASE = [$(IMOS_DB)], CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;
-- No server roles. Explicitly deny what is never needed:
DENY VIEW ANY DATABASE TO [$(LOGIN)];   -- hides other databases in sys.databases
GO

-- 3) Database user without any role membership
USE [$(IMOS_DB)];
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = '$(LOGIN)')
    CREATE USER [$(LOGIN)] FOR LOGIN [$(LOGIN)] WITH DEFAULT_SCHEMA = [dbo];
DENY EXECUTE              TO [$(LOGIN)];
DENY INSERT, UPDATE, DELETE, ALTER, REFERENCES TO [$(LOGIN)];
DENY CREATE TABLE, CREATE VIEW, CREATE PROCEDURE, CREATE FUNCTION, CREATE SCHEMA TO [$(LOGIN)];
-- Do NOT deny VIEW DEFINITION: schema discovery (describe_table) needs catalog metadata.
GO

-- 4) Then run 02-generate-grants.sql, REVIEW its output and execute it.

-- 5) Verification (should return only SELECT grants on listed objects + the DENYs):
SELECT pr.name AS principal, pe.state_desc, pe.permission_name,
       OBJECT_SCHEMA_NAME(pe.major_id) AS sch, OBJECT_NAME(pe.major_id) AS obj
FROM sys.database_permissions pe
JOIN sys.database_principals pr ON pr.principal_id = pe.grantee_principal_id
WHERE pr.name = '$(LOGIN)'
ORDER BY pe.state_desc, pe.permission_name, obj;

SELECT r.name AS role_name FROM sys.database_role_members m
JOIN sys.database_principals r ON r.principal_id = m.role_principal_id
JOIN sys.database_principals u ON u.principal_id = m.member_principal_id
WHERE u.name = '$(LOGIN)';   -- must return 0 rows
