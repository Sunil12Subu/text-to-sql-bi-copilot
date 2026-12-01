# One image for both the API and the UI: same code and same dependencies, different start
# command (set in docker-compose.yml). Build it with:  docker compose build

FROM python:3.12-slim

# uv, copied in from its official image (pinned minor version for repeatable builds)
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1) Dependencies first. These two files rarely change, so Docker caches this slow layer and
#    re-uses it when only your code changes. --frozen = install exactly what uv.lock says.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) Then only the code and files the app needs at run time (no PDFs, no tests, no secrets).
COPY src/ src/
COPY ui/ ui/
COPY warehouse/semantic/ warehouse/semantic/
COPY etl/mappings/ etl/mappings/
RUN uv sync --frozen --no-dev

# 3) Never run as root inside the container: if the app is ever broken into, the attacker
#    gets a powerless user, not the whole container.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000 8501
CMD ["uvicorn", "bi_copilot.api:app", "--host", "0.0.0.0", "--port", "8000"]
