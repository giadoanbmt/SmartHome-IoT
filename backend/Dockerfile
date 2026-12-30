# syntax=docker/dockerfile:1
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER app
EXPOSE 8000
# Migrations are a manual step: docker compose run --rm backend alembic upgrade head
# (alembic reads DATABASE_URL, JWT_SECRET etc. from the environment; no env file is baked into the image)
# --forwarded-allow-ips=*: the login throttle keys on the client IP, which only Caddy's X-Forwarded-For carries.
# Safe here because the backend port is never published on the host: the only peers on the compose network
# that can reach :8000 are Caddy (which overwrites incoming X-Forwarded-For) and one-off `run` containers.
# Do NOT run this image with a published port or behind a proxy that passes client-supplied X-Forwarded-For.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
