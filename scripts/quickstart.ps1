#requires -Version 5.1
<#
.SYNOPSIS
  One-step Windows quickstart for magix-sketchup-mcp.

.DESCRIPTION
  Creates/reuses .venv, installs the Python package editable, installs the
  SketchUp extension, launches SketchUp visibly with auto-start enabled for
  this run, waits for the token and TCP port, then runs --doctor and a
  get_model_info smoke call. The token is never printed.

.PARAMETER ClientConfig
  Optional path to a JSON MCP client config with an mcpServers object.
  Existing file is backed up before adding/updating the "sketchup" server.
  Use only if you want the script to edit that client config.

.PARAMETER SketchUpPath
  Optional explicit path to SketchUp.exe. By default the newest installed
  SketchUp is used.

.PARAMETER NoLaunch
  Do not start SketchUp; only install and check an already running instance.

.PARAMETER SkipInstall
  Skip pip install and plugin installation.

.PARAMETER Port
  TCP port (default 9876).

.PARAMETER TimeoutSec
  Timeout for the smoke call in seconds (default 600).

.PARAMETER WaitSeconds
  How long to wait for token and port after launching SketchUp (default 45).
#>
param(
    [string]$ClientConfig,
    [string]$SketchUpPath,
    [switch]$NoLaunch,
    [switch]$SkipInstall,
    [int]$Port = 9876,
    [int]$TimeoutSec = 600,
    [int]$WaitSeconds = 45
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

function Write-Step([string]$Message) {
    Write-Host ("==> {0}" -f $Message)
}

function Invoke-Checked([string]$Exe, [string[]]$Arguments, [string]$Label) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("{0} failed with exit code {1}" -f $Label, $LASTEXITCODE)
    }
}

# 1. Python / venv
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
if (-not $SkipInstall) {
    if (-not (Test-Path -LiteralPath $venvPython)) {
        Write-Step 'Creating .venv'
        $basePython = $null
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) {
            & $py.Source -3 -m venv (Join-Path $root '.venv')
            if ($LASTEXITCODE -ne 0) { throw 'py -3 -m venv failed' }
        } else {
            $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
            if (-not $pythonCmd) { throw 'Python 3.11+ not found (install Python or create .venv manually)' }
            $basePython = $pythonCmd.Source
            & $basePython -m venv (Join-Path $root '.venv')
            if ($LASTEXITCODE -ne 0) { throw 'python -m venv failed' }
        }
    }
    if (-not (Test-Path -LiteralPath $venvPython)) {
        throw (".venv Python not found after setup: {0}" -f $venvPython)
    }
    Write-Step 'Installing Python package (editable)'
    Invoke-Checked $venvPython @('-m', 'pip', 'install', '-e', '.') 'pip install -e .'

    # 2. Plugin install via Rake (builds .rbz from VERSION and unpacks to Plugins)
    Write-Step 'Installing SketchUp extension'
    $rake = Get-Command rake -ErrorAction SilentlyContinue
    if (-not $rake) { $rake = Get-Command rake.bat -ErrorAction SilentlyContinue }
    if ($rake) {
        Invoke-Checked $rake.Source @('plugin:install') 'rake plugin:install'
    } else {
        $ruby = Get-Command ruby -ErrorAction SilentlyContinue
        if (-not $ruby) {
            throw 'Neither rake nor ruby found. Install Ruby, then run: rake plugin:install'
        }
        Invoke-Checked $ruby.Source @('-S', 'rake', 'plugin:install') 'ruby -S rake plugin:install'
    }
} elseif (-not (Test-Path -LiteralPath $venvPython)) {
    throw (".venv Python not found: {0} (run without -SkipInstall first)" -f $venvPython)
}

# 3. Resolve SketchUp executable (newest installed under Program Files by default)
if (-not $SketchUpPath) {
    $candidates = @(Get-ChildItem -Path (Join-Path $env:ProgramFiles 'SketchUp') -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending |
        ForEach-Object { Join-Path $_.FullName 'SketchUp\SketchUp.exe' } |
        Where-Object { Test-Path -LiteralPath $_ })
    if ($candidates.Count -gt 0) { $SketchUpPath = $candidates[0] }
}

