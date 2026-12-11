"""CivicPulse REST API package (FastAPI + Uvicorn)."""

from src.api.app import app, create_app

__all__ = ["app", "create_app"]
