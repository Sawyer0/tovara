FROM python:3.12-slim AS builder

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
COPY packages/ ./packages/

RUN uv sync --frozen --no-dev

FROM python:3.12-slim

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH"
ENV DATA_DIR="/data"

RUN useradd --create-home --shell /usr/sbin/nologin tovara \
    && mkdir -p /data \
    && chown -R tovara:tovara /data /app

COPY --from=builder /app/.venv /app/.venv
COPY config/ ./config/
COPY packages/ ./packages/
COPY services/ ./services/
COPY scripts/ ./scripts/

USER tovara

EXPOSE 8080

CMD ["uvicorn", "scripts.run_sprite_server:create_live_sprite_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]
