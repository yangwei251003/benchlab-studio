$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
$env:PYTHONUTF8='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$tmp = Join-Path (Get-Location) ('.check/tests_'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path '.check' | Out-Null
& .venv/Scripts/python.exe -m pytest tests -q "--basetemp=$tmp" --tb=short
if ($LASTEXITCODE) { throw 'BenchLab tests failed' }
