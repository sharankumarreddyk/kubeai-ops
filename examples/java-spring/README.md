# Java Spring Boot Example

Minimal Spring Boot application demonstrating metrics, health checks, and JSON logging.

## Features

- **Metrics**: Prometheus metrics via Micrometer at `/prometheus`
- **Health**: JSON health check at `/health` (via Actuator)
- **Logging**: Structured JSON logs via Logback pattern

## Run Locally

```bash
./mvnw spring-boot:run
```

Or build and run:

```bash
./mvnw package
java -jar target/demo-1.0.0.jar
```

## Run with Docker

```bash
docker build -t java-spring-example .
docker run -p 8080:8080 java-spring-example
```

## Test Endpoints

```bash
# Health check (Spring Actuator)
curl http://localhost:8080/health
# {"status":"UP","components":{...}}

# Prometheus metrics (Micrometer)
curl http://localhost:8080/prometheus

# Demo API
curl http://localhost:8080/api/demo
# {"message":"Hello from Spring Boot!","timestamp":"2024-01-15T10:30:00Z"}
```

## Dependencies

- `spring-boot-starter-web` - Web framework
- `spring-boot-starter-actuator` - Health and metrics endpoints
- `micrometer-registry-prometheus` - Prometheus metrics export

## Notes

- Health endpoint is at `/health` (configured via `management.endpoints.web.base-path`)
- Metrics endpoint is at `/prometheus` (Micrometer Prometheus registry)
- JSON logging is configured via `logging.pattern.console` in application.yml
