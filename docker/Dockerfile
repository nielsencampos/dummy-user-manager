# Base images are pinned by tag and digest; Dependabot updates both. The CI "python-versions" job
# reads the Python minor from the "FROM python:X.Y-slim" line below, so keep that shape.
FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

FROM python:3.15-slim@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d

# Install uv from the pinned stage above, so every build gets the same one
COPY --from=uv /uv /uvx /usr/local/bin/

WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock README.md ./

# Install dependencies only (skip the local project — src/ not copied yet)
RUN uv sync --frozen --no-dev --no-install-project

# Copy source code
COPY src/ ./src/

# Install the local project
RUN uv sync --frozen --no-dev

# The log directory (LOGS_PATH); the data lives in PostgreSQL
RUN mkdir -p logs

# Run as a non-root user with a fixed UID/GID, the ones k8s/deployment.yaml runs as
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER 1000:1000

# Run from the virtual environment, not through `uv run`: nothing is written at startup, so the
# container also works with a read-only root filesystem (as in k8s/deployment.yaml).
ENV PATH="/app/.venv/bin:$PATH" \
    HOST=0.0.0.0

EXPOSE 8000

CMD ["serve"]
