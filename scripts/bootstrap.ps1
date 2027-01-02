#requires -Version 5.1
<#
.SYNOPSIS
  One-command bootstrap for magix-sketchup-mcp (Windows).

.DESCRIPTION
  Survey installed SketchUp versions, download the latest published SketchUp
  extension (.rbz; signed asset preferred, unsigned as a warned fallback),
  install it into the active SketchUp with a real SketchUp.exe, prepare the
  Python environment with uv from .python-version, launch SketchUp with
  SKETCHUP_MCP_AUTOSTART=1, wait for the bridge port, then run
  dev_call.py --doctor and a get_model_info smoke call.

  Every step is idempotent: an existing virtual environment is reused (the
  package is reinstalled), an already installed extension is left in place
  when its version matches, and a busy port is diagnosed instead of ignored.

  -Check performs read-only diagnostics and prints the same step summary
  without changing files or launching SketchUp.

.PARAMETER Check
  Read-only diagnostics; do not download, install, launch or smoke-call.

.PARAMETER RbzPath
  Use this local .rbz instead of downloading a GitHub release asset.

.PARAMETER SketchUpPath
  Explicit path to SketchUp.exe. By default the running SketchUp or the
  newest installed version that actually contains SketchUp.exe is used.

.PARAMETER Port
  Bridge TCP port (default 9876).

.PARAMETER TimeoutSec
  Timeout passed to dev_call.py (default 600).

.PARAMETER WaitSeconds
  How long to wait for the bridge port after launch (default 45).

.PARAMETER NoLaunch
  Do not launch SketchUp; only install and inspect an existing instance.

.PARAMETER SkipInstall
  Skip .rbz download/installation.

.PARAMETER SkipDoctor
  Skip dev_call --doctor and get_model_info (useful for offline checks).
#>
param(
    [switch]$Check,
    [string]$RbzPath,
    [string]$SketchUpPath,
    [int]$Port = 9876,
    [int]$TimeoutSec = 600,
    [int]$WaitSeconds = 45,
    [switch]$NoLaunch,
    [switch]$SkipInstall,
    [switch]$SkipDoctor
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

$script:Steps = New-Object System.Collections.ArrayList

function Add-StepResult {
    param([string]$Name, [string]$Status, [string]$Detail)
    [void]$script:Steps.Add([pscustomobject]@{ Name = $Name; Status = $Status; Detail = $Detail })
    $tag = switch ($Status) {
        'OK'   { 'OK  ' }
        'WARN' { 'WARN' }
        default { 'FAIL' }
    }
    Write-Host ("[{0}] {1}: {2}" -f $tag, $Name, $Detail)
}

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments, [string]$Label)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("{0} failed with exit code {1}" -f $Label, $LASTEXITCODE)
    }
}

