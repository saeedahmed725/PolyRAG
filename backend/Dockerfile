# ---- Stage 1: build clean Linux virtualenv with uv ----
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---- Stage 2: minimal runtime image ----
FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash polyrag

WORKDIR /app

COPY --from=builder --chown=polyrag:polyrag /app/.venv /app/.venv
COPY --chown=polyrag:polyrag app ./app
COPY --chown=polyrag:polyrag migrations ./migrations
COPY --chown=polyrag:polyrag alembic.ini ./alembic.ini

RUN mkdir -p /app/data/uploads /app/.cache/huggingface \
    && chown -R polyrag:polyrag /app/data /app/.cache

USER polyrag

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