# 4. Launch SketchUp visibly (or check existing instance)
if (-not $NoLaunch) {
    if (-not $SketchUpPath -or -not (Test-Path -LiteralPath $SketchUpPath)) {
        throw 'SketchUp.exe not found. Pass -SketchUpPath "C:\Program Files\SketchUp\SketchUp 2027\SketchUp\SketchUp.exe"'
    }
    Write-Step ("Launching SketchUp visibly: {0}" -f $SketchUpPath)
    $oldAuto = $env:SKETCHUP_MCP_AUTOSTART
    $oldPort = $env:SKETCHUP_MCP_PORT
    try {
        # Auto-start is opt-in; enable it for this child process only. The
        # persistent toggle lives in Extensions -> MCP Server -> Settings...
        $env:SKETCHUP_MCP_AUTOSTART = '1'
        $env:SKETCHUP_MCP_PORT = [string]$Port
        Start-Process -FilePath $SketchUpPath -WindowStyle Normal | Out-Null
    } finally {
        if ($null -eq $oldAuto) { Remove-Item Env:SKETCHUP_MCP_AUTOSTART -ErrorAction SilentlyContinue }
        else { $env:SKETCHUP_MCP_AUTOSTART = $oldAuto }
        if ($null -eq $oldPort) { Remove-Item Env:SKETCHUP_MCP_PORT -ErrorAction SilentlyContinue }
        else { $env:SKETCHUP_MCP_PORT = $oldPort }
    }
}

# 5. Wait for token file and port.
$appData = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME 'AppData\Roaming' }
$tokenPath = Join-Path $appData 'MCPforSketchUp\auth_token'
if (-not $NoLaunch) {
    Write-Step ("Waiting for token file and TCP port {0} (up to {1}s)" -f $Port, $WaitSeconds)
    $deadline = (Get-Date).AddSeconds($WaitSeconds)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        $tokenOk = Test-Path -LiteralPath $tokenPath
        $portOk = $false
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $async = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
            if ($async.AsyncWaitHandle.WaitOne(250) -and $client.Connected) {
                $client.EndConnect($async)
                $portOk = $true
            }
        } catch { $portOk = $false } finally { $client.Close() }
        if ($tokenOk -and $portOk) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) {
        Write-Warning ("SketchUp did not open port {0} within {1}s; running diagnostics" -f $Port, $WaitSeconds)
        & (Join-Path $root 'scripts\diagnose-sketchup.ps1') -Port $Port
    }
}

# 6. Optional client config update. Back up before editing; never print token.
if ($ClientConfig) {
    $configPath = [System.IO.Path]::GetFullPath($ClientConfig)
    if (-not (Test-Path -LiteralPath $tokenPath)) {
        throw ("Token file not found: {0}; launch SketchUp with the plugin once first" -f $tokenPath)
    }
    $token = (Get-Content -LiteralPath $tokenPath -Raw -Encoding UTF8).Trim()
    if (-not $token) { throw 'Token file is empty' }
    $cfg = $null
    if (Test-Path -LiteralPath $configPath) {
        $backup = "{0}.bak-{1}" -f $configPath, (Get-Date -Format 'yyyyMMdd-HHmmss')
        Copy-Item -LiteralPath $configPath -Destination $backup -Force
        Write-Step ("Backed up client config to {0}" -f $backup)
        $raw = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8
        if ($raw.Trim()) { $cfg = $raw | ConvertFrom-Json }
    } elseif (-not (Test-Path -LiteralPath (Split-Path -Parent $configPath))) {
        throw ("Client config directory does not exist: {0}" -f (Split-Path -Parent $configPath))
    }
    if (-not $cfg) { $cfg = New-Object psobject }
    if (-not $cfg.PSObject.Properties['mcpServers']) {
        $cfg | Add-Member -NotePropertyName mcpServers -NotePropertyValue (New-Object psobject) -Force
    }
    $server = [pscustomobject]@{
        command = $venvPython
        args    = @('magix-sketchup-mcp')
        env     = [pscustomobject]@{ SKETCHUP_MCP_TOKEN = $token }
    }
    $cfg.mcpServers | Add-Member -NotePropertyName sketchup -NotePropertyValue $server -Force
    $json = $cfg | ConvertTo-Json -Depth 12
    Set-Content -LiteralPath $configPath -Value $json -Encoding UTF8
    Write-Step ("Updated MCP client config: {0} (token hidden)" -f $configPath)
}

# 7. Doctor + smoke
Write-Step 'Running dev_call --doctor'
Invoke-Checked $venvPython @((Join-Path $root 'scripts\dev_call.py'), '--doctor', '--use-local-token', '--timeout', [string]$TimeoutSec) 'dev_call --doctor'

Write-Step 'Running smoke: get_model_info'
Invoke-Checked $venvPython @((Join-Path $root 'scripts\dev_call.py'), 'get_model_info', '--use-local-token', '--timeout', [string]$TimeoutSec) 'dev_call get_model_info'

Write-Step 'Quickstart complete. Temporary views: use look/get_viewport_screenshot/View.write_image, not desktop screenshots.'
Write-Host ("Token file (do not paste into chat/logs): {0}" -f $tokenPath)