function Test-TcpPort {
    param([string]$HostName = '127.0.0.1', [int]$TcpPort)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect($HostName, $TcpPort, $null, $null)
        if ($async.AsyncWaitHandle.WaitOne(300) -and $client.Connected) {
            $client.EndConnect($async)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Get-PortOwnerSummary {
    param([int]$TcpPort)
    try {
        $conns = @(Get-NetTCPConnection -LocalPort $TcpPort -State Listen -ErrorAction SilentlyContinue)
        if ($conns.Count -eq 0) { return 'no listening process reported' }
        $parts = @()
        foreach ($c in $conns) {
            $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            if ($proc) { $parts += ("pid={0} name={1}" -f $proc.Id, $proc.ProcessName) }
            else { $parts += ("pid={0}" -f $c.OwningProcess) }
        }
        return ($parts | Select-Object -Unique) -join '; '
    } catch {
        return 'owner unavailable'
    }
}

function Get-SketchUpSurvey {
    $items = New-Object System.Collections.ArrayList
    $running = @(Get-Process -Name 'SketchUp' -ErrorAction SilentlyContinue |
        Where-Object { $_.Path } | Select-Object -Unique -Property Id, Path)
    $base = Join-Path $env:ProgramFiles 'SketchUp'
    if (Test-Path -LiteralPath $base) {
        $dirs = @(Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like 'SketchUp *' } |
            Sort-Object Name -Descending)
        foreach ($dir in $dirs) {
            $exe = Join-Path $dir.FullName 'SketchUp\SketchUp.exe'
            $exists = Test-Path -LiteralPath $exe
            [void]$items.Add([pscustomobject]@{
                VersionDir = $dir.Name
                Exe = $exe
                Exists = $exists
                Running = $false
            })
        }
    }
    # Running instances may live outside Program Files (custom install).
    foreach ($p in $running) {
        $dirName = Split-Path -Leaf (Split-Path -Parent (Split-Path -Parent $p.Path))
        $match = $items | Where-Object { $_.Exe -ieq $p.Path } | Select-Object -First 1
        if ($match) {
            $match.Running = $true
        } else {
            [void]$items.Add([pscustomobject]@{
                VersionDir = $dirName
                Exe = $p.Path
                Exists = (Test-Path -LiteralPath $p.Path)
                Running = $true
            })
        }
    }
    return $items
}

function Resolve-SketchUpFromSurvey {
    param($Survey, [string]$Explicit)
    if ($Explicit) {
        if (-not (Test-Path -LiteralPath $Explicit)) {
            throw ("SketchUp.exe not found: {0}" -f $Explicit)
        }
        return [pscustomobject]@{
            VersionDir = (Get-Item -LiteralPath $Explicit).Directory.Parent.Name
            Exe = (Get-Item -LiteralPath $Explicit).FullName
            Exists = $true
            Running = $false
        }
    }
    $running = $Survey | Where-Object { $_.Running -and $_.Exists } | Select-Object -First 1
    if ($running) { return $running }
    $valid = $Survey | Where-Object { $_.Exists } | Sort-Object VersionDir -Descending | Select-Object -First 1
    if ($valid) { return $valid }
    return $null
}

function Get-InstalledPluginVersion {
    param([string]$VersionDir)
    $appData = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME 'AppData\Roaming' }
    $loader = Join-Path $appData ("SketchUp\{0}\SketchUp\Plugins\mcp_for_sketchup.rb" -f $VersionDir)
    if (-not (Test-Path -LiteralPath $loader)) { return $null }
    $text = Get-Content -LiteralPath $loader -Raw -Encoding UTF8
    if ($text -match "ext\.version\s*=\s*['""]([^'""]+)['""]") { return $Matches[1] }
    return 'unknown'
}

function Get-RepoVersion {
    $versionFile = Join-Path $root 'VERSION'
    if (-not (Test-Path -LiteralPath $versionFile)) { return $null }
    return (Get-Content -LiteralPath $versionFile -Raw -Encoding UTF8).Trim()
}

function Get-PythonPolicy {
    if (-not (Test-Path -LiteralPath (Join-Path $root 'pyproject.toml'))) {
        throw 'pyproject.toml not found'
    }
    $text = Get-Content -LiteralPath (Join-Path $root 'pyproject.toml') -Raw -Encoding UTF8
    $found = @([regex]::Matches($text, 'Python\s*::\s*3\.(\d+)') | ForEach-Object { '3.' + $_.Groups[1].Value } | Select-Object -Unique)
    if ($found.Count -eq 0) { throw 'no Python 3.x classifiers found in pyproject.toml' }
    $requested = $null
    $pyFile = Join-Path $root '.python-version'
    if (Test-Path -LiteralPath $pyFile) {
        $requested = (Get-Content -LiteralPath $pyFile -Raw -Encoding UTF8).Trim()
    }
    if (-not $requested) { $requested = ($found | Sort-Object { [int]($_.Split('.')[1]) } | Select-Object -Last 1) }
    $normalized = $requested
    if ($normalized -match '^3\.(\d+)') { $normalized = '3.' + $Matches[1] }
    if ($found -notcontains $normalized) {
        throw ("Python {0} (from .python-version) is not in pyproject classifiers: {1}" -f $requested, ($found -join ', '))
    }
    return [pscustomobject]@{ Requested = $requested; Short = $normalized; Supported = $found }
}

