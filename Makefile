# CivicPulse – Week 1 Task Runner
# Cross-platform GNU Make configuration for running the pipeline stub,
# database health check, tests, linter, and Docker commands.
#
# Windows fallback (when GNU Make is not installed):
#   .\.venv\Scripts\python.exe scripts\run_pipeline.py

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

.PHONY: help run check-db test lint format docker-build docker-run

help:
	@echo "CivicPulse Makefile targets:"
	@echo "  make run          - Run the Week 1 pipeline stub (scripts/run_pipeline.py)"
	@echo "  make check-db     - Verify DuckDB connectivity (scripts/check_database.py)"
	@echo "  make test         - Run Pytest suite"
	@echo "  make lint         - Run Ruff linter"
	@echo "  make format       - Check Ruff formatting"
	@echo "  make docker-build - Build CivicPulse Docker image"
	@echo "  make docker-run   - Run pipeline stub inside Docker container"

run:
	"$(PYTHON)" scripts/run_pipeline.py

check-db:
	"$(PYTHON)" scripts/check_database.py

test:
	"$(PYTHON)" -m pytest -v

lint:
	"$(PYTHON)" -m ruff check src tests scripts dashboard

format:
	"$(PYTHON)" -m ruff format --check src tests scripts dashboard

docker-build:
	docker build -t civicpulse:week1 .

docker-run:
	docker run --rm civicpulse:week1 python scripts/run_pipeline.py
