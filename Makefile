# CivicPulse – Cross-Platform Task Runner
# GNU Make configuration for running the one-command pipeline, database health check,
# tests, linter, formatter, and Docker commands.
#
# Windows fallback (when GNU Make is not installed):
#   .\.venv\Scripts\python.exe run_pipeline.py
#   or use the PowerShell task runner: .\run.ps1 pipeline

ifeq ($(OS),Windows_NT)
    ifneq ($(wildcard .venv/Scripts/python.exe),)
        PYTHON ?= .venv/Scripts/python.exe
    else
        PYTHON ?= python
    endif
else
    ifneq ($(wildcard .venv/bin/python),)
        PYTHON ?= .venv/bin/python
    else
        PYTHON ?= python3
    endif
endif

.PHONY: help pipeline clean api run check-db test lint format docker-build docker-run

help:
	@echo "CivicPulse Makefile targets:"
	@echo "  make pipeline     - Run the full staged pipeline (run_pipeline.py)"
	@echo "  make clean        - Clean every raw CSV file separately into data/validated/"
	@echo "  make api          - Start the FastAPI REST server (uvicorn src.api.app:app)"
	@echo "  make run          - Run the Week 1 pipeline stub (scripts/run_pipeline.py)"
	@echo "  make check-db     - Verify DuckDB connectivity (scripts/check_database.py)"
	@echo "  make test         - Run Pytest suite"
	@echo "  make lint         - Run Ruff linter"
	@echo "  make format       - Check Ruff formatting"
	@echo "  make docker-build - Build CivicPulse Docker image (project-pipeline)"
	@echo "  make docker-run   - Run pipeline inside Docker container"

pipeline:
	"$(PYTHON)" run_pipeline.py

clean:
	"$(PYTHON)" scripts/clean_csvs.py

api:
	"$(PYTHON)" -m uvicorn src.api.app:app --host 0.0.0.0 --port 8000

run:
	"$(PYTHON)" scripts/run_pipeline.py

check-db:
	"$(PYTHON)" scripts/check_database.py

test:
	"$(PYTHON)" -m pytest -v

lint:
	"$(PYTHON)" -m ruff check run_pipeline.py src tests scripts dashboard

format:
	"$(PYTHON)" -m ruff format --check run_pipeline.py src tests scripts dashboard

docker-build:
	docker build -t project-pipeline .

docker-run:
	docker run --rm project-pipeline
