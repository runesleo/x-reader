# Glama build for the x-reader MCP server (stdio transport).
# Single-stage on purpose: Glama's builder expects a plain single-stage image.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY . .
RUN pip install ".[mcp]"

# Run as an unprivileged user; the server needs no write access.
RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin mcp
USER mcp

ENTRYPOINT ["x-reader-mcp"]