function Get-GitHubRepo {
    try {
        $url = (& git remote get-url origin 2>$null | Select-Object -First 1)
        if ($url -match 'github\.com[:/]([^/]+)/([^/\.]+?)(?:\.git)?$') {
            return ("{0}/{1}" -f $Matches[1], $Matches[2])
        }
    } catch { }
    return $null
}

function Get-LatestReleaseRbz {
    param([string]$Repo)
    if (-not $Repo) { throw 'origin is not a GitHub repository; pass -RbzPath or set a GitHub origin' }
    $gh = Get-Command gh -ErrorAction SilentlyContinue
    if (-not $gh) { throw 'gh CLI not found; install GitHub CLI or pass -RbzPath' }
    $releases = & $gh.Source release list -R $Repo --limit 30 --json tagName,isDraft,isPrerelease,publishedAt 2>&1
    if ($LASTEXITCODE -ne 0) { throw ("gh release list failed: {0}" -f ($releases -join ' ')) }
    $parsed = $releases | ConvertFrom-Json
    $release = $parsed | Where-Object { -not $_.isDraft } | Sort-Object publishedAt -Descending | Select-Object -First 1
    if (-not $release) { throw ("no published GitHub release found in {0}; pass -RbzPath" -f $Repo) }
    $tag = $release.tagName
    $assetsJson = & $gh.Source release view $tag -R $Repo --json assets 2>&1
    if ($LASTEXITCODE -ne 0) { throw ("gh release view failed: {0}" -f ($assetsJson -join ' ')) }
    $assets = @(($assetsJson | ConvertFrom-Json).assets)
    $signed = $assets | Where-Object { $_.name -match '\.rbz$' -and $_.name -match 'signed' } | Select-Object -First 1
    $unsigned = $assets | Where-Object { $_.name -match '\.rbz$' -and $_.name -match 'unsigned' } | Select-Object -First 1
    $any = $assets | Where-Object { $_.name -match '\.rbz$' } | Select-Object -First 1
    $asset = $signed
    if ($asset) {
        $isSigned = $true
    } elseif ($unsigned) {
        $asset = $unsigned; $isSigned = $false
    } elseif ($any) {
        $asset = $any; $isSigned = $false
    } else {
        throw ("release {0} has no .rbz asset; pass -RbzPath" -f $tag)
    }
    $downloadDir = Join-Path $env:TEMP ("magix-sketchup-mcp-bootstrap\{0}" -f $tag)
    New-Item -ItemType Directory -Force -Path $downloadDir | Out-Null
    $target = Join-Path $downloadDir $asset.name
    & $gh.Source release download $tag -R $Repo --pattern $asset.name --dir $downloadDir --clobber | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $target)) {
        throw ("gh release download failed for {0}" -f $asset.name)
    }
    return [pscustomobject]@{ Path = $target; Tag = $tag; Name = $asset.name; Signed = $isSigned; Repo = $Repo }
}

function Write-Summary {
    param([string]$NextHint)
    Write-Host ''
    Write-Host '=== bootstrap summary ==='
    foreach ($step in $script:Steps) {
        Write-Host ("{0,-6} {1}: {2}" -f $step.Status, $step.Name, $step.Detail)
    }
    $failed = @($script:Steps | Where-Object { $_.Status -eq 'FAIL' })
    if ($failed.Count -gt 0) {
        Write-Host ("FAILED: {0} step(s). Fix the first FAIL above and rerun scripts\\bootstrap.ps1." -f $failed.Count)
        return 1
    }
    if ($NextHint) { Write-Host ("Next: {0}" -f $NextHint) }
    return 0
}

