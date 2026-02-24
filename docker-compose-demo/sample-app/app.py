#!/usr/bin/env python3
"""
Sample "Broken" Application for KubeAI-Ops Demo.

This application is intentionally designed to trigger various incidents:
- /crash - Triggers errors and 500 responses
- /leak - Simulates memory leak
- /slow - Simulates high latency
- /metrics - Prometheus metrics endpoint

Use these endpoints to demonstrate the AI incident response workflow.
"""

import gc
import json
import logging
import os
import random
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

# =============================================================================
# Configuration
# =============================================================================
APP_NAME = os.getenv("APP_NAME", "sample-app")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
PORT = int(os.getenv("PORT", "8000"))
ENABLE_METRICS = os.getenv("ENABLE_METRICS", "true").lower() == "true"

# =============================================================================
# JSON Logger
# =============================================================================
class JSONFormatter(logging.Formatter):
    """Format log records as JSON."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "time": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "service": APP_NAME,
        }

        # Add exception info if present
        if record.exc_info:
            log_data["error"] = self.formatException(record.exc_info)
            log_data["stack_trace"] = self.formatException(record.exc_info)

        # Add extra fields
        if hasattr(record, "extra_fields"):
            log_data.update(record.extra_fields)

        return json.dumps(log_data)


def setup_logging() -> logging.Logger:
    """Configure JSON logging."""
    logger = logging.getLogger(APP_NAME)
    logger.setLevel(getattr(logging, LOG_LEVEL))

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    logger.addHandler(handler)

    return logger


logger = setup_logging()


# =============================================================================
# Metrics Collection
# =============================================================================
class Metrics:
    """Simple metrics collector for Prometheus format."""

    def __init__(self):
        self.lock = threading.Lock()
        self.counters: dict[str, dict[str, int]] = {}
        self.histograms: dict[str, dict[str, list[float]]] = {}
        self.gauges: dict[str, dict[str, float]] = {}
        self.start_time = time.time()

        # Initialize default metrics
        self.counters["http_requests_total"] = {}
        self.histograms["http_request_duration_seconds"] = {}
        self.gauges["process_resident_memory_bytes"] = {"": 0}
        self.gauges["memory_leak_bytes"] = {"": 0}

    def inc_counter(self, name: str, labels: dict[str, str] = None, value: int = 1):
        """Increment a counter."""
        labels = labels or {}
        label_key = self._labels_to_key(labels)
        with self.lock:
            if name not in self.counters:
                self.counters[name] = {}
            if label_key not in self.counters[name]:
                self.counters[name][label_key] = 0
            self.counters[name][label_key] += value

    def observe_histogram(self, name: str, value: float, labels: dict[str, str] = None):
        """Record a histogram observation."""
        labels = labels or {}
        label_key = self._labels_to_key(labels)
        with self.lock:
            if name not in self.histograms:
                self.histograms[name] = {}
            if label_key not in self.histograms[name]:
                self.histograms[name][label_key] = []
            self.histograms[name][label_key].append(value)

    def set_gauge(self, name: str, value: float, labels: dict[str, str] = None):
        """Set a gauge value."""
        labels = labels or {}
        label_key = self._labels_to_key(labels)
        with self.lock:
            if name not in self.gauges:
                self.gauges[name] = {}
            self.gauges[name][label_key] = value

    def _labels_to_key(self, labels: dict[str, str]) -> str:
        """Convert labels dict to string key."""
        if not labels:
            return ""
        return ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))

    def _format_labels(self, label_key: str) -> str:
        """Format labels for Prometheus output."""
        if not label_key:
            return ""
        return "{" + label_key + "}"

    def render(self) -> str:
        """Render metrics in Prometheus format."""
        lines = []

        with self.lock:
            # Counters
            for name, values in self.counters.items():
                lines.append(f"# TYPE {name} counter")
                for label_key, value in values.items():
                    labels = self._format_labels(label_key)
                    lines.append(f"{name}{labels} {value}")

            # Gauges
            for name, values in self.gauges.items():
                lines.append(f"# TYPE {name} gauge")
                for label_key, value in values.items():
                    labels = self._format_labels(label_key)
                    lines.append(f"{name}{labels} {value}")

            # Histograms (simplified - just output buckets)
            for name, values in self.histograms.items():
                lines.append(f"# TYPE {name} histogram")
                buckets = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
                for label_key, observations in values.items():
                    labels_base = label_key
                    count = len(observations)
                    total = sum(observations)

                    for bucket in buckets:
                        bucket_count = sum(1 for o in observations if o <= bucket)
                        if labels_base:
                            bucket_labels = f'{{{labels_base},le="{bucket}"}}'
                        else:
                            bucket_labels = f'{{le="{bucket}"}}'
                        lines.append(f"{name}_bucket{bucket_labels} {bucket_count}")

                    # +Inf bucket
                    if labels_base:
                        inf_labels = f'{{{labels_base},le="+Inf"}}'
                    else:
                        inf_labels = '{le="+Inf"}'
                    lines.append(f"{name}_bucket{inf_labels} {count}")

                    # Count and sum
                    labels = self._format_labels(labels_base)
                    lines.append(f"{name}_count{labels} {count}")
                    lines.append(f"{name}_sum{labels} {total}")

            # Process metrics
            lines.append("# TYPE process_start_time_seconds gauge")
            lines.append(f"process_start_time_seconds {self.start_time}")

            lines.append("# TYPE up gauge")
            lines.append("up 1")

        return "\n".join(lines) + "\n"


metrics = Metrics()


# =============================================================================
# Memory Leak Simulation
# =============================================================================
class MemoryLeaker:
    """Simulates a memory leak by holding references to growing data."""

    def __init__(self):
        self.leaked_data: list[bytes] = []
        self.is_leaking = False
        self.total_leaked = 0

    def start_leak(self, rate_mb_per_sec: float = 1.0):
        """Start the memory leak."""
        self.is_leaking = True
        logger.warning(
            "Memory leak started!",
            extra={"extra_fields": {"rate_mb_per_sec": rate_mb_per_sec, "event": "memory_leak_start"}}
        )

        def leak_memory():
            while self.is_leaking:
                # Leak ~1MB at a time
                chunk_size = int(rate_mb_per_sec * 1024 * 1024)
                self.leaked_data.append(b"X" * chunk_size)
                self.total_leaked += chunk_size
                metrics.set_gauge("memory_leak_bytes", self.total_leaked)
                metrics.set_gauge("process_resident_memory_bytes", self.total_leaked + 50 * 1024 * 1024)

                logger.info(
                    f"Memory leaked: {self.total_leaked / 1024 / 1024:.2f} MB",
                    extra={"extra_fields": {"leaked_mb": self.total_leaked / 1024 / 1024, "event": "memory_leak_progress"}}
                )
                time.sleep(1)

        thread = threading.Thread(target=leak_memory, daemon=True)
        thread.start()

    def stop_leak(self):
        """Stop the memory leak and clean up."""
        self.is_leaking = False
        self.leaked_data.clear()
        self.total_leaked = 0
        gc.collect()
        metrics.set_gauge("memory_leak_bytes", 0)
        metrics.set_gauge("process_resident_memory_bytes", 50 * 1024 * 1024)
        logger.info("Memory leak stopped and cleaned up", extra={"extra_fields": {"event": "memory_leak_stop"}})

    def status(self) -> dict[str, Any]:
        return {
            "is_leaking": self.is_leaking,
            "total_leaked_mb": self.total_leaked / 1024 / 1024,
            "chunks": len(self.leaked_data),
        }


memory_leaker = MemoryLeaker()


# =============================================================================
# Error Simulator
# =============================================================================
class ErrorSimulator:
    """Simulates errors for demo purposes."""

    def __init__(self):
        self.error_mode = False
        self.error_rate = 0.5  # 50% of requests will fail

    def enable(self, rate: float = 0.5):
        """Enable error mode."""
        self.error_mode = True
        self.error_rate = rate
        logger.error(
            f"ERROR MODE ENABLED! {rate*100:.0f}% of requests will fail",
            extra={"extra_fields": {"error_rate": rate, "event": "error_mode_enabled"}}
        )

    def disable(self):
        """Disable error mode."""
        self.error_mode = False
        logger.info("Error mode disabled", extra={"extra_fields": {"event": "error_mode_disabled"}})

    def should_fail(self) -> bool:
        """Check if current request should fail."""
        if not self.error_mode:
            return False
        return random.random() < self.error_rate

    def generate_error(self) -> tuple[str, str]:
        """Generate a random error."""
        errors = [
            ("DatabaseConnectionError", "Failed to connect to database: connection refused"),
            ("NullPointerException", "Attempted to access null reference at line 142"),
            ("OutOfMemoryError", "Java heap space exceeded maximum allocation"),
            ("TimeoutError", "Operation timed out after 30000ms"),
            ("AuthenticationError", "Invalid token: JWT signature verification failed"),
            ("ResourceExhausted", "Too many open file descriptors"),
            ("DependencyFailure", "Upstream service 'user-service' returned 503"),
        ]
        return random.choice(errors)


error_simulator = ErrorSimulator()


# =============================================================================
# HTTP Request Handler
# =============================================================================
class RequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler with demo endpoints."""

    def log_message(self, format: str, *args) -> None:
        """Override to use JSON logging."""
        pass  # Handled in do_* methods

    def send_json_response(self, status_code: int, data: dict[str, Any]):
        """Send a JSON response."""
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_request_start(self, method: str, path: str) -> float:
        """Log request start and return start time."""
        logger.info(
            f"Request started: {method} {path}",
            extra={"extra_fields": {"method": method, "endpoint": path, "event": "request_start"}}
        )
        return time.time()

    def log_request_end(self, method: str, path: str, status_code: int, start_time: float):
        """Log request completion."""
        duration_ms = (time.time() - start_time) * 1000
        log_method = logger.error if status_code >= 500 else logger.info
        log_method(
            f"Request completed: {method} {path} -> {status_code}",
            extra={"extra_fields": {
                "method": method,
                "endpoint": path,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "event": "request_end"
            }}
        )

    def record_metrics(self, method: str, path: str, status_code: int, duration: float):
        """Record request metrics."""
        labels = {
            "method": method,
            "endpoint": path,
            "status": str(status_code),
        }
        metrics.inc_counter("http_requests_total", labels)
        metrics.observe_histogram("http_request_duration_seconds", duration, {"method": method, "endpoint": path})

    def do_GET(self):
        """Handle GET requests."""
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        start_time = self.log_request_start("GET", path)
        status_code = 200

        try:
            # Check for simulated errors (except for health and metrics)
            if path not in ["/health", "/metrics", "/ready", "/live"] and error_simulator.should_fail():
                error_type, error_msg = error_simulator.generate_error()
                logger.error(
                    f"Simulated error: {error_type}",
                    extra={"extra_fields": {"error_type": error_type, "error": error_msg, "event": "simulated_error"}}
                )
                status_code = 500
                self.send_json_response(status_code, {"error": error_type, "message": error_msg})

            elif path == "/":
                self.send_json_response(200, {
                    "service": APP_NAME,
                    "status": "running",
                    "endpoints": {
                        "/health": "Health check",
                        "/metrics": "Prometheus metrics",
                        "/crash": "Trigger error mode (GET to enable, DELETE to disable)",
                        "/leak": "Trigger memory leak (GET to start, DELETE to stop)",
                        "/slow": "Simulate slow response",
                        "/status": "Get current simulation status",
                    }
                })

            elif path == "/health" or path == "/ready" or path == "/live":
                self.send_json_response(200, {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()})

            elif path == "/metrics":
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.end_headers()
                self.wfile.write(metrics.render().encode())

            elif path == "/crash":
                # Enable error mode
                rate = float(query.get("rate", [0.5])[0])
                error_simulator.enable(rate)
                status_code = 200
                self.send_json_response(200, {
                    "message": f"Error mode enabled with {rate*100:.0f}% failure rate",
                    "status": "error_mode_active"
                })

            elif path == "/leak":
                # Start memory leak
                rate = float(query.get("rate", [1.0])[0])
                memory_leaker.start_leak(rate)
                status_code = 200
                self.send_json_response(200, {
                    "message": f"Memory leak started at {rate} MB/s",
                    "status": memory_leaker.status()
                })

            elif path == "/slow":
                # Simulate slow response
                delay = float(query.get("delay", [5.0])[0])
                logger.warning(
                    f"Simulating slow response: {delay}s delay",
                    extra={"extra_fields": {"delay_seconds": delay, "event": "slow_response_start"}}
                )
                time.sleep(delay)
                self.send_json_response(200, {"message": f"Response delayed by {delay} seconds"})

            elif path == "/status":
                self.send_json_response(200, {
                    "error_simulator": {
                        "enabled": error_simulator.error_mode,
                        "error_rate": error_simulator.error_rate,
                    },
                    "memory_leaker": memory_leaker.status(),
                })

            else:
                status_code = 404
                self.send_json_response(404, {"error": "Not Found", "path": path})

        except Exception as e:
            status_code = 500
            logger.exception(f"Unhandled error: {e}")
            self.send_json_response(500, {"error": "Internal Server Error", "message": str(e)})

        finally:
            duration = time.time() - start_time
            self.log_request_end("GET", path, status_code, start_time)
            self.record_metrics("GET", path, status_code, duration)

    def do_DELETE(self):
        """Handle DELETE requests for disabling simulations."""
        parsed = urlparse(self.path)
        path = parsed.path

        start_time = self.log_request_start("DELETE", path)
        status_code = 200

        try:
            if path == "/crash":
                error_simulator.disable()
                self.send_json_response(200, {"message": "Error mode disabled"})

            elif path == "/leak":
                memory_leaker.stop_leak()
                self.send_json_response(200, {"message": "Memory leak stopped", "status": memory_leaker.status()})

            else:
                status_code = 404
                self.send_json_response(404, {"error": "Not Found"})

        except Exception as e:
            status_code = 500
            logger.exception(f"Unhandled error: {e}")
            self.send_json_response(500, {"error": "Internal Server Error", "message": str(e)})

        finally:
            duration = time.time() - start_time
            self.log_request_end("DELETE", path, status_code, start_time)
            self.record_metrics("DELETE", path, status_code, duration)


# =============================================================================
# Main
# =============================================================================
def main():
    """Run the sample application."""
    logger.info(
        f"Starting {APP_NAME} on port {PORT}",
        extra={"extra_fields": {"port": PORT, "event": "startup"}}
    )

    # Set initial memory gauge
    metrics.set_gauge("process_resident_memory_bytes", 50 * 1024 * 1024)  # 50MB baseline

    server = HTTPServer(("0.0.0.0", PORT), RequestHandler)

    logger.info(
        f"{APP_NAME} is ready to receive traffic",
        extra={"extra_fields": {"event": "ready"}}
    )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down", extra={"extra_fields": {"event": "shutdown"}})
        server.shutdown()


if __name__ == "__main__":
    main()
