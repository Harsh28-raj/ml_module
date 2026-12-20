$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop before running this script.' }
$exists = docker ps -a --filter 'name=^/multicamera-validation-db$' --format '{{.Names}}'
if ($exists) {
    docker start multicamera-validation-db | Out-Null
} else {
    docker run -d --name multicamera-validation-db -e POSTGRES_PASSWORD=local_validation_only -e POSTGRES_DB=anpr_validation -p 127.0.0.1:55432:5432 pgvector/pgvector:pg16 | Out-Null
}
if ($LASTEXITCODE -ne 0) { throw 'Could not start the local database.' }
$env:DATABASE_URL = 'postgresql+asyncpg://postgres:local_validation_only@127.0.0.1:55432/anpr_validation'
$ready = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    docker exec multicamera-validation-db pg_isready -U postgres -d anpr_validation | Out-Null
    if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    Start-Sleep -Seconds 1
}
if (-not $ready) { throw 'Database did not become ready.' }
python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
