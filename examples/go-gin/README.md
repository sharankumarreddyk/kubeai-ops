# Go Gin Example

Minimal Gin application demonstrating metrics, health checks, and JSON logging.

## Features

- **Metrics**: Prometheus metrics via `client_golang` at `/metrics`
- **Health**: JSON health check at `/health`
- **Logging**: Structured JSON logs to stdout

## Run Locally

```bash
go mod tidy
go run main.go
```

## Run with Docker

```bash
docker build -t go-gin-example .
docker run -p 8080:8080 go-gin-example
```

## Test Endpoints

```bash
# Health check
curl http://localhost:8080/health
# {"status":"healthy","timestamp":"2024-01-15T10:30:00Z"}

# Prometheus metrics
curl http://localhost:8080/metrics

# Demo API
curl http://localhost:8080/api/demo
# {"message":"Hello from Gin!","timestamp":"2024-01-15T10:30:00Z"}
```

## Dependencies

- `github.com/gin-gonic/gin` - Web framework
- `github.com/prometheus/client_golang` - Prometheus metrics client
