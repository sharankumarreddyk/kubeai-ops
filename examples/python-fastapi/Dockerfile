# Build stage
FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --target=/app/deps -r requirements.txt

# Runtime stage
FROM python:3.12-slim
WORKDIR /app
RUN useradd -r -u 1001 appuser
COPY --from=builder /app/deps /app/deps
COPY main.py .
ENV PYTHONPATH=/app/deps
USER appuser
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
