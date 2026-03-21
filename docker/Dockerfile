FROM python:3.13-slim

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock ./

# Install dependencies (frozen = exact versions from lockfile)
RUN uv sync --frozen --no-dev

# Copy source code
COPY src/ ./src/

# Create required directories
RUN mkdir -p data logs

# Run as non-root user
RUN adduser --disabled-password --gecos "" appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "dummy_user_manager.main:app", "--host", "0.0.0.0", "--port", "8000"]
