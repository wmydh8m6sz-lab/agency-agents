<#
.SYNOPSIS
    READ-ONLY inventory of an imos iX 2023 workstation / server.

.DESCRIPTION
    Collects everything needed to plan an integration with imos iX 2023:
      * edition (AutoCAD "AC" vs AutoCAD OEM) and AutoCAD release / product keys
      * imos installation folders, versions, DLL/EXE/ARX list, .NET assemblies
      * AutoCAD commands defined by imos (.NET [CommandMethod] + LISP defun c:*)
      * scripts, menus, XSD/XML schemas, help/documentation files
      * modules: Integration Server, Sales Import Manager, iX Organizer, NC/CNC
      * Windows services, scheduled tasks, licensing (CodeMeter / FlexNet) - presence only
      * SQL Server instances, ODBC DSNs, connection strings (PASSWORDS REDACTED)
      * optional: SQL metadata (database list, tables, row counts) - catalog views only

    The script NEVER writes to the registry, imos folders, databases or machine
    configuration. The only thing it writes is the report folder (-OutDir).
    Runs on Windows PowerShell 5.1 (default on Windows 10/11 / Server 2016+).

.PARAMETER OutDir
    Folder for the report. Default: Desktop\imos-inventory-<timestamp>

.PARAMETER ScanRoots
    Extra folders to scan (e.g. D:\imos, \\server\imos$). Network shares are OK.

.PARAMETER DeepDotNet
    Inspect .NET assemblies in reflection-only mode to list namespaces, public
    types and AutoCAD [CommandMethod] commands. Read-only, but loads assembly
    metadata into this PowerShell process (no imos code is executed).

.PARAMETER SqlServer
    Optional SQL Server instance (e.g. "SRV-SQL\IMOS"). When given, the script
    connects with Windows authentication and ApplicationIntent=ReadOnly and reads
    ONLY catalog views (sys.databases, sys.tables, sys.columns, sys.partitions).

