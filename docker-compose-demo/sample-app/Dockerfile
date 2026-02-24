# =============================================================================
# Dockerfile for Sample "Broken" Application
# =============================================================================
# A simple Python application designed to trigger alerts for demo purposes.
# =============================================================================

FROM python:3.11-slim

# Labels
LABEL org.opencontainers.image.title="KubeAI-Ops Sample App" \
      org.opencontainers.image.description="Demo application for triggering incidents" \
      org.opencontainers.image.version="1.0.0"

# Environment
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    APP_NAME=sample-app \
    LOG_LEVEL=INFO \
    ENABLE_METRICS=true

# Install curl for healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd --gid 1000 appgroup && \
    useradd --uid 1000 --gid appgroup --shell /bin/bash --create-home appuser

# Set working directory
WORKDIR /app

# Copy application
COPY --chown=appuser:appgroup app.py .

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Run the application
CMD ["python", "app.py"]
