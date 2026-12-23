[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8000,
    [switch]$UseLocalSqlite
)

$ErrorActionPreference = 'Stop'
$backendDir = Join-Path $PSScriptRoot 'backend'
$envFile = Join-Path $backendDir '.env'
$pythonExe = Join-Path $backendDir 'venv\Scripts\python.exe'
$localAppData = [Environment]::GetFolderPath('LocalApplicationData')
$ollamaExe = Join-Path $localAppData 'Programs\Ollama\ollama.exe'
$hostAddress = '127.0.0.1'
$startedOllama = $false
$ollamaProcess = $null
$hadDatabaseUrl = Test-Path Env:\DATABASE_URL
$previousDatabaseUrl = $env:DATABASE_URL

if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw "Project Python environment is missing: $pythonExe. Install backend requirements into backend\venv first."
}
if (-not (Test-Path -LiteralPath $ollamaExe -PathType Leaf)) {
    $ollamaCommand = Get-Command ollama -ErrorAction SilentlyContinue
    if ($ollamaCommand) { $ollamaExe = $ollamaCommand.Source }
    else { throw 'Ollama is not installed. Install Ollama and the configured model before starting the chatbot.' }
}
if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) {
    throw "Missing backend configuration: $envFile. Create it from .env.example and configure DATABASE_URL and SECRET_KEY."
}

$listener = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
if ($listener) {
    $owners = ($listener | Select-Object -ExpandProperty OwningProcess -Unique) -join ', '
    throw "Port $Port already has a listener (PID $owners). Stop that app or run: .\run_local.ps1 -Port 8001"
}

if ($UseLocalSqlite) {
    $sqliteDbPath = Join-Path $backendDir 'legalaid_local.db'
    $sqliteDbUrl = 'sqlite:///' + $sqliteDbPath.Replace('\', '/')
    $env:DATABASE_URL = $sqliteDbUrl
    Write-Host "Using a separate local SQLite database: $sqliteDbPath"
    Write-Host 'This database starts empty; existing MySQL accounts and records are not copied.'
} else {
    $env:LEGAL_AID_ENV_FILE = $envFile
    try {
        $dbTarget = & $pythonExe -c 'import os; from dotenv import dotenv_values; from sqlalchemy.engine import make_url; values=dotenv_values(os.environ["LEGAL_AID_ENV_FILE"]); u=make_url(os.environ.get("DATABASE_URL") or values.get("DATABASE_URL") or ""); print(str(u.host or "") + "|" + str(u.port or (3306 if u.drivername.startswith("mysql") else 0)))'
    } finally {
        Remove-Item Env:\LEGAL_AID_ENV_FILE -ErrorAction SilentlyContinue
    }
    if ($LASTEXITCODE -ne 0 -or $dbTarget -notmatch '^(?<host>[^|]+)\|(?<port>\d+)$') {
        throw 'Could not read the configured database address from backend\.env.'
    }
    $databaseHost = $Matches.host
    $databasePort = [int]$Matches.port
    if ($databaseHost -notin @('127.0.0.1', 'localhost', '::1')) {
        throw "This local-only launcher requires DATABASE_URL to point to this PC. Current database host: $databaseHost"
    }
    if (-not (Test-NetConnection -ComputerName $databaseHost -Port $databasePort -InformationLevel Quiet -WarningAction SilentlyContinue)) {
        throw "Local database is not reachable at $($databaseHost):$databasePort. Start MySQL on this PC, or use .\run_local.ps1 -UseLocalSqlite for an empty local demo database."
    }
}

try {
    try {
        $ollamaTags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2
    } catch {
        $ollamaProcess = Start-Process -FilePath $ollamaExe -ArgumentList 'serve' -WindowStyle Hidden -PassThru
        $startedOllama = $true
        $ollamaTags = $null
        for ($attempt = 0; $attempt -lt 30 -and -not $ollamaTags; $attempt++) {
            Start-Sleep -Seconds 1
            try { $ollamaTags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 } catch {}
        }
        if (-not $ollamaTags) { throw 'Ollama did not become ready on 127.0.0.1:11434. Check the Ollama installation.' }
    }

    $modelName = 'llama3.2'
    $modelLine = Get-Content -LiteralPath $envFile | Where-Object { $_ -match '^\s*OLLAMA_MODEL\s*=' } | Select-Object -Last 1
    if ($modelLine) { $modelName = (($modelLine -split '=', 2)[1]).Trim().Trim('"').Trim("'") }
    $matchingModel = $ollamaTags.models | Where-Object { $_.name -eq $modelName -or $_.name -like "$modelName`:*" } | Select-Object -First 1
    if (-not $matchingModel) {
        $available = ($ollamaTags.models | ForEach-Object name) -join ', '
        throw "Configured Ollama model '$modelName' is not available. Available: $available. Pull the configured model, or update OLLAMA_MODEL in backend\.env."
    }

    $env:APP_HOST = $hostAddress
    $env:APP_PORT = [string]$Port
    $env:FRONTEND_URL = "http://$($hostAddress):$Port/site"
    $env:HF_HUB_OFFLINE = '1'
    $env:TRANSFORMERS_OFFLINE = '1'

    Write-Host "Ollama ready with $($matchingModel.name). GPU layer offload is set to automatic (-1)."
    if (-not $UseLocalSqlite) { Write-Host "Local database ready at $($databaseHost):$databasePort." }
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
        Write-Host 'NVIDIA GPU detected; Ollama will place as many model layers on it as available VRAM allows.'
        Write-Host 'After asking a question, check actual placement with: ollama ps (PROCESSOR column).'
    }
    Write-Host "Starting Legal Aid Provider on this PC: http://127.0.0.1:$Port/site/chat.html"
    Write-Host "RAG status: http://127.0.0.1:$Port/api/rag/status"
    Write-Host 'Keep this terminal open while presenting. Press Ctrl+C here to stop the backend.'
    Push-Location $backendDir
    try {
        & $pythonExe -m uvicorn main:app --host $hostAddress --port $Port
        if ($LASTEXITCODE -ne 0) { throw "Uvicorn exited with code $LASTEXITCODE." }
    } finally {
        Pop-Location
    }
} finally {
    if ($UseLocalSqlite) {
        if ($hadDatabaseUrl) { $env:DATABASE_URL = $previousDatabaseUrl }
        else { Remove-Item Env:\DATABASE_URL -ErrorAction SilentlyContinue }
    }
    if ($startedOllama -and $ollamaProcess) {
        $stillRunning = Get-Process -Id $ollamaProcess.Id -ErrorAction SilentlyContinue
        if ($stillRunning) {
            Stop-Process -Id $ollamaProcess.Id -Force -ErrorAction SilentlyContinue
            Write-Host 'Stopped the Ollama process started by this launcher.'
        }
    }
}
