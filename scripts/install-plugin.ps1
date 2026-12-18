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

if (Test-Path -LiteralPath $Destination) {
  Remove-Item -LiteralPath $Destination -Recurse -Force
}

New-Item -ItemType Directory -Path $Destination -Force | Out-Null
Copy-Item -Path (Join-Path $Source '*') -Destination $Destination -Recurse -Force

# Clean any __pycache__ folders so the installed bundle stays tidy
Get-ChildItem -Path $Destination -Directory -Recurse -Filter '__pycache__' -ErrorAction SilentlyContinue |
  Remove-Item -Recurse -Force

Write-Host "Installed The Tarot Club plugin to: $Destination"
Write-Host "Toggle or inspect it in Antigravity Customizations / Plugins."
