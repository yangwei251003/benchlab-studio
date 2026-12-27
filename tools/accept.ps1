# Offline validation. This command neither deploys nor sends prompts to Codex.
param([switch]$PublishDocs)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Join-Path $PSScriptRoot '..')
$oldEncoding = $env:PYTHONUTF8
$oldHome = $env:BENCHLAB_HOME
$oldPlugins = $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
$oldScale = $env:QT_SCALE_FACTOR_ROUNDING_POLICY
try {
    $env:PYTHONUTF8 = '1'
    $env:BENCHLAB_HOME = Join-Path (Get-Location) ('.check/verification-' + [guid]::NewGuid().ToString('N'))
    $env:QT_SCALE_FACTOR_ROUNDING_POLICY = 'Round'
    $python = (Resolve-Path -LiteralPath '.venv/Scripts/python.exe').Path
    & ./tools/check.ps1
    $capture = @()
    $publish = @()
    if ($PublishDocs) {
        $capture += '--publish-docs'
        $publish += '--publish'
    }
    & $python -X utf8 -X faulthandler tools/desk_check.py @capture
    if ($LASTEXITCODE) { throw 'Desktop workflows failed' }
    $boards = @()
    if ($env:BENCHLAB_TEST_TARGETS -eq 'all') { $boards += '--full' }
    & $python -X utf8 -X faulthandler tools/boards_check.py @boards
    if ($LASTEXITCODE) { throw 'Board comparison or wiring failed' }
    & $python -X utf8 -X faulthandler tools/crew_check.py @capture
    if ($LASTEXITCODE) { throw 'Team, staged delivery or observation room failed' }
    & $python -X utf8 -X faulthandler tools/io_check.py
    if ($LASTEXITCODE) { throw 'Open I/O workspace failed' }
    & $python -X utf8 -X faulthandler tools/guide_check.py
    if ($LASTEXITCODE) { throw 'Open I/O guide failed' }
    & $python -X utf8 -X faulthandler tools/showcase.py @capture
    if ($LASTEXITCODE) { throw 'Project round trips failed' }
    & $python -X utf8 -X faulthandler tools/gui_check.py --full @capture
    if ($LASTEXITCODE) { throw 'Native workspace check failed' }
    & $python -X utf8 -X faulthandler tools/orbit_check.py @capture
    if ($LASTEXITCODE) { throw '3D viewport check failed' }
    & $python -X utf8 -X faulthandler tools/production_check.py
    if ($LASTEXITCODE) { throw 'Production entry or manual failed' }
    & $python -X utf8 -X faulthandler tools/launch_check.py
    if ($LASTEXITCODE) { throw 'Application launch check failed' }
    & $python -X utf8 -X faulthandler tools/export_docs.py @publish
    if ($LASTEXITCODE) { throw 'PDF, PNG or CSV check failed' }
    if ($PublishDocs) {
        & $python -X utf8 -X faulthandler tools/field_kit.py
        if ($LASTEXITCODE) { throw 'Field pack check failed' }
    }
    Write-Output 'BENCHLAB STUDIO 3 ACCEPTANCE PASS'
} finally {
    $env:BENCHLAB_HOME = $oldHome
    $env:PYTHONUTF8 = $oldEncoding
    $env:QT_SCALE_FACTOR_ROUNDING_POLICY = $oldScale
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = $oldPlugins
    Pop-Location
}
