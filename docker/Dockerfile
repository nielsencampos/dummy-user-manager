FROM python:3.13-slim

# Install uv, pinned so every build gets the same one (Dependabot updates it)
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /uvx /usr/local/bin/

WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock README.md ./

# Install dependencies only (skip the local project — src/ not copied yet)
RUN uv sync --frozen --no-dev --no-install-project

# Copy source code
COPY src/ ./src/

# Install the local project
RUN uv sync --frozen --no-dev

# Create required directories
RUN mkdir -p data logs

# Run as non-root user
RUN adduser --disabled-password --gecos "" appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["uv", "run", "serve"]