# ---------------------------------------------------------------------------
# Survey
# ---------------------------------------------------------------------------
$survey = @(Get-SketchUpSurvey)
$broken = @($survey | Where-Object { -not $_.Exists } | ForEach-Object { $_.VersionDir })
$validEntries = @($survey | Where-Object { $_.Exists })
if ($broken.Count -gt 0) {
    Write-Host ("WARNING: SketchUp folders without SketchUp.exe ignored: {0}" -f ($broken -join ', '))
}
try {
    $selected = Resolve-SketchUpFromSurvey -Survey $survey -Explicit $SketchUpPath
} catch {
    $selected = $null
    Add-StepResult 'sketchup' 'FAIL' $_.Exception.Message
}
if ($selected) {
    $surveyDetail = ("{0} -> {1}" -f $selected.VersionDir, $selected.Exe)
    if ($broken.Count -gt 0) { $surveyDetail += (" (invalid: {0})" -f ($broken -join ', ')) }
    Add-StepResult 'sketchup' 'OK' $surveyDetail
} elseif (-not ($script:Steps | Where-Object { $_.Name -eq 'sketchup' })) {
    Add-StepResult 'sketchup' 'FAIL' 'no working SketchUp.exe found (pass -SketchUpPath or install SketchUp)'
}

$repoVersion = Get-RepoVersion
$pythonPolicy = $null
try {
    $pythonPolicy = Get-PythonPolicy
    Add-StepResult 'python-policy' 'OK' ("requested {0}; classifiers: {1}" -f $pythonPolicy.Requested, ($pythonPolicy.Supported -join ', '))
} catch {
    Add-StepResult 'python-policy' 'FAIL' $_.Exception.Message
}

$venvPython = Join-Path $root '.venv\Scripts\python.exe'
$venvExe = Join-Path $root '.venv\Scripts\magix-sketchup-mcp.exe'
$tokenPath = Join-Path $(if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME 'AppData\Roaming' }) 'MCPforSketchUp\auth_token'
$portOpen = Test-TcpPort -TcpPort $Port
$portOwner = Get-PortOwnerSummary -TcpPort $Port
$uvCmd = Get-Command uv -ErrorAction SilentlyContinue

if (Test-Path -LiteralPath $venvPython) {
    $venvVer = (& $venvPython -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null)
    $venvOk = ($LASTEXITCODE -eq 0)
    if ($venvOk -and $pythonPolicy -and ($pythonPolicy.Supported -notcontains $venvVer)) {
        Add-StepResult 'venv' 'FAIL' ("existing .venv uses Python {0}, outside classifiers ({1})" -f $venvVer, ($pythonPolicy.Supported -join ', '))
    } elseif ($venvOk) {
        $pkgVer = (& $venvPython -c "import sketchup_mcp; print(sketchup_mcp.__version__)" 2>$null)
        Add-StepResult 'venv' 'OK' ("Python {0}; magix-sketchup-mcp {1}" -f $venvVer, $(if ($pkgVer) { $pkgVer } else { 'not installed' }))
    } else {
        Add-StepResult 'venv' 'FAIL' ("cannot run {0}" -f $venvPython)
    }
} else {
    Add-StepResult 'venv' 'WARN' '.venv is missing (normal mode creates it with uv)'
}
if (-not $uvCmd) { Add-StepResult 'uv' 'FAIL' 'uv not found on PATH' }

if ($selected) {
    $installedVersion = Get-InstalledPluginVersion -VersionDir $selected.VersionDir
    if ($installedVersion) {
        $pluginDetail = ("v{0} in {1}" -f $installedVersion, $selected.VersionDir)
        if ($repoVersion -and $installedVersion -ne $repoVersion) {
            Add-StepResult 'plugin' 'WARN' ($pluginDetail + ("; repository VERSION is {0}" -f $repoVersion))
        } else {
            Add-StepResult 'plugin' 'OK' $pluginDetail
        }
    } else {
        Add-StepResult 'plugin' 'WARN' ("not installed for {0}" -f $selected.VersionDir)
    }
}

