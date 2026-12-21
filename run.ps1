<#
.SYNOPSIS
    Windows PowerShell task runner for CivicPulse (Makefile alternative).

.DESCRIPTION
    Provides one-command shortcuts on Windows without requiring GNU Make.
    Uses `.venv\Scripts\python.exe` when present, otherwise falls back to `python`.

.EXAMPLE
    .\run.ps1 pipeline
    .\run.ps1 test
    .\run.ps1 docker-build
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("help", "pipeline", "clean", "api", "run", "check-db", "test", "lint", "format", "docker-build", "docker-run")]
    [string]$Task = "pipeline"
)

$ErrorActionPreference = "Stop"

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$PythonExe = if (Test-Path $VenvPython) { $VenvPython } else { "python" }

function Invoke-Checked {
    param([scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

switch ($Task) {
    "help" {
        Write-Host "CivicPulse PowerShell task runner targets:"
        Write-Host "  .\run.ps1 pipeline     - Run the staged pipeline (run_pipeline.py)"
        Write-Host "  .\run.ps1 clean        - Clean every raw CSV file separately into data/validated/"
        Write-Host "  .\run.ps1 api          - Start the FastAPI server (port 8000)"
        Write-Host "  .\run.ps1 run          - Run the Week 1 pipeline stub (scripts/run_pipeline.py)"
        Write-Host "  .\run.ps1 check-db     - Verify DuckDB connectivity (scripts/check_database.py)"
        Write-Host "  .\run.ps1 test         - Run Pytest suite"
        Write-Host "  .\run.ps1 lint         - Run Ruff linter"
        Write-Host "  .\run.ps1 format       - Check Ruff formatting"
        Write-Host "  .\run.ps1 docker-build - Build Docker image (project-pipeline)"
        Write-Host "  .\run.ps1 docker-run   - Run pipeline inside Docker container"
    }
    "pipeline"     { Invoke-Checked { & $PythonExe (Join-Path $PSScriptRoot "run_pipeline.py") } }
    "clean"        { Invoke-Checked { & $PythonExe (Join-Path $PSScriptRoot "scripts\clean_csvs.py") } }
    "api"          { Invoke-Checked { & $PythonExe -m uvicorn src.api.app:app --host 0.0.0.0 --port 8000 } }
    "run"          { Invoke-Checked { & $PythonExe (Join-Path $PSScriptRoot "scripts\run_pipeline.py") } }
    "check-db"     { Invoke-Checked { & $PythonExe (Join-Path $PSScriptRoot "scripts\check_database.py") } }
    "test"         { Invoke-Checked { & $PythonExe -m pytest -v } }
    "lint"         { Invoke-Checked { & $PythonExe -m ruff check run_pipeline.py src tests scripts dashboard } }
    "format"       { Invoke-Checked { & $PythonExe -m ruff format --check run_pipeline.py src tests scripts dashboard } }
    "docker-build" { Invoke-Checked { docker build -t project-pipeline . } }
    "docker-run"   { Invoke-Checked { docker run --rm project-pipeline } }
}
