FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    SEARCH_SILO_DB=/data/search_silo.db

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY search_silo /app/search_silo

# Non-root user. Only /data is writable: the SQLite file and the briefs live there.
RUN useradd --create-home --uid 10001 silo \
    && mkdir -p /data /config \
    && chown silo:silo /data
USER silo
WORKDIR /data

# The sites config is mounted at /config/sites.json at run time (see docs/DEPLOY.md).
CMD ["python", "-m", "search_silo.jobs", "--config", "/config/sites.json"]
