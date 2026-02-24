# Python FastAPI Example

Minimal FastAPI application demonstrating metrics, health checks, and JSON logging.

## Features

- **Metrics**: Prometheus metrics via `prometheus-client` at `/metrics`
- **Health**: JSON health check at `/health`
- **Logging**: Structured JSON logs via `structlog`

## Run Locally

```bash
pip install -r requirements.txt
python main.py
```

Or with uvicorn directly:

```bash
uvicorn main:app --host 0.0.0.0 --port 8080
```

## Run with Docker

```bash
docker build -t python-fastapi-example .
docker run -p 8080:8080 python-fastapi-example
```

## Test Endpoints

```bash
# Health check
curl http://localhost:8080/health
# {"status":"healthy","timestamp":"2024-01-15T10:30:00.000000"}

# Prometheus metrics
curl http://localhost:8080/metrics

# Demo API
curl http://localhost:8080/api/demo
# {"message":"Hello from FastAPI!","timestamp":"2024-01-15T10:30:00.000000"}

# Interactive docs
open http://localhost:8080/docs
```

## Dependencies

- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `prometheus-client` - Prometheus metrics client
- `structlog` - Structured JSON logging
