#Requires -Version 5.1
# Existing Git, Node, Codex and Claude installations are reused. Nothing is installed.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$node = Get-Command node.exe -ErrorAction Stop
& $node.Source --version
& $node.Source bin/relay.mjs init
if ($LASTEXITCODE -ne 0) { throw 'Setup stopped; review the error above.' }
& $node.Source bin/relay.mjs doctor
Write-Host 'Review diagnostics, then use Start-Relay.cmd. For the simulation use Start-Demo.cmd.'
