#requires -Version 5.1
<#
.SYNOPSIS
  Diagnose the local SketchUp + magix-sketchup-mcp installation (Windows).

.DESCRIPTION
  Read-only checks: installed plugin version, token file presence, SketchUp
  process/window visibility, TCP port and optional live MCP doctor call.
  Never prints the token.

.PARAMETER Port
  TCP port of the SketchUp plugin (default 9876).

.PARAMETER RunDoctor
  Also run scripts/dev_call.py --doctor --use-local-token.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\diagnose-sketchup.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\diagnose-sketchup.ps1 -RunDoctor
#>
param(
    [int]$Port = 9876,
    [switch]$RunDoctor
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$problems = New-Object System.Collections.Generic.List[string]

function Write-Check([string]$Name, [bool]$Ok, [string]$Detail) {
    $state = if ($Ok) { 'OK' } else { 'WARN' }
    Write-Host ("[{0}] {1}: {2}" -f $state, $Name, $Detail)
    if (-not $Ok) { $script:problems.Add($Name) | Out-Null }
}

$appData = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME 'AppData\Roaming' }
$tokenPath = Join-Path $appData 'MCPforSketchUp\auth_token'
$pluginsBase = Join-Path $appData 'SketchUp'
$versionDirs = @()
$brokenSketchUp = @()
if (Test-Path -LiteralPath $pluginsBase) {
    foreach ($d in (Get-ChildItem -LiteralPath $pluginsBase -Directory -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -like 'SketchUp *' } | Sort-Object Name -Descending)) {
        $pdir = Join-Path $d.FullName 'SketchUp\Plugins'
        if (-not (Test-Path -LiteralPath $pdir)) { continue }
        $exe = Join-Path (Join-Path (Join-Path $env:ProgramFiles 'SketchUp') $d.Name) 'SketchUp\SketchUp.exe'
        $hasExe = Test-Path -LiteralPath $exe
        if (-not $hasExe) { $brokenSketchUp += $d.Name }
        $versionDirs += [pscustomobject]@{ Name = $d.Name; Plugins = $pdir; Exe = $exe; HasExe = $hasExe }
    }
}
$runningExe = $null
$runningProc = @(Get-Process -Name 'SketchUp' -ErrorAction SilentlyContinue |
                 Where-Object { $_.Path } | Select-Object -First 1)
if ($runningProc.Count -gt 0) { $runningExe = $runningProc[0].Path }
$active = $null
if ($runningExe) {
    $runningVersion = (Get-Item -LiteralPath $runningExe).Directory.Parent.Name
    $active = $versionDirs | Where-Object { $_.Name -eq $runningVersion } | Select-Object -First 1
}
if (-not $active) { $active = $versionDirs | Where-Object { $_.HasExe } | Select-Object -First 1 }
if (-not $active) { $active = $versionDirs | Select-Object -First 1 }
$pluginDirs = @()
if ($active) { $pluginDirs += $active.Plugins }
$pluginDirs += @($versionDirs | Where-Object { -not $active -or $_.Plugins -ne $active.Plugins } |
                  ForEach-Object { $_.Plugins })
if ($brokenSketchUp.Count -gt 0) {
    Write-Host ("WARNING: incomplete SketchUp install(s) without SketchUp.exe: {0}" -f ($brokenSketchUp -join ', '))
}
if ($active) {
    Write-Host ("active SketchUp target: {0} (SketchUp.exe present={1})" -f $active.Name, $active.HasExe)
}

Write-Host "magix-sketchup-mcp diagnostics"
Write-Host ("repo: {0}" -f $root)

# Token file: existence only, never content.
if (Test-Path -LiteralPath $tokenPath) {
    $tokenSize = (Get-Item -LiteralPath $tokenPath).Length
    Write-Check 'token file' $true ("{0} ({1} bytes)" -f $tokenPath, $tokenSize)
} else {
    Write-Check 'token file' $false ("not found: {0} (start SketchUp once with the plugin installed)" -f $tokenPath)
}

