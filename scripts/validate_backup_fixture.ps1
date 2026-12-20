$ErrorActionPreference = 'Stop'
$id = [guid]::NewGuid().ToString('N')
$project = "mcbackup$id"
$db = "$project-db"
$backend = "$project-backend"
$restore = "$project-restore"
$root = Join-Path ([System.IO.Path]::GetTempPath()) $project
$destination = Join-Path $root 'backup'
$created = @()
$rootCreated = $false
$env:COMPOSE_PROJECT_NAME = $project
$env:DB_PASSWORD = 'synthetic-only'
$env:SITE_DOMAIN = 'example.invalid'
function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed (exit $LASTEXITCODE)." }
}
function Wait-Database($name) {
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        & docker exec $name pg_isready -U anpr -d anpr *> $null
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep -Seconds 1
    }
    throw 'Synthetic database did not become ready.'
}
try {
    New-Item -ItemType Directory -Path $root -ErrorAction Stop | Out-Null
    $rootCreated = $true
    Invoke-Docker run -d --pull never --network none --name $db --label "com.docker.compose.project=$project" --label 'com.docker.compose.service=database' --label 'com.docker.compose.config-hash=fixture' --label 'com.docker.compose.container-number=1' --label 'com.docker.compose.oneoff=False' -e POSTGRES_USER=anpr -e POSTGRES_DB=anpr -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:pg16 | Out-Null
    $created += $db
    Invoke-Docker run -d --pull never --network none --name $backend --label "com.docker.compose.project=$project" --label 'com.docker.compose.service=backend' --label 'com.docker.compose.config-hash=fixture' --label 'com.docker.compose.container-number=1' --label 'com.docker.compose.oneoff=False' --entrypoint sleep pgvector/pgvector:pg16 infinity | Out-Null
    $created += $backend
    Wait-Database $db
    Invoke-Docker exec $db psql -U anpr -d anpr -v ON_ERROR_STOP=1 -c "CREATE TABLE fixture_marker (value text NOT NULL); INSERT INTO fixture_marker VALUES ('synthetic-backup-marker');" | Out-Null
    Invoke-Docker exec $backend sh -c 'mkdir -p /app/state && printf synthetic-state-marker > /app/state/fixture.txt'
    & (Join-Path $PSScriptRoot '../deploy/backup.ps1') -Destination $destination
    Copy-Item -LiteralPath (Join-Path $destination 'state') -Destination (Join-Path $root 'restored-state') -Recurse
    if ((Get-Content -Raw -LiteralPath (Join-Path $root 'restored-state/fixture.txt')) -ne 'synthetic-state-marker') { throw 'State fixture differs after restore.' }
    Invoke-Docker run -d --pull never --network none --name $restore -e POSTGRES_USER=anpr -e POSTGRES_DB=anpr -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:pg16 | Out-Null
    $created += $restore
    Wait-Database $restore
    Invoke-Docker cp (Join-Path $destination 'database.dump') "${restore}:/tmp/fixture.dump"
    Invoke-Docker exec $restore pg_restore -U anpr -d anpr --exit-on-error /tmp/fixture.dump
    $value = Invoke-Docker exec $restore psql -U anpr -d anpr -t -A -c 'SELECT value FROM fixture_marker'
    if ($value.Trim() -ne 'synthetic-backup-marker') { throw 'Database fixture differs after restore.' }
    Write-Output 'Synthetic database restore and state backup passed; application compatibility and rollback were not tested.'
} finally {
    foreach ($container in $created) {
        & docker rm -f $container *> $null
        if ($LASTEXITCODE -ne 0) { Write-Warning "Could not remove synthetic container $container" }
    }
    if ($rootCreated -and (Test-Path -LiteralPath $root)) { Remove-Item -LiteralPath $root -Recurse -Force }
}
