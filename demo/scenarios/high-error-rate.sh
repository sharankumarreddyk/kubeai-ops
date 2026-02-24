#!/bin/bash
#
# High Error Rate Scenario
# Simulates a sudden spike in HTTP 5xx errors on order-service
#
# This scenario demonstrates:
# - Alert ingestion from AlertManager
# - Error log correlation
# - Deployment rollback remediation
# - Slack notification
#

# Scenario metadata
SCENARIO_NAME="high-error-rate"
SCENARIO_DESCRIPTION="Simulate HTTP 5xx error spike on order-service"
SCENARIO_SEVERITY="critical"
SCENARIO_SERVICE="order-service"
SCENARIO_NAMESPACE="production"

# Expected AI analysis results
EXPECTED_ROOT_CAUSE="Database connection pool exhausted after deployment"
EXPECTED_REMEDIATION="Rollback deployment to previous version"
EXPECTED_CONFIDENCE="87%"

# Simulate the error conditions
simulate_errors() {
    local service="${1:-order-service}"
    local namespace="${2:-production}"
    local duration="${3:-60}"

    info "Simulating high error rate on $service in $namespace"

    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        # In Kubernetes mode, we can actually inject faults
        info "Kubernetes mode: Injecting fault using chaos mesh or similar"

        # Check if chaos-mesh is available
        if kubectl get crd podchaos.chaos-mesh.org &>/dev/null; then
            cat << EOF | kubectl apply -f -
apiVersion: chaos-mesh.org/v1alpha1
kind: HTTPChaos
metadata:
  name: demo-error-injection
  namespace: $namespace
spec:
  mode: all
  selector:
    labelSelectors:
      app: $service
  target: Response
  port: 8080
  method: GET
  path: "/api/v1/*"
  code: 500
  duration: "${duration}s"
EOF
            success "Chaos experiment created"
        else
            warn "chaos-mesh not available, using mock simulation"
        fi
    else
        # In Docker Compose mode, just send the alert
        info "Docker Compose mode: Sending simulated alert"
    fi
}

# Clean up the simulation
cleanup_errors() {
    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        kubectl delete httpchaos demo-error-injection -n "$SCENARIO_NAMESPACE" 2>/dev/null || true
    fi
}

# Generate mock log entries that would be correlated
generate_mock_logs() {
    cat << 'EOF'
{"timestamp":"2024-01-15T14:32:15.123Z","level":"ERROR","service":"order-service","message":"Database connection pool exhausted","error":"ConnectionPoolError: No available connections","pool_size":10,"active_connections":10}
{"timestamp":"2024-01-15T14:32:15.234Z","level":"ERROR","service":"order-service","message":"Failed to process order","error":"DatabaseError: Connection timeout after 30000ms","order_id":"ORD-12345"}
{"timestamp":"2024-01-15T14:32:15.345Z","level":"ERROR","service":"order-service","message":"HTTP 500 returned to client","endpoint":"/api/v1/orders","method":"POST","status":500}
{"timestamp":"2024-01-15T14:32:16.123Z","level":"ERROR","service":"order-service","message":"Database connection pool exhausted","error":"ConnectionPoolError: No available connections","pool_size":10,"active_connections":10}
{"timestamp":"2024-01-15T14:32:16.234Z","level":"WARN","service":"order-service","message":"Circuit breaker opened for database","circuit":"db-pool","failure_count":15}
{"timestamp":"2024-01-15T14:32:17.123Z","level":"ERROR","service":"order-service","message":"Failed to checkout","error":"ServiceUnavailable: Database not responding","cart_id":"CART-67890"}
EOF
}

# Generate mock metrics that would be analyzed
generate_mock_metrics() {
    cat << 'EOF'
# HELP http_requests_total Total HTTP requests
# TYPE http_requests_total counter
http_requests_total{service="order-service",status="500",endpoint="/api/v1/orders"} 1247
http_requests_total{service="order-service",status="200",endpoint="/api/v1/orders"} 1523

# HELP http_request_duration_seconds HTTP request latency
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_bucket{service="order-service",le="0.1"} 100
http_request_duration_seconds_bucket{service="order-service",le="0.5"} 500
http_request_duration_seconds_bucket{service="order-service",le="1"} 1200
http_request_duration_seconds_bucket{service="order-service",le="5"} 2500
http_request_duration_seconds_bucket{service="order-service",le="+Inf"} 2770

# HELP db_pool_connections_active Active database connections
# TYPE db_pool_connections_active gauge
db_pool_connections_active{service="order-service",pool="primary"} 10

# HELP db_pool_connections_max Maximum database connections
# TYPE db_pool_connections_max gauge
db_pool_connections_max{service="order-service",pool="primary"} 10
EOF
}

# Export functions for use in main demo script
export -f simulate_errors
export -f cleanup_errors
export -f generate_mock_logs
export -f generate_mock_metrics