.PARAMETER SqlDatabaseFilter
    Wildcard of database names to describe in detail. Default: *imos*

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Invoke-ImosInventory.ps1 -DeepDotNet
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Invoke-ImosInventory.ps1 -DeepDotNet -SqlServer "SRV-SQL\IMOS"
#>
[CmdletBinding()]
param(
    [string]   $OutDir = (Join-Path ([Environment]::GetFolderPath('Desktop')) ("imos-inventory-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))),
    [string[]] $ScanRoots = @(),
    [switch]   $DeepDotNet,
    [string]   $SqlServer,
    [string]   $SqlDatabaseFilter = '*imos*',
    [int]      $MaxFilesPerRoot = 20000
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
$log = Join-Path $OutDir 'inventory.log'
function Write-Log([string]$m) { $line = "{0:HH:mm:ss} {1}" -f (Get-Date), $m; Write-Host $line; Add-Content -Path $log -Value $line }

# --- helpers -----------------------------------------------------------------
$SecretPattern = '(?i)((password|pwd|passwort|haslo|hasło|secret|token|apikey|api_key)\s*[=:]\s*)("[^"]*"|''[^'']*''|[^;\s<"]+)'
function Hide-Secrets([string]$s) { if ($null -eq $s) { return $s }; return [regex]::Replace($s, $SecretPattern, '$1***REDACTED***') }

function Get-RegValues($path) {
    try {
        $item = Get-ItemProperty -Path $path -ErrorAction Stop
        $h = [ordered]@{ _path = $path }
        foreach ($p in $item.PSObject.Properties) {
            if ($p.Name -like 'PS*') { continue }
            $h[$p.Name] = Hide-Secrets ([string]$p.Value)
        }
        return $h
    } catch { return $null }
}

function Get-RegTree($root, [int]$depth = 3) {
    $out = @()
    if (-not (Test-Path $root)) { return $out }
    $v = Get-RegValues $root; if ($v) { $out += $v }
    if ($depth -le 0) { return $out }
    foreach ($k in (Get-ChildItem -Path $root -ErrorAction SilentlyContinue)) {
        $out += Get-RegTree $k.PSPath ($depth - 1)
    }
    return $out
}

$result = [ordered]@{
    meta = [ordered]@{
        script = 'Invoke-ImosInventory.ps1'; version = '1.0.0'; mode = 'READ-ONLY'
        computer = $env:COMPUTERNAME; user = $env:USERNAME; date = (Get-Date).ToString('s')
        os = (Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue | Select-Object Caption, Version, OSArchitecture)
        psVersion = $PSVersionTable.PSVersion.ToString()
        dotNetFramework = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -ErrorAction SilentlyContinue).Release
    }
}

# --- 1. installed software (uninstall keys) ---------------------------------
Write-Log 'Installed software (imos / Autodesk / SQL / licensing)...'
$uninstallRoots = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall')
$swPattern = '(?i)imos|hettich|autocad|autodesk|objectarx|realdwg|codemeter|wibu|flexnet|sql server|odbc driver|ole db|\.net|woodwop|homag|biesse|scm|ardis|cutrite|ncc|integration|organizer|formatyzac'
$software = foreach ($r in $uninstallRoots) {
    Get-ChildItem $r -ErrorAction SilentlyContinue | ForEach-Object {
        $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
        if ($p -and $p.PSObject.Properties['DisplayName'] -and ($p.DisplayName -match $swPattern -or ($p.PSObject.Properties['Publisher'] -and $p.Publisher -match $swPattern))) {
            [ordered]@{
                name = $p.DisplayName
                version = $(if ($p.PSObject.Properties['DisplayVersion']) { $p.DisplayVersion })
                publisher = $(if ($p.PSObject.Properties['Publisher']) { $p.Publisher })
                installLocation = $(if ($p.PSObject.Properties['InstallLocation']) { $p.InstallLocation })
                installDate = $(if ($p.PSObject.Properties['InstallDate']) { $p.InstallDate })
            }
        }
    }
}
$result.installedSoftware = @($software | Sort-Object { $_.name })

# --- 2. imos + Autodesk registry ---------------------------------------------
Write-Log 'Registry: imos and Autodesk keys...'
$imosRegRoots = @('HKLM:\SOFTWARE\imos AG','HKLM:\SOFTWARE\WOW6432Node\imos AG','HKCU:\SOFTWARE\imos AG',
                  'HKLM:\SOFTWARE\imos','HKCU:\SOFTWARE\imos','HKLM:\SOFTWARE\Hettich','HKCU:\SOFTWARE\Hettich')
$result.imosRegistry = @(foreach ($r in $imosRegRoots) { Get-RegTree $r 4 })
# Known install key (public 3rd-party evidence): HKLM\SOFTWARE\imos AG\IMOSACT\<16=iX2023|17=iX2025>\Install
$result.imosInstallKeys = @(foreach ($base in 'HKLM:\SOFTWARE\imos AG\IMOSACT','HKLM:\SOFTWARE\WOW6432Node\imos AG\IMOSACT') {
    foreach ($ver in Get-ChildItem $base -ErrorAction SilentlyContinue) {
        $v = Get-RegValues (Join-Path $ver.PSPath 'Install')
        if ($v) { [ordered]@{ version = $ver.PSChildName; ACADPATH = $v['ACADPATH']; ACADPARAM = $v['ACADPARAM']; ACADWORKDIR = $v['ACADWORKDIR']; IMOS = $v['IMOS']; IMORDERPATH = $v['IMORDERPATH']; CONFIG = $v['CONFIG']; all = $v } }
    }
})

# AutoCAD product keys -> AC vs OEM detection
$acadProducts = @()
foreach ($hive in 'HKLM:','HKCU:') {
    $base = "$hive\SOFTWARE\Autodesk\AutoCAD"
    if (-not (Test-Path $base)) { continue }
    foreach ($rel in Get-ChildItem $base -ErrorAction SilentlyContinue) {
        foreach ($prod in Get-ChildItem $rel.PSPath -ErrorAction SilentlyContinue) {
            $v = Get-RegValues $prod.PSPath
            if (-not $v) { continue }
            $acadProducts += [ordered]@{
                hive = $hive; release = $rel.PSChildName; productKey = $prod.PSChildName
                productName = $v['ProductName']; acadLocation = $v['AcadLocation']; language = $v['Language']
                sku = $v['SKU']; productId = $v['ProductId']; oemHint = (($v['ProductName'] + ' ' + $prod.PSChildName + ' ' + $v['AcadLocation']) -match '(?i)oem|imos')
            }
        }
    }
}
$result.autocadProducts = $acadProducts

# AutoCAD profile settings that matter for automation (only HKCU, only selected values)
$profiles = @()
foreach ($p in $acadProducts | Where-Object { $_.hive -eq 'HKCU:' }) {
    $profRoot = "HKCU:\SOFTWARE\Autodesk\AutoCAD\$($p.release)\$($p.productKey)\Profiles"
    foreach ($pr in Get-ChildItem $profRoot -ErrorAction SilentlyContinue) {
        $g = Get-RegValues (Join-Path $pr.PSPath 'General')
        if ($g) {
            $profiles += [ordered]@{ release = $p.release; productKey = $p.productKey; profile = $pr.PSChildName
                ACAD = $g['ACAD']; TRUSTEDPATHS = $g['TRUSTEDPATHS']; SECURELOAD = $g['SECURELOAD']; LEGACYCODESEARCH = $g['LEGACYCODESEARCH']
                MenuFile = $g['MenuFile']; StartupSuite = $null }
        }
    }
}
$result.autocadProfiles = $profiles

# --- 3. folders to scan -------------------------------------------------------
Write-Log 'Locating imos folders...'
$roots = New-Object System.Collections.Generic.List[string]
foreach ($s in $ScanRoots) { if (Test-Path $s) { $roots.Add($s) } }
foreach ($sw in $result.installedSoftware) { if ($sw.installLocation -and (Test-Path $sw.installLocation) -and $sw.name -match '(?i)imos|integration|organizer') { $roots.Add($sw.installLocation) } }
foreach ($r in $result.imosRegistry) { foreach ($k in $r.Keys) { $val = [string]$r[$k]; if ($val -match '^[A-Za-z]:\\|^\\\\' -and $val.Length -lt 260) { $dir = $val; if (Test-Path $dir -PathType Leaf) { $dir = Split-Path $dir }; if ((Test-Path $dir -PathType Container) -and ($dir -match '(?i)imos')) { $roots.Add($dir) } } } }
$candidateParents = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramData, $env:PUBLIC, $env:APPDATA, $env:LOCALAPPDATA) +
    (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Where-Object { $_.Root -match '^[A-Z]:\\$' } | ForEach-Object { $_.Root })
foreach ($parent in $candidateParents | Where-Object { $_ -and (Test-Path $_) }) {
    Get-ChildItem -Path $parent -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '(?i)imos|hettich|ncc|integration.?server|organizer' } | ForEach-Object { $roots.Add($_.FullName) }
}
# Autodesk autoloader bundles (imos may register itself here)
foreach ($b in @("$env:ProgramData\Autodesk\ApplicationPlugins", "$env:APPDATA\Autodesk\ApplicationPlugins", "${env:ProgramFiles}\Autodesk\ApplicationPlugins")) {
    if (Test-Path $b) { $roots.Add($b) }
}
$roots = @($roots | ForEach-Object { $_.TrimEnd('\') } | Sort-Object -Unique)
# drop roots nested inside other roots
$roots = @($roots | Where-Object { $r = $_; -not ($roots | Where-Object { $_ -ne $r -and $r.StartsWith($_ + '\', 'OrdinalIgnoreCase') }) })
$result.scanRoots = $roots

# --- 4. file inventory --------------------------------------------------------
Write-Log ("Scanning {0} root(s)..." -f $roots.Count)
$interesting = '(?i)\.(dll|exe|arx|dbx|crx|lsp|fas|vlx|mnl|scr|cuix|cui|mnu|dcl|ini|config|xml|xsd|xslt?|json|chm|pdf|htm|html|txt|sql|bat|cmd|ps1|vbs|js|py|cs|dwt|dxf|fxf|mpr|cix|bpp|xxl|nc|pgm|tpl|lic)$'
$files = New-Object System.Collections.Generic.List[object]
foreach ($root in $roots) {
    $n = 0
    Get-ChildItem -Path $root -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match $interesting } | ForEach-Object {
        if ($n -ge $MaxFilesPerRoot) { return }
        $n++
        $f = $_
        $entry = [ordered]@{ path = $f.FullName; ext = $f.Extension.ToLower(); size = $f.Length; modified = $f.LastWriteTime.ToString('s') }
        if ($f.Extension -match '(?i)^\.(dll|exe|arx|dbx|crx)$') {
            $vi = $f.VersionInfo
            $entry.fileVersion = $vi.FileVersion; $entry.productVersion = $vi.ProductVersion
            $entry.company = $vi.CompanyName; $entry.product = $vi.ProductName; $entry.description = $vi.FileDescription
            try { $an = [System.Reflection.AssemblyName]::GetAssemblyName($f.FullName); $entry.dotnet = $true; $entry.assembly = $an.FullName } catch { $entry.dotnet = $false }
        }
        $files.Add($entry)
    }
    Write-Log ("  {0}: {1} files" -f $root, $n)
}
$result.files = $files
$result.fileStats = @($files | Group-Object { $_.ext } | Sort-Object Count -Descending | ForEach-Object { [ordered]@{ ext = $_.Name; count = $_.Count } })

# --- 5. commands: LISP defun c:*, scripts, CUIX macros -------------------------
Write-Log 'Extracting LISP command names...'
$lispCmds = @()
foreach ($f in $files | Where-Object { $_.ext -in '.lsp','.mnl' }) {
    try {
        $txt = Get-Content -LiteralPath $f.path -Raw -ErrorAction Stop
        foreach ($m in [regex]::Matches($txt, '(?i)\(defun\s+c:([A-Za-z0-9_\-\$]+)')) { $lispCmds += [ordered]@{ command = $m.Groups[1].Value; file = $f.path } }
    } catch {}
}
$result.lispCommands = $lispCmds

Write-Log 'Reading CUIX command macros (zip, read-only)...'
$cuixMacros = @()
try { Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction Stop } catch {}
foreach ($f in $files | Where-Object { $_.ext -eq '.cuix' }) {
    try {
        $zip = [System.IO.Compression.ZipFile]::OpenRead($f.path)
        foreach ($e in $zip.Entries | Where-Object { $_.FullName -match '(?i)\.cui$|MenuGroup.*\.xml$' }) {
            $sr = New-Object System.IO.StreamReader($e.Open()); $xml = $sr.ReadToEnd(); $sr.Close()
            foreach ($m in [regex]::Matches($xml, '(?is)<MenuMacro[^>]*>.*?<Name[^>]*>(?<n>.*?)</Name>.*?<Command>(?<c>.*?)</Command>')) {
                $cuixMacros += [ordered]@{ file = $f.path; name = $m.Groups['n'].Value; macro = [System.Net.WebUtility]::HtmlDecode($m.Groups['c'].Value) }
            }
        }
        $zip.Dispose()
    } catch { Write-Log "  cuix read failed: $($f.path)" }
}
$result.cuixMacros = $cuixMacros

# --- 6. .NET deep inspection (optional) ----------------------------------------
if ($DeepDotNet) {
    Write-Log 'Deep .NET inspection (reflection-only)...'
    $asmDirs = @($files | Where-Object { $_.dotnet } | ForEach-Object { Split-Path $_.path } | Sort-Object -Unique)
    $acadDirs = @($acadProducts | ForEach-Object { $_.acadLocation } | Where-Object { $_ -and (Test-Path $_) } | Sort-Object -Unique)
    $probe = @($asmDirs + $acadDirs)
    $handler = [System.ResolveEventHandler] {
        param($s, $e)
        $name = (New-Object System.Reflection.AssemblyName($e.Name)).Name
        foreach ($d in $probe) { $c = Join-Path $d ($name + '.dll'); if (Test-Path $c) { try { return [System.Reflection.Assembly]::ReflectionOnlyLoadFrom($c) } catch {} } }
        try { return [System.Reflection.Assembly]::ReflectionOnlyLoad($e.Name) } catch { return $null }
    }
    [AppDomain]::CurrentDomain.add_ReflectionOnlyAssemblyResolve($handler)
    $dotnet = @()
    foreach ($f in $files | Where-Object { $_.dotnet -and ($_.company -match '(?i)imos|hettich' -or $_.path -match '(?i)imos') }) {
        $info = [ordered]@{ path = $f.path; assembly = $f.assembly; references = @(); namespaces = @(); publicTypes = 0; commands = @(); lispFunctions = @(); error = $null }
        try {
            $asm = [System.Reflection.Assembly]::ReflectionOnlyLoadFrom($f.path)
            $info.references = @($asm.GetReferencedAssemblies() | ForEach-Object { $_.Name })
            $types = @()
            try { $types = $asm.GetTypes() } catch [System.Reflection.ReflectionTypeLoadException] { $types = @($_.Exception.Types | Where-Object { $_ }) }
            $pub = @($types | Where-Object { $_.IsPublic })
            $info.publicTypes = $pub.Count
            $info.namespaces = @($pub | ForEach-Object { $_.Namespace } | Where-Object { $_ } | Sort-Object -Unique)
            foreach ($t in $types) {
                $methods = @()
                try { $methods = $t.GetMethods([System.Reflection.BindingFlags]'Public,NonPublic,Static,Instance,DeclaredOnly') } catch {}
                foreach ($mth in $methods) {
                    $attrs = @()
                    try { $attrs = [System.Reflection.CustomAttributeData]::GetCustomAttributes($mth) } catch {}
                    foreach ($a in $attrs) {
                        $an = $a.AttributeType.FullName
                        if ($an -eq 'Autodesk.AutoCAD.Runtime.CommandMethodAttribute') {
                            $ctorArgs = @($a.ConstructorArguments | ForEach-Object { [string]$_.Value })
                            $info.commands += [ordered]@{ args = ($ctorArgs -join ' | '); method = "$($t.FullName).$($mth.Name)" }
                        } elseif ($an -eq 'Autodesk.AutoCAD.Runtime.LispFunctionAttribute') {
                            $info.lispFunctions += [ordered]@{ name = [string]$a.ConstructorArguments[0].Value; method = "$($t.FullName).$($mth.Name)" }
                        }
                    }
                }
            }
        } catch { $info.error = $_.Exception.Message }
        $dotnet += $info
    }
    $result.dotnetAssemblies = $dotnet
}

# --- 7. modules / features detection ----------------------------------------------
Write-Log 'Detecting modules...'
$allText = (($result.installedSoftware | ForEach-Object { $_.name }) + ($files | ForEach-Object { $_.path }) + ($result.imosRegistry | ForEach-Object { $_._path })) -join "`n"
$modules = [ordered]@{}
$modulePatterns = [ordered]@{
    IntegrationServer   = '(?i)integration.?server|imosIS|\bIS\.Service|IntegrationService'
    SalesImportManager  = '(?i)sales.?import|SalesImportManager|\bSIM\b'
    iXOrganizer         = '(?i)organi[sz]er'
    NC_CNC              = '(?i)\bncc\b|nc.?hops|postpro|\.mpr\b|\.cix\b|woodwop'
    OrderImportXML      = '(?i)order.?import|xmlimport|import.*\.xsd'
    Rendering           = '(?i)render|vray|imos.?viewer'
    CuttingOptimization = '(?i)ardis|cutrite|optimi[sz]|formatyzac|zuschnitt'
}
foreach ($k in $modulePatterns.Keys) {
    $hits = @([regex]::Matches($allText, '(?im)^.*' + $modulePatterns[$k] + '.*$') | Select-Object -First 15 | ForEach-Object { $_.Value })
    $modules[$k] = [ordered]@{ detected = ($hits.Count -gt 0); evidence = $hits }
}
$result.modules = $modules

# edition verdict
$isOem = [bool]($acadProducts | Where-Object { $_.oemHint }) -or ($allText -match '(?i)acad.?oem|oem.?acad')
$hasFullAcad = [bool]($result.installedSoftware | Where-Object { $_.name -match '^(?i)AutoCAD 20\d\d' -and $_.name -notmatch '(?i)oem|language|update|hotfix' })
$result.editionVerdict = [ordered]@{
    likelyOEM = $isOem; fullAutoCADInstalled = $hasFullAcad
    note = 'Heuristic. iX CAD AC 2023 requires full AutoCAD 2024 (R24.3); iX CAD 2023 (OEM) ships its own AutoCAD base. Confirm in imos: Help/About, and in AutoCAD: (getvar "PRODUCT") / (getvar "ACADVER") / (getvar "PROGRAM").'
}

# --- 8. services, tasks, processes, licensing ---------------------------------------
Write-Log 'Services, scheduled tasks, processes, licensing...'
$svcPattern = '(?i)imos|integration|organizer|codemeter|wibu|flexnet|adsk|autodesk|mssql|sqlserver|sqlbrowser|sqlagent'
$result.services = @(Get-CimInstance Win32_Service -ErrorAction SilentlyContinue | Where-Object { $_.Name -match $svcPattern -or $_.DisplayName -match $svcPattern } |
    ForEach-Object { [ordered]@{ name = $_.Name; display = $_.DisplayName; state = $_.State; start = $_.StartMode; account = $_.StartName; path = (Hide-Secrets $_.PathName) } })
$result.scheduledTasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -match '(?i)imos|integration|organizer|import|nc' -or ($_.Actions | Where-Object { $_.PSObject.Properties['Execute'] -and $_.Execute -match '(?i)imos' }) } |
    ForEach-Object { [ordered]@{ name = $_.TaskName; path = $_.TaskPath; state = [string]$_.State; actions = @($_.Actions | ForEach-Object { Hide-Secrets ("$($_.Execute) $($_.Arguments)") }) } })
$result.processes = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match '(?i)acad|imos|integration|organizer|codemeter|sqlservr' } |
    ForEach-Object { [ordered]@{ name = $_.ProcessName; id = $_.Id; path = $(try { $_.Path } catch { $null }) } })
$result.licensing = [ordered]@{
    codeMeterInstalled = [bool](Get-Service -Name 'CodeMeter*' -ErrorAction SilentlyContinue)
    flexNetInstalled   = [bool](Get-Service -Name '*FlexNet*' -ErrorAction SilentlyContinue)
    note = 'Presence only. License keys, containers and serials are NOT read.'
}

# --- 9. SQL Server discovery ---------------------------------------------------------
Write-Log 'SQL Server instances, ODBC DSNs, connection strings...'
$sql = [ordered]@{ localInstances = @(); odbcDsn = @(); connectionStrings = @(); metadata = $null }
$inst = Get-RegValues 'HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL'
if ($inst) { $sql.localInstances = @($inst.Keys | Where-Object { $_ -ne '_path' } | ForEach-Object { [ordered]@{ instance = $_; id = $inst[$_] } }) }
try { $sql.odbcDsn = @(Get-OdbcDsn -ErrorAction Stop | ForEach-Object { [ordered]@{ name = $_.Name; driver = $_.DriverName; platform = [string]$_.Platform; type = [string]$_.DsnType; server = $_.Attribute['Server']; database = $_.Attribute['Database'] } }) } catch {}
$csPattern = '(?i)(data source|server|initial catalog|database|integrated security|trusted_connection|user id|uid)\s*=\s*[^;"<\r\n]+'
foreach ($f in $files | Where-Object { $_.ext -in '.ini','.config','.xml','.json','.txt' -and $_.size -lt 2MB }) {
    try {
        $lines = Get-Content -LiteralPath $f.path -ErrorAction Stop
        $i = 0
        foreach ($l in $lines) {
            $i++
            if ($l -match $csPattern -or $l -match '(?i)^\s*(sqlserver|dbserver|server|database|datasource|db)\w*\s*=') {
                $sql.connectionStrings += [ordered]@{ file = $f.path; line = $i; text = (Hide-Secrets $l.Trim()).Substring(0, [Math]::Min(300, (Hide-Secrets $l.Trim()).Length)) }
            }
        }
    } catch {}
}

if ($SqlServer) {
    Write-Log "SQL metadata from $SqlServer (catalog views only, ApplicationIntent=ReadOnly)..."
    $md = [ordered]@{ server = $SqlServer; version = $null; databases = @(); error = $null }
    try {
        $cs = "Server=$SqlServer;Database=master;Integrated Security=SSPI;ApplicationIntent=ReadOnly;Application Name=imos-inventory-readonly;Connect Timeout=10"
        $cn = New-Object System.Data.SqlClient.SqlConnection $cs
        $cn.Open()
        function Invoke-RO([string]$q) {
            $cmd = $cn.CreateCommand(); $cmd.CommandText = $q; $cmd.CommandTimeout = 60
            $da = New-Object System.Data.SqlClient.SqlDataAdapter $cmd; $dt = New-Object System.Data.DataTable; [void]$da.Fill($dt); return ,$dt
        }
        $md.version = (Invoke-RO 'SELECT @@VERSION AS v').Rows[0].v
        $dbs = Invoke-RO 'SELECT name, compatibility_level, state_desc, recovery_model_desc, is_read_committed_snapshot_on, snapshot_isolation_state_desc FROM sys.databases ORDER BY name'
        foreach ($d in $dbs.Rows) {
            $db = [ordered]@{ name = $d.name; compat = $d.compatibility_level; state = $d.state_desc; rcsi = $d.is_read_committed_snapshot_on; tables = @(); views = @(); procedures = @() }
            if ($d.name -like $SqlDatabaseFilter -and $d.state_desc -eq 'ONLINE') {
                $n = $d.name.Replace(']', ']]')
                try {
                    $t = Invoke-RO ("SELECT s.name AS sch, t.name AS tbl, SUM(p.rows) AS rows_ FROM [$n].sys.tables t JOIN [$n].sys.schemas s ON s.schema_id=t.schema_id JOIN [$n].sys.partitions p ON p.object_id=t.object_id AND p.index_id IN (0,1) GROUP BY s.name,t.name ORDER BY s.name,t.name")
                    $c = Invoke-RO ("SELECT s.name AS sch, o.name AS tbl, c.name AS col, ty.name AS typ, c.max_length, c.is_nullable FROM [$n].sys.columns c JOIN [$n].sys.objects o ON o.object_id=c.object_id AND o.type IN ('U','V') JOIN [$n].sys.schemas s ON s.schema_id=o.schema_id JOIN [$n].sys.types ty ON ty.user_type_id=c.user_type_id ORDER BY s.name,o.name,c.column_id")
                    $cols = @{}
                    foreach ($r in $c.Rows) { $k = "$($r.sch).$($r.tbl)"; if (-not $cols.ContainsKey($k)) { $cols[$k] = @() }; $cols[$k] += ("{0} {1}{2}" -f $r.col, $r.typ, $(if ($r.is_nullable) { ' NULL' } else { '' })) }
                    $db.tables = @($t.Rows | ForEach-Object { $k = "$($_.sch).$($_.tbl)"; [ordered]@{ table = $k; rows = [int64]$_.rows_; columns = $cols[$k] } })
                    $db.views = @((Invoke-RO ("SELECT s.name + '.' + v.name AS n FROM [$n].sys.views v JOIN [$n].sys.schemas s ON s.schema_id=v.schema_id ORDER BY 1")).Rows | ForEach-Object { $_.n })
                    $db.procedures = @((Invoke-RO ("SELECT s.name + '.' + p.name AS n FROM [$n].sys.procedures p JOIN [$n].sys.schemas s ON s.schema_id=p.schema_id ORDER BY 1")).Rows | ForEach-Object { $_.n })
                } catch { $db.error = $_.Exception.Message }
            }
            $md.databases += $db
        }
        $cn.Close()
    } catch { $md.error = $_.Exception.Message }
    $sql.metadata = $md
}
$result.sql = $sql

# --- 10. documentation index ------------------------------------------------------------
$result.documentation = @($files | Where-Object { $_.ext -in '.chm','.pdf','.htm','.html' -and $_.path -match '(?i)imos|help|doc|manual|handbuch' } | Select-Object -First 500 | ForEach-Object { $_.path })
$result.schemas = @($files | Where-Object { $_.ext -in '.xsd','.xslt','.xsl' } | ForEach-Object { $_.path })
$result.ncFiles = @($files | Where-Object { $_.ext -in '.mpr','.cix','.bpp','.xxl','.nc','.pgm' } | Select-Object -First 200 | ForEach-Object { $_.path })

# --- output ----------------------------------------------------------------------------------
$jsonPath = Join-Path $OutDir 'imos-inventory.json'
$result | ConvertTo-Json -Depth 8 | Out-File -FilePath $jsonPath -Encoding utf8

$summary = @()
$summary += "imos iX inventory (READ-ONLY) - $($result.meta.computer) - $($result.meta.date)"
$summary += "OS: $($result.meta.os.Caption) $($result.meta.os.Version) | .NET release: $($result.meta.dotNetFramework)"
$summary += ''
$summary += '== AutoCAD products =='
$summary += ($acadProducts | ForEach-Object { " $($_.hive) $($_.release) $($_.productKey) '$($_.productName)' OEMhint=$($_.oemHint) -> $($_.acadLocation)" })
$summary += '== imos install keys (IMOSACT) =='
$summary += ($result.imosInstallKeys | ForEach-Object { " v$($_.version) ACADPATH=$($_.ACADPATH) IMOS=$($_.IMOS) IMORDERPATH=$($_.IMORDERPATH) CONFIG=$($_.CONFIG)" })
$summary += "Edition verdict: likelyOEM=$($result.editionVerdict.likelyOEM) fullAutoCAD=$($result.editionVerdict.fullAutoCADInstalled)"
$summary += ''
$summary += '== imos / related software =='
$summary += ($result.installedSoftware | ForEach-Object { " $($_.name) $($_.version) [$($_.publisher)] $($_.installLocation)" })
$summary += ''
$summary += '== Modules =='
foreach ($k in $modules.Keys) { $summary += (" {0,-20} {1}" -f $k, $modules[$k].detected) }
$summary += ''
$summary += "== Files == " + (($result.fileStats | ForEach-Object { "$($_.ext):$($_.count)" }) -join ' ')
$summary += "LISP commands: $($lispCmds.Count) | CUIX macros: $($cuixMacros.Count)"
if ($DeepDotNet) { $summary += ".NET imos assemblies: $($result.dotnetAssemblies.Count) | [CommandMethod] commands: $(($result.dotnetAssemblies | ForEach-Object { $_.commands.Count } | Measure-Object -Sum).Sum)" }
$summary += ''
$summary += '== Services =='
$summary += ($result.services | ForEach-Object { " $($_.name) [$($_.state)/$($_.start)] $($_.display)" })
$summary += ''
$summary += "== SQL == instances: $(($sql.localInstances | ForEach-Object { $_.instance }) -join ', ') | DSN: $(($sql.odbcDsn | ForEach-Object { $_.name }) -join ', ') | connection-string hits: $($sql.connectionStrings.Count)"
if ($sql.metadata) { $summary += " server $($sql.metadata.server): $(@($sql.metadata.databases).Count) databases; error=$($sql.metadata.error)" }
$summary | Out-File -FilePath (Join-Path $OutDir 'summary.txt') -Encoding utf8

Write-Log "DONE. Report: $OutDir"
Write-Log 'Review the files before sending them (they contain paths, server names and DB names; secrets are redacted).'
