FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY --from=uv /uv /uvx /bin/
COPY pyproject.toml uv.lock README.md ./
COPY backend ./backend
COPY algorithms ./algorithms
COPY contracts ./contracts
COPY evaluation ./evaluation

RUN uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000

CMD ["uvicorn", "coframe_backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