if ($portOpen) {
    $ownerText = $portOwner
    if ($ownerText -match 'magix-sketchup-mcp|SketchUp') {
        Add-StepResult 'port' 'OK' ("127.0.0.1:{0} is listening ({1})" -f $Port, $ownerText)
    } else {
        Add-StepResult 'port' 'WARN' ("127.0.0.1:{0} is occupied by another process ({1}); pass -Port or stop it" -f $Port, $ownerText)
    }
} else {
    Add-StepResult 'port' 'WARN' ("127.0.0.1:{0} is not listening yet" -f $Port)
}
$mcpProcesses = @(Get-Process -Name 'magix-sketchup-mcp' -ErrorAction SilentlyContinue)
if ($mcpProcesses.Count -gt 0) {
    Add-StepResult 'bridge-process' 'OK' ("{0} magix-sketchup-mcp.exe process(es)" -f $mcpProcesses.Count)
} else {
    Add-StepResult 'bridge-process' 'WARN' 'no magix-sketchup-mcp.exe process (created by an MCP client; not required for dev_call)'
}
if (Test-Path -LiteralPath $tokenPath) {
    $tokenInfo = Get-Item -LiteralPath $tokenPath
    if ($tokenInfo.Length -gt 0) { Add-StepResult 'token' 'OK' ("auth_token exists ({0} bytes; value not shown)" -f $tokenInfo.Length) }
    else { Add-StepResult 'token' 'FAIL' 'auth_token exists but is empty' }
} else {
    Add-StepResult 'token' 'WARN' ("auth_token missing ({0}); launch SketchUp once to create it" -f $tokenPath)
}

if ($Check) {
    if (-not $SkipDoctor -and $portOpen -and (Test-Path -LiteralPath $venvPython)) {
        try {
            $doctorOut = & $venvPython (Join-Path $root 'scripts\dev_call.py') --doctor --use-local-token --timeout $TimeoutSec 2>&1
            $doctorCode = $LASTEXITCODE
            if ($doctorCode -eq 0) {
                $line = @($doctorOut | Where-Object { $_ -match 'live plugin' } | Select-Object -First 1)
                Add-StepResult 'doctor' 'OK' ($(if ($line) { $line } else { 'dev_call --doctor OK' }))
            } else {
                Add-StepResult 'doctor' 'FAIL' (($doctorOut | Out-String).Trim())
            }
        } catch {
            Add-StepResult 'doctor' 'FAIL' $_.Exception.Message
        }
    }
    $hint = "scripts\bootstrap.ps1   # install/update; then: $venvPython scripts\client_config.py --client multitool"
    exit (Write-Summary $hint)
}

# ---------------------------------------------------------------------------
# Normal bootstrap
# ---------------------------------------------------------------------------
$failCount = @($script:Steps | Where-Object { $_.Status -eq 'FAIL' }).Count
if (-not $selected -or -not $pythonPolicy -or $failCount -gt 0) {
    $hint = 'fix the FAIL step(s) above, then rerun scripts\bootstrap.ps1'
    exit (Write-Summary $hint)
}

