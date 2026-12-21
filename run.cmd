@echo off
setlocal

set "TASK=%~1"
if "%TASK%"=="" set "TASK=pipeline"

if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

if /I "%TASK%"=="help" (
    echo CivicPulse Windows task runner targets:
    echo   run.cmd pipeline     - Run the staged pipeline ^(run_pipeline.py^)
    echo   run.cmd clean        - Clean every raw CSV file separately into data/validated/
    echo   run.cmd api          - Start the FastAPI server ^(port 8000^)
    echo   run.cmd run          - Run the Week 1 pipeline stub ^(scripts/run_pipeline.py^)
    echo   run.cmd check-db     - Verify DuckDB connectivity ^(scripts/check_database.py^)
    echo   run.cmd test         - Run Pytest suite
    echo   run.cmd lint         - Run Ruff linter
    echo   run.cmd format       - Check Ruff formatting
    echo   run.cmd docker-build - Build Docker image ^(project-pipeline^)
    echo   run.cmd docker-run   - Run pipeline inside Docker container
    exit /b 0
)
if /I "%TASK%"=="pipeline" (
    "%PYTHON_EXE%" "%~dp0run_pipeline.py"
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="clean" (
    "%PYTHON_EXE%" "%~dp0scripts\clean_csvs.py"
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="api" (
    "%PYTHON_EXE%" -m uvicorn src.api.app:app --host 0.0.0.0 --port 8000
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="run" (
    "%PYTHON_EXE%" "%~dp0scripts\run_pipeline.py"
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="check-db" (
    "%PYTHON_EXE%" "%~dp0scripts\check_database.py"
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="test" (
    "%PYTHON_EXE%" -m pytest -v
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="lint" (
    "%PYTHON_EXE%" -m ruff check run_pipeline.py src tests scripts dashboard
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="format" (
    "%PYTHON_EXE%" -m ruff format --check run_pipeline.py src tests scripts dashboard
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="docker-build" (
    docker build -t project-pipeline "%~dp0."
    exit /b %ERRORLEVEL%
)
if /I "%TASK%"=="docker-run" (
    docker run --rm project-pipeline
    exit /b %ERRORLEVEL%
)

echo Unknown task: %TASK%
exit /b 1
