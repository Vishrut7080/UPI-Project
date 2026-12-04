FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    UV_LINK_MODE=copy

WORKDIR /app

RUN pip install --no-cache-dir uv==0.9.18

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
COPY scripts/ scripts/
COPY eval/ eval/
COPY reports/ reports/
COPY data/SOURCES.md data/SOURCES.md
COPY data/processed/*.csv data/processed/
COPY data/processed/uci_clean.parquet data/processed/
COPY data/processed/uci_data_quality.json data/processed/uci_data_quality.json
COPY data/raw/manual/README.md data/raw/manual/README.md

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 18000

CMD ["uvicorn", "src.upi.api.app:app", "--host", "0.0.0.0", "--port", "18000"]
