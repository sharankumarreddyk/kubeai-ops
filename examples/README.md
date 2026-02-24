# Integration Examples

Standalone examples demonstrating metrics, health checks, and JSON logging for different language/framework combinations.

## Examples

| Directory | Language | Framework | Description |
|-----------|----------|-----------|-------------|
| [nodejs-express](./nodejs-express/) | Node.js | Express | Express.js with prom-client and winston |
| [python-fastapi](./python-fastapi/) | Python | FastAPI | FastAPI with prometheus-client and structlog |
| [go-gin](./go-gin/) | Go | Gin | Gin with prometheus/client_golang |
| [java-spring](./java-spring/) | Java | Spring Boot | Spring Boot with Actuator and Micrometer |

## Requirements

Each example demonstrates these three integration requirements:

### 1. Prometheus Metrics (`/metrics`)
- Exposes metrics in Prometheus format
- Includes default runtime metrics
- Includes custom request counters/histograms

### 2. Health Check (`/health`)
- Returns JSON health status
- HTTP 200 for healthy, 503 for unhealthy
- Includes basic component checks

### 3. JSON Structured Logging
- All logs output as JSON
- Includes timestamp, level, message
- Includes request context (method, path, duration)

## Quick Start

Each example can be run with Docker:

```bash
# Build and run any example
cd <example-directory>
docker build -t example-app .
docker run -p 8080:8080 example-app

# Test endpoints
curl http://localhost:8080/health
curl http://localhost:8080/metrics
curl http://localhost:8080/api/demo
```

## Kubernetes Deployment

All examples are designed to work with the platform's standard deployment patterns:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: my-app
spec:
  template:
    spec:
      containers:
      - name: app
        image: example-app:latest
        ports:
        - containerPort: 8080
        livenessProbe:
          httpGet:
            path: /health
            port: 8080
        readinessProbe:
          httpGet:
            path: /health
            port: 8080
```

Add Prometheus scrape annotations:

```yaml
metadata:
  annotations:
    prometheus.io/scrape: "true"
    prometheus.io/port: "8080"
    prometheus.io/path: "/metrics"
```

## Adding a New Example

1. Create a new directory under `examples/`
2. Implement the three required endpoints
3. Add a Dockerfile with multi-stage build
4. Add a README with run instructions
5. Keep code under 100 lines