# 1. Extension installation (.rbz).
if (-not $SkipInstall) {
    try {
        $rbzInfo = $null
        if ($RbzPath) {
            if (-not (Test-Path -LiteralPath $RbzPath)) { throw ("RBZ not found: {0}" -f $RbzPath) }
            $fullRbz = (Get-Item -LiteralPath $RbzPath).FullName
            $name = [System.IO.Path]::GetFileName($fullRbz)
            $tag = if ($name -match '_v(\d+\.\d+\.\d+)') { 'v' + $Matches[1] } else { $null }
            $rbzInfo = [pscustomobject]@{
                Path = $fullRbz; Tag = $tag; Name = $name
                Signed = ($name -match 'signed'); Repo = $null
            }
        } else {
            $repo = Get-GitHubRepo
            if (-not $repo) { throw 'origin is not a GitHub repository; pass -RbzPath' }
            $uvDetail = "release lookup in $repo"
            $rbzInfo = Get-LatestReleaseRbz -Repo $repo
            if (-not $rbzInfo.Signed) {
                Add-StepResult 'rbz' 'WARN' ("signed .rbz not found in {0}; using unsigned {1}" -f $rbzInfo.Tag, $rbzInfo.Name)
            } else {
                Add-StepResult 'rbz' 'OK' ("{0} from {1} (signed)" -f $rbzInfo.Name, $rbzInfo.Tag)
            }
        }
        $rbzVersion = if ($rbzInfo.Name -match '_v(\d+\.\d+\.\d+)') { $Matches[1] } else { $null }
        $installedForSelected = Get-InstalledPluginVersion -VersionDir $selected.VersionDir
        $needInstall = $true
        if ($installedForSelected -and $rbzVersion -and $installedForSelected -eq $rbzVersion) {
            $needInstall = $false
            Add-StepResult 'plugin-install' 'OK' ("already installed v{0} (matches {1})" -f $installedForSelected, $rbzInfo.Name)
        }
        if ($needInstall) {
            $installArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                             (Join-Path $root 'scripts\install_plugin.ps1'),
                             '-RbzPath', $rbzInfo.Path, '-SketchUpPath', $selected.Exe)
            & powershell @installArgs
            if ($LASTEXITCODE -ne 0) { throw 'install_plugin.ps1 failed' }
            $after = Get-InstalledPluginVersion -VersionDir $selected.VersionDir
            if (-not $after) { throw 'extension loader was not found after installation' }
            Add-StepResult 'plugin-install' 'OK' ("installed v{0} into {1}" -f $after, $selected.VersionDir)
        }
    } catch {
        Add-StepResult 'plugin-install' 'FAIL' $_.Exception.Message
    }
} else {
    Add-StepResult 'plugin-install' 'WARN' 'skipped (-SkipInstall)'
}

# 2. Python environment via uv.
if (-not $SkipInstall) {
    try {
        if (-not $uvCmd) { throw 'uv not found on PATH' }
        if (Test-Path -LiteralPath $venvPython) {
            $existingVer = (& $venvPython -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null)
            if ($LASTEXITCODE -ne 0 -or $pythonPolicy.Supported -notcontains $existingVer) {
                throw ("existing .venv Python {0} is outside classifiers ({1}); remove .venv and rerun" -f $existingVer, ($pythonPolicy.Supported -join ', '))
            }
            Add-StepResult 'venv' 'OK' ("reusing .venv (Python {0})" -f $existingVer)
        } else {
            & $uvCmd.Source venv --python $pythonPolicy.Requested .venv
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPython)) {
                throw ("uv venv --python {0} .venv failed" -f $pythonPolicy.Requested)
            }
            Add-StepResult 'venv' 'OK' ("created .venv with Python {0}" -f $pythonPolicy.Requested)
        }
        & $uvCmd.Source pip install --python $venvPython -e .
        if ($LASTEXITCODE -ne 0) { throw 'uv pip install -e . failed' }
        $pkgVer = (& $venvPython -c "import sketchup_mcp; print(sketchup_mcp.__version__)" 2>$null)
        Add-StepResult 'python-package' 'OK' ("magix-sketchup-mcp {0} installed editable" -f $pkgVer)
    } catch {
        Add-StepResult 'python-package' 'FAIL' $_.Exception.Message
    }
}

