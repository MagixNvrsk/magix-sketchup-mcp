#requires -Version 5.1
<#
.SYNOPSIS
  Build (optionally) and install the SketchUp extension into the ACTIVE or
  best valid SketchUp version without Ruby/rake.
#>
param(
    [string]$RbzPath,
    [string]$SketchUpPath,
    [switch]$NoBackup
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Resolve-SketchUpExecutable {
    param([string]$Explicit)
    if ($Explicit) {
        if (-not (Test-Path -LiteralPath $Explicit)) { throw "SketchUp.exe not found: $Explicit" }
        return (Get-Item -LiteralPath $Explicit).FullName
    }
    $running = @(Get-Process -Name 'SketchUp' -ErrorAction SilentlyContinue |
        Where-Object { $_.Path } | Select-Object -First 1)
    if ($running.Count -gt 0 -and (Test-Path -LiteralPath $running[0].Path)) {
        return $running[0].Path
    }
    $base = Join-Path $env:ProgramFiles 'SketchUp'
    $broken = @()
    $valid = @()
    if (Test-Path -LiteralPath $base) {
        foreach ($dir in (Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue |
                          Where-Object { $_.Name -like 'SketchUp *' } | Sort-Object Name -Descending)) {
            $exe = Join-Path $dir.FullName 'SketchUp\SketchUp.exe'
            if (Test-Path -LiteralPath $exe) { $valid += $exe }
            else { $broken += $dir.Name }
        }
    }
    if ($broken.Count -gt 0) {
        Write-Warning ("Incomplete SketchUp install(s) without SketchUp.exe: {0}" -f ($broken -join ', '))
    }
    if ($valid.Count -eq 0) {
        throw 'No working SketchUp.exe found. Pass -SketchUpPath or install SketchUp.'
    }
    return $valid[0]
}

$exe = Resolve-SketchUpExecutable -Explicit $SketchUpPath
$versionDir = (Get-Item -LiteralPath $exe).Directory.Parent.Name   # e.g. "SketchUp 2027"
$appData = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME 'AppData\Roaming' }
$pluginsDir = Join-Path $appData ("SketchUp\{0}\SketchUp\Plugins" -f $versionDir)
New-Item -ItemType Directory -Force -Path $pluginsDir | Out-Null

if (-not $RbzPath) {
    $python = Join-Path $root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
    $build = Join-Path $root 'scripts\build_plugin.py'
    & $python $build
    if ($LASTEXITCODE -ne 0) { throw 'scripts/build_plugin.py failed' }
    $version = (Get-Content -LiteralPath (Join-Path $root 'VERSION') -Raw -Encoding UTF8).Trim()
    $RbzPath = Join-Path $root ("mcp_for_sketchup\mcp_for_sketchup_v{0}.rbz" -f $version)
}
if (-not (Test-Path -LiteralPath $RbzPath)) { throw "RBZ not found: $RbzPath" }
$RbzPath = (Get-Item -LiteralPath $RbzPath).FullName

$oldLoader = Join-Path $pluginsDir 'mcp_for_sketchup.rb'
$oldDir = Join-Path $pluginsDir 'mcp_for_sketchup'
if (-not $NoBackup -and ((Test-Path -LiteralPath $oldLoader) -or (Test-Path -LiteralPath $oldDir))) {
    $backup = Join-Path $env:TEMP ("mcp_for_sketchup_backup_{0}" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    New-Item -ItemType Directory -Force -Path $backup | Out-Null
    if (Test-Path -LiteralPath $oldLoader) { Copy-Item -LiteralPath $oldLoader -Destination $backup -Force }
    if (Test-Path -LiteralPath $oldDir) { Copy-Item -LiteralPath $oldDir -Destination $backup -Recurse -Force }
    Write-Host ("Backup: {0}" -f $backup)
}
# Remove old loader/folder and stale signed .rbe files (mirrors Rakefile).
Get-ChildItem -LiteralPath $pluginsDir -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -in @('mcp_for_sketchup.rb', 'mcp_for_sketchup.rbe') -or $_.Name -like 'mcp_for_sketchup*.rbe' } |
    Remove-Item -Force -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $oldDir) { Remove-Item -LiteralPath $oldDir -Recurse -Force }

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($RbzPath)
try {
    foreach ($entry in $zip.Entries) {
        $dest = Join-Path $pluginsDir $entry.FullName
        if ([string]::IsNullOrEmpty($entry.Name)) {
            New-Item -ItemType Directory -Force -Path $dest | Out-Null
        } else {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
        }
    }
} finally {
    $zip.Dispose()
}
if (-not (Test-Path -LiteralPath (Join-Path $pluginsDir 'mcp_for_sketchup.rb'))) {
    throw ("Installed loader not found in {0}" -f $pluginsDir)
}
Write-Host ("Installed {0} -> {1}" -f (Split-Path -Leaf $RbzPath), $pluginsDir)
Write-Host 'Restart SketchUp, then run scripts\diagnose-sketchup.ps1 -RunDoctor to verify handshake.'
