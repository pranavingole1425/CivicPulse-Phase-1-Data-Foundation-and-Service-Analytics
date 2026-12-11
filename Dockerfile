# CivicPulse Application Container (Python 3.11+ / 3.12 Slim)
# Default entrypoint executes the one-command pipeline (`python run_pipeline.py`).
# Use docker-compose.yml (or override CMD) to launch the FastAPI service (port 8000)
# or the Streamlit dashboard (port 8501).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    LOG_LEVEL=INFO \
    API_HOST=0.0.0.0 \
    API_PORT=8000 \
    STREAMLIT_SERVER_PORT=8501

WORKDIR /app

# Install Python dependencies first to leverage Docker layer caching
COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt

# Copy repository modules, pipeline entrypoint, and configuration structure
COPY pyproject.toml .env.example .python-version run_pipeline.py ./
COPY src ./src
COPY sql ./sql
COPY dashboard ./dashboard
COPY scripts ./scripts
COPY config ./config
COPY tests ./tests

# Ensure runtime directories exist inside the container
RUN mkdir -p /app/data/raw /app/data/staging /app/data/validated /app/data/rejected \
    /app/data/processed /app/data/warehouse /app/logs/ingestion /app/reports

EXPOSE 8000 8501

# Default command runs the one-command pipeline entrypoint
CMD ["python", "run_pipeline.py"]
