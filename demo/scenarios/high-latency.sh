#!/bin/bash
#
# High Latency Scenario
# Simulates slow response times on order-service
#
# This scenario demonstrates:
# - Latency threshold alerts
# - Database slow query correlation
# - Trace analysis
# - Manual approval workflow for database changes
#

# Scenario metadata
SCENARIO_NAME="high-latency"
SCENARIO_DESCRIPTION="Simulate slow response times on order-service"
SCENARIO_SEVERITY="warning"
SCENARIO_SERVICE="order-service"
SCENARIO_NAMESPACE="production"

# Expected AI analysis results
EXPECTED_ROOT_CAUSE="Missing database index on order_items table"
EXPECTED_REMEDIATION="Add index on order_id column (requires DBA approval)"
EXPECTED_CONFIDENCE="78%"

# Simulate high latency
simulate_latency() {
    local service="${1:-order-service}"
    local namespace="${2:-production}"
    local delay_ms="${3:-3000}"
    local duration="${4:-120}"

    info "Simulating high latency on $service in $namespace"

    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        # Use chaos-mesh for network delay
        if kubectl get crd networkchaos.chaos-mesh.org &>/dev/null; then
            cat << EOF | kubectl apply -f -
apiVersion: chaos-mesh.org/v1alpha1
kind: NetworkChaos
metadata:
  name: demo-latency-injection
  namespace: $namespace
spec:
  action: delay
  mode: all
  selector:
    labelSelectors:
      app: $service
  delay:
    latency: "${delay_ms}ms"
    jitter: "500ms"
  duration: "${duration}s"
EOF
            success "Network latency experiment created"
        else
            warn "chaos-mesh not available, using mock simulation"
        fi
    else
        info "Docker Compose mode: Sending simulated alert"
    fi
}

# Clean up the simulation
cleanup_latency() {
    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        kubectl delete networkchaos demo-latency-injection -n "$SCENARIO_NAMESPACE" 2>/dev/null || true
    fi
}

# Generate mock log entries
generate_mock_logs() {
    cat << 'EOF'
{"timestamp":"2024-01-15T14:40:00.123Z","level":"WARN","service":"order-service","message":"Slow request detected","endpoint":"/api/v1/orders/12345","duration_ms":4215,"threshold_ms":500}
{"timestamp":"2024-01-15T14:40:01.234Z","level":"DEBUG","service":"order-service","message":"Database query executed","query":"SELECT * FROM order_items WHERE order_id = ?","duration_ms":3842,"rows_returned":15}
{"timestamp":"2024-01-15T14:40:02.345Z","level":"WARN","service":"order-service","message":"Slow database query","query_hash":"a1b2c3d4","duration_ms":3950,"table":"order_items"}
{"timestamp":"2024-01-15T14:40:03.456Z","level":"WARN","service":"order-service","message":"Connection pool wait time high","wait_time_ms":812,"pool":"primary"}
{"timestamp":"2024-01-15T14:40:04.567Z","level":"INFO","service":"order-service","message":"Request completed","trace_id":"abc123xyz","total_duration_ms":4523}
{"timestamp":"2024-01-15T14:40:05.678Z","level":"WARN","service":"order-service","message":"Slow request detected","endpoint":"/api/v1/orders/67890","duration_ms":4102,"threshold_ms":500}
{"timestamp":"2024-01-15T14:40:06.789Z","level":"DEBUG","service":"order-service","message":"Full table scan detected","table":"order_items","query_plan":"Seq Scan"}
EOF
}

