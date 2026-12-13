# EnerSyntra API (FastAPI). Also used by the one-off "setup" service for migrations and demo data.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

COPY migrations ./migrations
COPY scripts ./scripts

RUN useradd --create-home --uid 10001 enersyntra \
    && mkdir -p /data/files && chown enersyntra:enersyntra /data/files
ENV ENERSYNTRA_FILES_DIR=/data/files
USER enersyntra

EXPOSE 8000
CMD ["uvicorn", "enersyntra.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