# Installed plugin (newest SketchUp folder first).
$loader = $null
foreach ($dir in $pluginDirs) {
    $candidate = Join-Path $dir 'mcp_for_sketchup.rb'
    if (Test-Path -LiteralPath $candidate) {
        $loader = $candidate
        break
    }
}
if ($loader) {
    $version = 'unknown'
    $line = Select-String -LiteralPath $loader -Pattern "ext\.version\s*=\s*'([^']+)'" -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($line -and $line.Matches.Count -gt 0) { $version = $line.Matches[0].Groups[1].Value }
    $pluginDir = Split-Path -Parent $loader
    $hasLoft = Test-Path -LiteralPath (Join-Path $pluginDir 'mcp_for_sketchup\handlers\loft.rb')
    Write-Check 'plugin installed' $true ("{0} (version {1}; handlers/loft.rb={2})" -f $pluginDir, $version, $hasLoft)
} else {
    Write-Check 'plugin installed' $false "mcp_for_sketchup.rb not found in %APPDATA%\SketchUp\SketchUp *\SketchUp\Plugins"
}

# SketchUp process and window visibility. A hidden window answers MCP but
# cannot render its viewport; do not try to repair it with ShowWindow after
# the OpenGL context was created - relaunch visibly instead.
$procs = @(Get-Process -Name 'SketchUp' -ErrorAction SilentlyContinue)
if ($procs.Count -eq 0) {
    Write-Check 'SketchUp process' $false 'not running'
} else {
    if (-not ('McpWindowProbe' -as [type])) {
        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class McpWindowProbe {
    [DllImport("user32.dll")]
    public static extern bool IsWindowVisible(IntPtr hWnd);
}
"@
    }
    foreach ($p in $procs) {
        $handle = [IntPtr]$p.MainWindowHandle
        $visible = $false
        if ($handle -ne [IntPtr]::Zero) {
            try { $visible = [McpWindowProbe]::IsWindowVisible($handle) } catch { $visible = $false }
        }
        $title = $p.MainWindowTitle
        if ($handle -eq [IntPtr]::Zero -or -not $visible) {
            Write-Check ("SketchUp pid {0}" -f $p.Id) $false ("hidden or no main window (handle={0}, visible={1}, title='{2}') - close it and start SketchUp visibly: Start-Process SketchUp.exe -WindowStyle Normal" -f $handle, $visible, $title)
        } else {
            Write-Check ("SketchUp pid {0}" -f $p.Id) $true ("visible window: '{0}'" -f $title)
        }
    }
}

# TCP port.
$portOpen = $false
$client = New-Object System.Net.Sockets.TcpClient
try {
    $async = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
    if ($async.AsyncWaitHandle.WaitOne(1000) -and $client.Connected) {
        $client.EndConnect($async)
        $portOpen = $true
    }
} catch {
    $portOpen = $false
} finally {
    $client.Close()
}
Write-Check ("TCP 127.0.0.1:{0}" -f $Port) $portOpen $(if ($portOpen) { 'open' } else { 'closed (start the server: Extensions -> MCP Server -> Start Server, or enable auto-start / SKETCHUP_MCP_AUTOSTART=1)' })

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = $null
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $python = $cmd.Source }
}
if ($RunDoctor) {
    if (-not $python) {
        Write-Check 'dev_call doctor' $false 'Python not found (.venv\Scripts\python.exe or python)'
    } else {
        Write-Host '--- dev_call.py --doctor ---'
        $doctorArgs = @((Join-Path $root 'scripts\dev_call.py'), '--doctor', '--use-local-token')
        & $python @doctorArgs
        $code = $LASTEXITCODE
        Write-Check 'dev_call doctor' ($code -eq 0) ("exit code {0}" -f $code)
    }
}

if ($problems.Count -gt 0) {
    Write-Host ("Summary: {0} warning(s): {1}" -f $problems.Count, ($problems -join ', '))
    exit 1
}
Write-Host 'Summary: all checks passed'
exit 0
