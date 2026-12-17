# Same base image as parla and fitness, so Docker on hub stores the Python layers only once.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Dependencies first (cached layer), then the app itself.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY comicdb ./comicdb
RUN uv sync --locked --no-dev

RUN useradd --create-home comicdb && mkdir /data && chown comicdb /data
USER comicdb

ENV COMICDB_HOST=0.0.0.0 \
    COMICDB_PORT=7880 \
    COMICDB_DATA_DIR=/data

EXPOSE 7880
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7880/healthz')"

CMD ["comicdb"]
