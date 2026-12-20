param([switch]$IncludeModels, [switch]$Database)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if ($IncludeModels) { python -m pytest tests/unit -q }
else { python -m pytest tests/unit -m 'not model' -q }
if ($LASTEXITCODE -ne 0) { throw 'Backend unit checks failed' }
if ($Database) {
    python -m alembic current
    if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect the local schema' }
    python -m alembic check
    if ($LASTEXITCODE -ne 0) { throw 'Models and migrations differ' }
    foreach ($check in @('validate_camera_map','validate_evidence','validate_calibration','validate_observation_replay')) {
        python -m "scripts.$check"
        if ($LASTEXITCODE -ne 0) { throw "Database check failed: $check" }
    }
}
git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Whitespace errors found' }
Write-Output 'Backend checks passed. This does not deploy, commit or push.'
