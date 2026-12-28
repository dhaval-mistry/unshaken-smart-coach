# Sets up UNShaken Smart Coach on a new Windows computer.
#
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#
# Guide: docs/setup/README.md
# Safe to run again: it skips what is done. Run it again after "git pull" too.
# It stops if it finds settings or a database that it did not make.

$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)

$MadeByUs = '# Made by scripts/setup.ps1'
$Container = 'unshaken-postgres'
$Volume = 'unshaken-smart-coach_postgres_data'
$AppAddress = 'https://localhost:8443'
$Private = Join-Path $env:USERPROFILE '.unshaken'
$AuthFile = Join-Path $Private 'authentication.local.json'
$Pictures = Join-Path $Private 'exercise-pictures'

function Write-Step($Text) { Write-Host "`n== $Text" -ForegroundColor Cyan }
function Stop-Setup($Text) { Write-Host "`nStopped. $Text" -ForegroundColor Yellow; exit 1 }
function Assert-Worked($Text) { if ($LASTEXITCODE -ne 0) { Stop-Setup $Text } }

function New-Password {
    $bytes = New-Object byte[] 24
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    # Letters and numbers only, so it is safe inside a database address.
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

function Read-Settings {
    $found = @{}
    foreach ($line in [IO.File]::ReadAllLines("$PWD\.env")) {
        if ($line -match '^([A-Z_]+)=(.*)$') { $found[$Matches[1]] = $Matches[2].Trim('"') }
    }
    return $found
}

function Test-PortFree($Port) {
    return -not (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

# Runs one command in the API image as the database administrator.
# The address goes through the environment, so the password is never shown.
# Docker must not read the keyboard, or it takes the answer to our next question.
function Invoke-AsAdmin([string[]]$Options, [string[]]$Command) {
    $env:DATABASE_URL = "postgresql://$($Settings.POSTGRES_USER):$($Settings.POSTGRES_PASSWORD)@postgres:5432/$($Settings.POSTGRES_DB)"
    try { docker compose run --rm --no-deps -T --interactive=false -e DATABASE_URL @Options backend @Command }
    finally { Remove-Item Env:DATABASE_URL }
}

function Invoke-Sql($Sql) {
    $OutputEncoding = [Text.Encoding]::ASCII
    $Sql | docker compose exec -T postgres psql -X -q -t -A -v ON_ERROR_STOP=1 -U $Settings.POSTGRES_USER -d $Settings.POSTGRES_DB
}


Write-Step '1 of 7  Checking your computer'
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Stop-Setup 'Install Docker Desktop first: https://www.docker.com/products/docker-desktop/' }
docker version --format 'Docker {{.Server.Version}}'
Assert-Worked 'Start Docker Desktop, wait until it is ready, then run this again.'
docker compose version
Assert-Worked 'Update Docker Desktop, then run this again.'

$firstRun = -not (Test-Path .env)
if ($firstRun) {
    if (docker ps -aq --filter "name=^/$Container$") { Stop-Setup "A container named $Container already exists, but there is no .env file. Nothing was changed. See 'If something goes wrong' in the guide." }
    if (docker volume ls -q --filter "name=^$Volume$") { Stop-Setup "A database from an earlier setup already exists, but there is no .env file. Nothing was changed. See 'If something goes wrong' in the guide." }
    foreach ($port in 5432, 8443) {
        if (-not (Test-PortFree $port)) { Stop-Setup "Another program uses port $port. Close it, then run this again." }
    }
} elseif ([IO.File]::ReadAllLines("$PWD\.env") -notcontains $MadeByUs) {
    Stop-Setup 'You already have a .env file that this script did not make. Nothing was changed.'
}


Write-Step '2 of 7  Google sign-in'
New-Item -ItemType Directory -Force $Private | Out-Null
if (Test-Path $AuthFile) {
    Write-Host "Using $AuthFile"
} else {
    Write-Host 'Paste the two values from your Google sign-in client. The guide shows how to make one.'
    $clientId = (Read-Host 'Client ID').Trim()
    if ($clientId -notmatch '^[A-Za-z0-9._-]+\.apps\.googleusercontent\.com$') { Stop-Setup 'A client ID ends with .apps.googleusercontent.com' }
    $hidden = Read-Host 'Client secret (hidden while you type)' -AsSecureString
    $secret = (New-Object Net.NetworkCredential('', $hidden)).Password.Trim()
    if (-not $secret) { Stop-Setup 'The client secret is empty.' }
    $json = [ordered]@{ origin = $AppAddress; google_client_id = $clientId; google_client_secret = $secret } | ConvertTo-Json
    [IO.File]::WriteAllText($AuthFile, $json)
    Write-Host "Saved in $AuthFile. Never share this file."
}


Write-Step '3 of 7  Private settings'
if ($firstRun) {
    $appPassword = New-Password
    $values = @{
        POSTGRES_PASSWORD              = New-Password
        BACKEND_CONTAINER_DATABASE_URL = "postgresql://usc_runtime:$appPassword@postgres:5432/unshaken_smart_coach"
        USC_LOCAL_AUTH_FILE            = '"' + $AuthFile.Replace('\', '/') + '"'
        USC_EXERCISE_PICTURES          = '"' + $Pictures.Replace('\', '/') + '"'
    }
    $lines = foreach ($line in [IO.File]::ReadAllLines("$PWD\.env.example")) {
        if ($line -match '^([A-Z_]+)=' -and $values.ContainsKey($Matches[1])) { "$($Matches[1])=$($values[$Matches[1]])" } else { $line }
    }
    [IO.File]::WriteAllLines("$PWD\.env", [string[]](@($MadeByUs) + $lines))
    Write-Host 'Made .env with new passwords. Never share this file.'
} else {
    Write-Host 'Using your .env file.'
}
$Settings = Read-Settings
if ($Settings.BACKEND_CONTAINER_DATABASE_URL -notmatch '^postgresql://usc_runtime:([0-9a-f]{48})@') { Stop-Setup 'BACKEND_CONTAINER_DATABASE_URL in .env was changed by hand, so this script cannot continue.' }
$appPassword = $Matches[1]
New-Item -ItemType Directory -Force $Pictures | Out-Null


Write-Step '4 of 7  Building the app (the first time takes a few minutes)'
docker compose build
Assert-Worked 'The build failed. Read the message above, then run this again.'


Write-Step '5 of 7  Database'
docker compose up -d --wait postgres
Assert-Worked 'The database did not start.'
$plan = (Invoke-AsAdmin @() @('unshaken-db', 'plan')) -join "`n"
if ($plan -notmatch '"current_revision": "([^"]+)"') { Stop-Setup 'The database could not be read.' }
$version = $Matches[1]
if ($plan -match '"planned_migrations": \[\]') {
    Write-Host 'The tables are up to date.'
} else {
    if ($version -ne 'base') {
        Write-Host 'Your database needs an update. Your data stays, but an update cannot always be undone.'
        Write-Host 'To make a backup first, answer n and see docs/setup/develop.md'
        if ((Read-Host 'Update it now? (y/n)') -ne 'y') { Stop-Setup 'The database was not changed.' }
    }
    if ($plan -notmatch 'Target confirmation token: (\w+)') { Stop-Setup 'The database could not be read.' }
    Invoke-AsAdmin @() @('unshaken-db', 'upgrade', '--approve-target', $Matches[1]) | Select-Object -Last 1
    Assert-Worked 'The tables could not be made.'
}
# If this fails, PostgreSQL must not write the password in its log.
Invoke-Sql ((Get-Content scripts/app-login.sql -Raw) + "`nSET log_min_error_statement = panic;`nALTER ROLE usc_runtime PASSWORD '$appPassword';`n")
Assert-Worked 'The app login could not be made.'
Write-Host 'The app login is ready.'


Write-Step '6 of 7  Exercises and pictures'
$exercisesReady = $true
$count = Invoke-Sql 'SELECT count(*) FROM provider_exercises;'
Assert-Worked 'The exercises could not be counted.'
if ([int]"$count".Trim() -gt 0) {
    Write-Host "$("$count".Trim()) exercises are already there."
} else {
    Write-Host 'Downloading about 160 MB. If it stops, run this script again and it continues.'
    docker run --rm -v "$PWD\backend\scripts:/code:ro" -v "${Pictures}:/out" python:3.12-slim sh -c 'pip install -q --root-user-action=ignore --disable-pip-version-check pillow==12.* && python /code/convert_open_exercises.py /out'
    if ($LASTEXITCODE -eq 0) {
        Invoke-AsAdmin @('-v', "${Pictures}:/pictures:ro") @('python', '-m', 'app.exercise_import', '/pictures/open-exercises.json', '--save') | Select-Object -Last 1
    }
    $exercisesReady = $LASTEXITCODE -eq 0
    if ($exercisesReady) { Write-Host 'The exercises and 3 basic templates are ready.' }
    else { Write-Host 'The exercises could not be loaded. Read the message above. The app starts without them.' -ForegroundColor Yellow }
}


Write-Step '7 of 7  Starting the app'
docker compose up -d --wait
Assert-Worked 'The app did not start. See what it says: docker compose logs'
$null | docker compose exec -T backend python -c "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health/ready')"
Assert-Worked 'The app cannot read the database. See what it says: docker compose logs backend'

$certificateFile = Join-Path $Private 'local-certificate.crt'
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt $certificateFile
Assert-Worked 'The certificate could not be copied.'
$certificate = New-Object Security.Cryptography.X509Certificates.X509Certificate2 $certificateFile
if (-not (Test-Path "Cert:\CurrentUser\Root\$($certificate.Thumbprint)")) {
    Write-Host "`nYour browser does not know this app's local certificate yet."
    Write-Host 'If you trust it, sites signed by this app on this computer open without a warning.'
    if ((Read-Host 'Trust it for your Windows user? (y/n)') -eq 'y') {
        Write-Host 'Windows now asks you to confirm.'
        try { Import-Certificate -FilePath $certificateFile -CertStoreLocation Cert:\CurrentUser\Root | Out-Null }
        catch { Write-Host 'Not trusted. Your browser will show a warning.' }
    } else {
        Write-Host 'Not trusted. Your browser will show a warning.'
    }
}

Write-Host "`nReady. Open $AppAddress and sign in with Google." -ForegroundColor Green
if (-not $exercisesReady) { Write-Host 'The exercises are still missing. Run this script again later.' -ForegroundColor Yellow }
Write-Host 'Stop the app:   docker compose stop'
Write-Host 'Start it again: docker compose up -d'
