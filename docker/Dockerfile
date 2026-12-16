# The two Python images, one per target: `api`, the default, and `mcp`. From the project root:
#   docker build -f docker/Dockerfile -t dummy-user-manager:local .
#   docker build -f docker/Dockerfile --target mcp -t dummy-user-manager-mcp:local .
#
# Base images are pinned by tag and digest; Dependabot updates both. The CI "python-versions" job
# reads the Python minor from the "FROM python:X.Y-slim" line below, so keep that shape.
FROM ghcr.io/astral-sh/uv:0.13.16@sha256:492bbd8e3e2c99944a4c1d7b27710e89394d969552b744997797029223094c09 AS uv

FROM python:3.15-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS base

WORKDIR /app

# A non-root user with a fixed UID/GID, the ones the Helm chart runs as
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin appuser

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock README.md ./

# Run from the virtual environment, not through `uv run`: nothing is written at startup, so the
# container also works with a read-only root filesystem (as in the Helm chart).
ENV PATH="/app/.venv/bin:$PATH"

# ─── The MCP server ──────────────────────────────────────────────────────────
# Over stdio by default, started by the MCP host; `mcp-server-http` runs it as a service.
FROM base AS mcp

# uv is only mounted, and its cache is not kept: the image has what runs, and nothing else
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    uv sync --frozen --no-dev --no-cache --extra mcp --no-install-project

COPY src/ ./src/

RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    uv sync --frozen --no-dev --no-cache --extra mcp

USER 1000:1000

EXPOSE 8001

CMD ["mcp-server"]

# ─── The API, and the migrations of both APIs ────────────────────────────────
# The last stage, so it is what a build with no --target gives.
FROM base AS api

# Install uv from the pinned stage above, so every build gets the same one
COPY --from=uv /uv /uvx /usr/local/bin/

# Install dependencies only (skip the local project — src/ not copied yet)
RUN uv sync --frozen --no-dev --no-install-project

# Copy source code
COPY src/ ./src/

# Install the local project
RUN uv sync --frozen --no-dev

# The log directory (LOGS_PATH); the data lives in the database
RUN mkdir -p logs && chown -R appuser:appuser /app

USER 1000:1000

ENV HOST=0.0.0.0

EXPOSE 8000

CMD ["serve"]
