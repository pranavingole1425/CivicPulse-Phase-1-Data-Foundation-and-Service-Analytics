# CivicPulse Base Application Container (Week 1 Setup)
# Note: Full pipeline and dashboard features are planned for upcoming milestones.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    LOG_LEVEL=INFO \
    STREAMLIT_SERVER_PORT=8501

WORKDIR /app

# Install Python dependencies first to leverage Docker layer caching
COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt

# Copy repository modules and configuration structure
COPY pyproject.toml .env.example ./
COPY src ./src
COPY sql ./sql
COPY dashboard ./dashboard
COPY scripts ./scripts
COPY config ./config
COPY tests ./tests

# Ensure runtime directories exist inside the container
RUN mkdir -p /app/data/raw /app/data/staging /app/data/validated /app/data/rejected \
    /app/data/processed /app/data/warehouse /app/logs/ingestion /app/reports

EXPOSE 8501

# Default command runs the placeholder Streamlit app; override in compose/CLI for batch scripts
CMD ["streamlit", "run", "dashboard/app.py", "--server.port=8501", "--server.address=0.0.0.0"]
