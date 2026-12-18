#Requires -Version 5.1
<#
.SYNOPSIS
  Syncs The Tarot Club Antigravity plugin from this repository into your global
  Antigravity plugins directory (%USERPROFILE%\.gemini\config\plugins\tarot-club).
#>
param(
  [string]$Destination = (Join-Path $env:USERPROFILE '.gemini\config\plugins\tarot-club')
)

$ErrorActionPreference = 'Stop'
$Source = Join-Path (Split-Path -Parent $PSScriptRoot) 'plugin'

if (-not (Test-Path -LiteralPath (Join-Path $Source 'plugin.json'))) {
  throw "Plugin source not found at $Source"
}

New-Item -ItemType Directory -Path $Destination -Force | Out-Null

# Overwrite files in-place instead of deleting the whole directory (avoids Windows file-watcher locks).
Get-ChildItem -Path $Source -Recurse -File | Where-Object { $_.FullName -notmatch '__pycache__' } | ForEach-Object {
  $rel = $_.FullName.Substring($Source.Length + 1)
  $target = Join-Path $Destination $rel
  $targetDir = Split-Path -Parent $target
  if (-not (Test-Path -LiteralPath $targetDir)) {
    New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
  }
  Copy-Item -LiteralPath $_.FullName -Destination $target -Force
}

Write-Host "Installed The Tarot Club plugin to: $Destination"
Write-Host "Toggle or inspect it in Antigravity Customizations / Plugins."