# 3. Launch SketchUp and wait for the bridge port.
$portOpen = Test-TcpPort -TcpPort $Port
if ($portOpen) {
    Add-StepResult 'launch' 'OK' ("bridge already listening on 127.0.0.1:{0} ({1})" -f $Port, (Get-PortOwnerSummary -TcpPort $Port))
} elseif ($NoLaunch) {
    Add-StepResult 'launch' 'WARN' 'skipped (-NoLaunch); start SketchUp with SKETCHUP_MCP_AUTOSTART=1'
} else {
    try {
        Write-Host ("==> Launching SketchUp visibly: {0}" -f $selected.Exe)
        $oldAuto = $env:SKETCHUP_MCP_AUTOSTART
        $oldPortEnv = $env:SKETCHUP_MCP_PORT
        try {
            $env:SKETCHUP_MCP_AUTOSTART = '1'
            $env:SKETCHUP_MCP_PORT = [string]$Port
            Start-Process -FilePath $selected.Exe -WindowStyle Normal | Out-Null
        } finally {
            if ($null -eq $oldAuto) { Remove-Item Env:SKETCHUP_MCP_AUTOSTART -ErrorAction SilentlyContinue }
            else { $env:SKETCHUP_MCP_AUTOSTART = $oldAuto }
            if ($null -eq $oldPortEnv) { Remove-Item Env:SKETCHUP_MCP_PORT -ErrorAction SilentlyContinue }
            else { $env:SKETCHUP_MCP_PORT = $oldPortEnv }
        }
        $deadline = (Get-Date).AddSeconds($WaitSeconds)
        $ready = $false
        while ((Get-Date) -lt $deadline) {
            if ((Test-Path -LiteralPath $tokenPath) -and (Test-TcpPort -TcpPort $Port)) {
                $ready = $true; break
            }
            Start-Sleep -Milliseconds 500
        }
        if ($ready) {
            Add-StepResult 'launch' 'OK' ("SketchUp started; port {0} is open" -f $Port)
        } else {
            Add-StepResult 'launch' 'FAIL' ("port {0} did not open within {1}s; run scripts\\diagnose-sketchup.ps1 -Port {0}" -f $Port, $WaitSeconds)
        }
    } catch {
        Add-StepResult 'launch' 'FAIL' $_.Exception.Message
    }
}

# 4. Doctor and smoke call.
if (-not $SkipDoctor) {
    if (-not (Test-Path -LiteralPath $venvPython)) {
        Add-StepResult 'doctor' 'FAIL' '.venv Python is missing'
    } else {
        try {
            & $venvPython (Join-Path $root 'scripts\dev_call.py') --doctor --use-local-token --timeout $TimeoutSec
            if ($LASTEXITCODE -ne 0) { throw ("dev_call --doctor exited {0}" -f $LASTEXITCODE) }
            Add-StepResult 'doctor' 'OK' 'dev_call --doctor passed'
        } catch {
            Add-StepResult 'doctor' 'FAIL' $_.Exception.Message
        }
        if (Test-TcpPort -TcpPort $Port) {
            try {
                $smokeArgs = @((Join-Path $root 'scripts\dev_call.py'), 'get_model_info', '--use-local-token', '--timeout', [string]$TimeoutSec)
                $smokeOut = & $venvPython @smokeArgs 2>&1
                if ($LASTEXITCODE -ne 0) { throw (($smokeOut | Out-String).Trim()) }
                $summary = ($smokeOut | Out-String).Trim()
                if ($summary.Length -gt 180) { $summary = $summary.Substring(0, 177) + '...' }
                Add-StepResult 'smoke' 'OK' ("get_model_info: {0}" -f $summary)
            } catch {
                Add-StepResult 'smoke' 'FAIL' $_.Exception.Message
            }
        } else {
            Add-StepResult 'smoke' 'WARN' 'skipped: bridge port is not open'
        }
    }
} else {
    Add-StepResult 'doctor' 'WARN' 'skipped (-SkipDoctor)'
}

$next = ("{0} scripts\\client_config.py --client multitool --out .\\sketchup-mcp.json" -f $venvPython)
exit (Write-Summary $next)
