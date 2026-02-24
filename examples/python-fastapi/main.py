import time
import structlog
from datetime import datetime
from fastapi import FastAPI, Request, Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST, CollectorRegistry, REGISTRY

# JSON Logger
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer()
    ]
)
logger = structlog.get_logger()

# Prometheus Metrics
REQUEST_COUNT = Counter(
    'http_requests_total', 'Total HTTP requests',
    ['method', 'path', 'status']
)
REQUEST_DURATION = Histogram(
    'http_request_duration_seconds', 'HTTP request duration',
    ['method', 'path']
)

app = FastAPI(title="FastAPI Example")

@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start

    REQUEST_COUNT.labels(
        method=request.method,
        path=request.url.path,
        status=response.status_code
    ).inc()
    REQUEST_DURATION.labels(
        method=request.method,
        path=request.url.path
    ).observe(duration)

    logger.info("request_completed",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=round(duration * 1000, 2)
    )
    return response

@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}

@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)

@app.get("/api/demo")
async def demo():
    logger.info("demo_endpoint_called")
    return {"message": "Hello from FastAPI!", "timestamp": datetime.utcnow().isoformat()}

if __name__ == "__main__":
    import uvicorn
    logger.info("server_starting", port=8080)
    uvicorn.run(app, host="0.0.0.0", port=8080)
