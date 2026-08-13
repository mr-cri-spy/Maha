# MAHA backend image (FastAPI + Celery worker share this image).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml ./
COPY backend/app ./app
COPY backend/config ./config
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic

RUN pip install --no-cache-dir .

COPY workers ./workers

RUN groupadd --system --gid 1001 maha \
    && useradd --system --uid 1001 --gid maha maha \
    && chown -R maha:maha /app
USER maha

EXPOSE 8000

# Default: run the API. The worker service overrides this command.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]