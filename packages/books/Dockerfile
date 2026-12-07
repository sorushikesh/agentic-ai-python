# The books service. Build from the repository root, since it needs the workspace lockfile:
#   docker build -f packages/books/Dockerfile .
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS build

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, in their own layer, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
COPY packages/books/pyproject.toml packages/books/README.md packages/books/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-workspace --package books

COPY packages/books packages/books
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --package books


FROM python:3.13-slim-bookworm

RUN useradd --create-home --uid 10001 books
COPY --from=build --chown=books:books /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    FLASK_APP=books \
    GUNICORN_CMD_ARGS="--bind=0.0.0.0:8000 --workers=2 --threads=4 --access-logfile=-"
USER books
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"]

# Apply pending migrations, then serve the WSGI app with Gunicorn (never the Flask dev server).
CMD ["sh", "-c", "books migrate && exec gunicorn 'books:create_app()'"]
