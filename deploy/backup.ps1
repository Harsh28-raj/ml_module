param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$compose = Join-Path $PSScriptRoot 'compose.yml'
if (Test-Path -LiteralPath $Destination) { throw 'Backup destination already exists; choose a new path.' }
New-Item -ItemType Directory -Path $Destination -ErrorAction Stop | Out-Null
$remoteDir = '/tmp/multicamera-backup-' + [guid]::NewGuid().ToString('N')
docker compose -f $compose exec -T database mkdir $remoteDir
if ($LASTEXITCODE -ne 0) { throw 'Could not create a temporary dump directory.' }
try {
    docker compose -f $compose exec -T database pg_dump -U anpr -d anpr -Fc -f "$remoteDir/database.dump"
    if ($LASTEXITCODE -ne 0) { throw 'Database dump failed.' }
    docker compose -f $compose cp "database:$remoteDir/database.dump" (Join-Path $Destination 'database.dump')
    if ($LASTEXITCODE -ne 0) { throw 'Copying database dump failed.' }
    docker compose -f $compose cp backend:/app/state (Join-Path $Destination 'state')
    if ($LASTEXITCODE -ne 0) { throw 'Copying account/job state failed.' }
} finally {
    docker compose -f $compose exec -T database rm -f "$remoteDir/database.dump"
    if ($LASTEXITCODE -ne 0) { Write-Warning "Could not remove temporary dump: $remoteDir/database.dump" }
    docker compose -f $compose exec -T database rmdir $remoteDir
    if ($LASTEXITCODE -ne 0) { Write-Warning "Could not remove temporary directory: $remoteDir" }
}
Write-Output 'Backup created. Protect it as sensitive data; restore to an isolated environment before relying on it.'