# Generate mock metrics
generate_mock_metrics() {
    cat << 'EOF'
# HELP http_request_duration_seconds HTTP request latency histogram
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_bucket{service="order-service",endpoint="/api/v1/orders/{id}",method="GET",le="0.05"} 10
http_request_duration_seconds_bucket{service="order-service",endpoint="/api/v1/orders/{id}",method="GET",le="0.1"} 25
http_request_duration_seconds_bucket{service="order-service",endpoint="/api/v1/orders/{id}",method="GET",le="0.5"} 120
http_request_duration_seconds_bucket{service="order-service",endpoint="/api/v1/orders/{id}",method="GET",le="1"} 450
http_request_duration_seconds_bucket{service="order-service",endpoint="/api/v1/orders/{id}",method="GET",le="5"} 1850
http_request_duration_seconds_bucket{service="order-service",endpoint="/api/v1/orders/{id}",method="GET",le="+Inf"} 2000
http_request_duration_seconds_count{service="order-service",endpoint="/api/v1/orders/{id}",method="GET"} 2000
http_request_duration_seconds_sum{service="order-service",endpoint="/api/v1/orders/{id}",method="GET"} 6500

# HELP db_query_duration_seconds Database query duration
# TYPE db_query_duration_seconds histogram
db_query_duration_seconds_bucket{table="order_items",operation="select",le="0.1"} 50
db_query_duration_seconds_bucket{table="order_items",operation="select",le="0.5"} 200
db_query_duration_seconds_bucket{table="order_items",operation="select",le="1"} 450
db_query_duration_seconds_bucket{table="order_items",operation="select",le="5"} 1800
db_query_duration_seconds_bucket{table="order_items",operation="select",le="+Inf"} 2000
db_query_duration_seconds_count{table="order_items",operation="select"} 2000
db_query_duration_seconds_sum{table="order_items",operation="select"} 5800

# HELP db_pool_wait_seconds Time waiting for database connection
# TYPE db_pool_wait_seconds histogram
db_pool_wait_seconds_bucket{pool="primary",le="0.01"} 500
db_pool_wait_seconds_bucket{pool="primary",le="0.1"} 1200
db_pool_wait_seconds_bucket{pool="primary",le="0.5"} 1600
db_pool_wait_seconds_bucket{pool="primary",le="1"} 1900
db_pool_wait_seconds_bucket{pool="primary",le="+Inf"} 2000

# HELP pg_stat_user_tables_seq_scan Sequential scans
# TYPE pg_stat_user_tables_seq_scan counter
pg_stat_user_tables_seq_scan{table="order_items"} 45000

# HELP pg_stat_user_tables_idx_scan Index scans
# TYPE pg_stat_user_tables_idx_scan counter
pg_stat_user_tables_idx_scan{table="order_items"} 500

# HELP pg_stat_user_tables_n_live_tup Live tuples
# TYPE pg_stat_user_tables_n_live_tup gauge
pg_stat_user_tables_n_live_tup{table="order_items"} 12500000
EOF
}

# Generate mock trace data
generate_mock_traces() {
    cat << 'EOF'
Trace ID: abc123xyz789
Service: order-service
Total Duration: 4523ms

Spans:
  [1] order-service.getOrder (4523ms)
  |
  +-- [2] order-service.fetchOrderDetails (3842ms)
  |   |
  |   +-- [3] postgres.query (3812ms) <-- SLOW
  |       Table: order_items
  |       Query: SELECT * FROM order_items WHERE order_id = $1
  |       Rows: 15
  |       Plan: Seq Scan on order_items
  |
  +-- [4] order-service.enrichWithCustomer (180ms)
  |   |
  |   +-- [5] customer-service.getCustomer (165ms)
  |
  +-- [6] order-service.formatResponse (45ms)

Analysis:
  - 84% of time spent in database query
  - Sequential scan on 12.5M row table
  - No index on order_id column
  - Query executed 47 times in last minute
EOF
}

# Generate database analysis
generate_db_analysis() {
    cat << 'EOF'
PostgreSQL Query Analysis
=========================

Slow Query Identified:
  SELECT * FROM order_items WHERE order_id = $1

Execution Statistics:
  - Calls: 4,700/hour
  - Mean time: 3.8s
  - Max time: 8.2s
  - Rows returned (avg): 12

Current Execution Plan:
  Seq Scan on order_items
    Filter: (order_id = $1)
    Rows Removed by Filter: 12,499,988
    Planning Time: 0.5ms
    Execution Time: 3,842ms

Table Statistics:
  - Table: order_items
  - Size: 2.4 GB
  - Live tuples: 12,500,000
  - Dead tuples: 125,000
  - Last vacuum: 2 hours ago

Existing Indexes:
  - order_items_pkey (id) - btree
  - order_items_created_at_idx (created_at) - btree

Recommended Index:
  CREATE INDEX CONCURRENTLY order_items_order_id_idx
    ON order_items (order_id);

Estimated Improvement:
  - Query time: 3800ms -> 5ms (99.9% reduction)
  - Index size: ~300 MB
  - Build time: ~5 minutes (CONCURRENTLY)
EOF
}

export -f simulate_latency
export -f cleanup_latency
export -f generate_mock_logs
export -f generate_mock_metrics
export -f generate_mock_traces
export -f generate_db_analysis
