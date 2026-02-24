# Node.js Express Example

Minimal Express.js application demonstrating metrics, health checks, and JSON logging.

## Features

- **Metrics**: Prometheus metrics via `prom-client` at `/metrics`
- **Health**: JSON health check at `/health`
- **Logging**: Structured JSON logs via `winston`

## Run Locally

```bash
npm install
npm start
```

## Run with Docker

```bash
docker build -t nodejs-express-example .
docker run -p 8080:8080 nodejs-express-example
```

## Test Endpoints

```bash
# Health check
curl http://localhost:8080/health
# {"status":"healthy","timestamp":"2024-01-15T10:30:00.000Z"}

# Prometheus metrics
curl http://localhost:8080/metrics

# Demo API
curl http://localhost:8080/api/demo
# {"message":"Hello from Express!","timestamp":"2024-01-15T10:30:00.000Z"}
```

## Dependencies

- `express` - Web framework
- `prom-client` - Prometheus metrics client
- `winston` - JSON logging library
