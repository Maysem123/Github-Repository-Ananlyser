# setup.ps1 - Set up the GitHub Repository Analyzer development environment
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $ProjectRoot

Write-Host ""
Write-Host "=== GitHub Repository Analyzer - Setup ===" -ForegroundColor Cyan
Write-Host ""

# 1. Python virtual environment
$VenvPath = Join-Path $ProjectRoot "backend\.venv"
$PipExe   = Join-Path $VenvPath "Scripts\pip.exe"
$PyExe    = Join-Path $VenvPath "Scripts\python.exe"

if (-not (Test-Path $VenvPath)) {
    Write-Host "[1/4] Creating Python virtual environment..." -ForegroundColor Yellow
    python -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to create venv"
        exit 1
    }
    Write-Host "      Created at $VenvPath" -ForegroundColor Green
} else {
    Write-Host "[1/4] Virtual environment already exists." -ForegroundColor Green
}

# 2. Install backend dependencies
Write-Host "[2/4] Installing backend dependencies..." -ForegroundColor Yellow
& $PipExe install -e "$ProjectRoot\backend[dev,lint]"
if ($LASTEXITCODE -ne 0) {
    Write-Error "Dependency install failed"
    exit 1
}
Write-Host "      Backend dependencies installed." -ForegroundColor Green

# 3. Frontend dependencies & build
Write-Host "[3/4] Installing frontend dependencies and building UI..." -ForegroundColor Yellow
$FrontendDir = Join-Path $ProjectRoot "frontend"
if (Test-Path $FrontendDir) {
    Push-Location $FrontendDir
    try {
        & npm.cmd install
        & npm.cmd run build
        Write-Host "      Frontend build complete." -ForegroundColor Green
    } catch {
        Write-Host "      Frontend build note: npm.cmd was skipped or encountered an error." -ForegroundColor Yellow
    } finally {
        Pop-Location
    }
}

# 4. Pull Ollama models
Write-Host "[4/4] Checking Ollama and models..." -ForegroundColor Yellow

$OllamaRunning = $false
try {
    $null = Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -TimeoutSec 3 -ErrorAction Stop
    $OllamaRunning = $true
} catch {
    Write-Host "      Ollama is not running. Start Ollama and run: ollama pull qwen2.5-coder:3b" -ForegroundColor Yellow
}

if ($OllamaRunning) {
    $models = @("qwen2.5-coder:3b", "nomic-embed-text")
    foreach ($model in $models) {
        Write-Host "      Checking $model ..." -ForegroundColor Yellow
        ollama pull $model
        if ($LASTEXITCODE -eq 0) {
            Write-Host "      $model OK" -ForegroundColor Green
        } else {
            Write-Host "      $model pull skipped or failed" -ForegroundColor Yellow
        }
    }
}

Write-Host ""
Write-Host "=== Setup Complete ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "To start the application:" -ForegroundColor White
Write-Host "  backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload" -ForegroundColor Green
Write-Host "Then open: http://localhost:8000 in your browser." -ForegroundColor White
Write-Host ""
