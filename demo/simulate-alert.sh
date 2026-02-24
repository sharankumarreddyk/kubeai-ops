#!/bin/bash
#
# Simulate AlertManager Webhook
# Sends a fake alert to the AI Incident Agent for testing/demo purposes
#
# Usage:
#   ./simulate-alert.sh                           # Default high-error-rate alert
#   ./simulate-alert.sh --scenario memory-leak    # Specific scenario
#   ./simulate-alert.sh --custom payload.json     # Custom payload
#

set -euo pipefail

# Script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Default configuration
SCENARIO="high-error-rate"
AGENT_URL="${AGENT_URL:-http://localhost:8000}"
CUSTOM_PAYLOAD=""
SEVERITY="critical"
SERVICE="order-service"
NAMESPACE="production"
DRY_RUN=false
VERBOSE=false

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
CYAN='\033[0;36m'
NC='\033[0m'

# Print functions
info() { echo -e "${CYAN}[INFO]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }

# Generate timestamp
get_timestamp() {
    date -u +"%Y-%m-%dT%H:%M:%S.000Z"
}

# Generate unique fingerprint (cross-platform)
get_fingerprint() {
    # Use /dev/urandom for random data, works on both Linux and macOS
    local random_suffix
    random_suffix=$(od -An -N2 -tu2 /dev/urandom | tr -d ' ')
    echo "$(date +%s)${random_suffix}" | md5 2>/dev/null | cut -c1-16 || \
    echo "$(date +%s)${random_suffix}" | md5sum 2>/dev/null | cut -c1-16 || \
    echo "$(date +%s)${random_suffix}" | openssl md5 | awk '{print $2}' | cut -c1-16
}

# Generate AlertManager payload for high error rate
generate_high_error_rate_payload() {
    local timestamp
    timestamp=$(get_timestamp)
    local fingerprint
    fingerprint=$(get_fingerprint)

    cat << EOF
{
  "receiver": "ai-incident-agent",
  "status": "firing",
  "alerts": [
    {
      "status": "firing",
      "labels": {
        "alertname": "HighErrorRate",
        "severity": "critical",
        "service": "order-service",
        "namespace": "production",
        "pod": "order-service-7d9f8b6c4-abc12",
        "job": "kubernetes-pods",
        "instance": "10.0.1.25:8080",
        "env": "production"
      },
      "annotations": {
        "summary": "High HTTP 5xx error rate on order-service",
        "description": "order-service is experiencing a 45% error rate (threshold: 5%). This may indicate a database connection issue or upstream service failure.",
        "runbook_url": "https://wiki.example.com/runbooks/high-error-rate",
        "dashboard_url": "http://grafana.local/d/http-errors"
      },
      "startsAt": "$timestamp",
      "endsAt": "0001-01-01T00:00:00Z",
      "generatorURL": "http://prometheus.local/graph?g0.expr=rate%28http_requests_total%7Bstatus%3D~%225..%22%7D%5B5m%5D%29+%3E+0.05",
      "fingerprint": "$fingerprint"
    }
  ],
  "groupLabels": {
    "alertname": "HighErrorRate",
    "service": "order-service"
  },
  "commonLabels": {
    "alertname": "HighErrorRate",
    "severity": "critical",
    "service": "order-service"
  },
  "commonAnnotations": {
    "summary": "High HTTP 5xx error rate on order-service"
  },
  "externalURL": "http://alertmanager.local",
  "version": "4",
  "groupKey": "{}:{alertname=\"HighErrorRate\", service=\"order-service\"}"
}
EOF
}

# Generate AlertManager payload for memory leak
generate_memory_leak_payload() {
    local timestamp
    timestamp=$(get_timestamp)
    local fingerprint
    fingerprint=$(get_fingerprint)

    cat << EOF
{
  "receiver": "ai-incident-agent",
  "status": "firing",
  "alerts": [
    {
      "status": "firing",
      "labels": {
        "alertname": "ContainerMemoryPressure",
        "severity": "critical",
        "service": "api-gateway",
        "namespace": "production",
        "pod": "api-gateway-5f8d7c6b9-xyz89",
        "container": "api-gateway",
        "job": "kubernetes-pods",
        "instance": "10.0.2.15:8080",
        "env": "production"
      },
      "annotations": {
        "summary": "Container memory usage exceeds 95% of limit",
        "description": "api-gateway container is using 1.9GB of 2GB limit (95%). Memory has been growing at 150MB/minute. OOMKill imminent.",
        "runbook_url": "https://wiki.example.com/runbooks/memory-pressure",
        "dashboard_url": "http://grafana.local/d/container-memory",
        "current_value": "95%",
        "threshold": "90%"
      },
      "startsAt": "$timestamp",
      "endsAt": "0001-01-01T00:00:00Z",
      "generatorURL": "http://prometheus.local/graph?g0.expr=container_memory_working_set_bytes+%2F+container_spec_memory_limit_bytes+%3E+0.9",
      "fingerprint": "$fingerprint"
    },
    {
      "status": "firing",
      "labels": {
        "alertname": "PodOOMKilled",
        "severity": "warning",
        "service": "api-gateway",
        "namespace": "production",
        "pod": "api-gateway-5f8d7c6b9-old01",
        "job": "kubernetes-pods",
        "env": "production"
      },
      "annotations": {
        "summary": "Pod was OOMKilled",
        "description": "api-gateway pod was killed due to out of memory. This is the 3rd OOMKill in the last 10 minutes."
      },
      "startsAt": "$timestamp",
      "endsAt": "0001-01-01T00:00:00Z",
      "fingerprint": "$(get_fingerprint)"
    }
  ],
  "groupLabels": {
    "service": "api-gateway"
  },
  "commonLabels": {
    "service": "api-gateway",
    "namespace": "production"
  },
  "commonAnnotations": {
    "summary": "Memory issues on api-gateway"
  },
  "externalURL": "http://alertmanager.local",
  "version": "4",
  "groupKey": "{}:{service=\"api-gateway\"}"
}
EOF
}

# Generate AlertManager payload for crash loop
generate_crash_loop_payload() {
    local timestamp
    timestamp=$(get_timestamp)
    local fingerprint
    fingerprint=$(get_fingerprint)

    cat << EOF
{
  "receiver": "ai-incident-agent",
  "status": "firing",
  "alerts": [
    {
      "status": "firing",
      "labels": {
        "alertname": "KubePodCrashLooping",
        "severity": "critical",
        "service": "notification-service",
        "namespace": "production",
        "pod": "notification-service-6c8d9e7f5-crash1",
        "container": "notification-service",
        "job": "kube-state-metrics",
        "env": "production"
      },
      "annotations": {
        "summary": "Pod is in CrashLoopBackOff state",
        "description": "notification-service pod has restarted 8 times in the last 5 minutes. Container exits with code 1. Last log: 'ConfigurationError: Missing required env var SMTP_HOST'",
        "runbook_url": "https://wiki.example.com/runbooks/crashloop",
        "restart_count": "8"
      },
      "startsAt": "$timestamp",
      "endsAt": "0001-01-01T00:00:00Z",
      "generatorURL": "http://prometheus.local/graph?g0.expr=kube_pod_container_status_restarts_total+%3E+5",
      "fingerprint": "$fingerprint"
    }
  ],
  "groupLabels": {
    "alertname": "KubePodCrashLooping",
    "pod": "notification-service-6c8d9e7f5-crash1"
  },
  "commonLabels": {
    "alertname": "KubePodCrashLooping",
    "severity": "critical",
    "service": "notification-service"
  },
  "commonAnnotations": {
    "summary": "Pod is in CrashLoopBackOff state"
  },
  "externalURL": "http://alertmanager.local",
  "version": "4",
  "groupKey": "{}:{alertname=\"KubePodCrashLooping\", pod=\"notification-service-6c8d9e7f5-crash1\"}"
}
EOF
}

# Generate AlertManager payload for high latency
generate_high_latency_payload() {
    local timestamp
    timestamp=$(get_timestamp)
    local fingerprint
    fingerprint=$(get_fingerprint)

    cat << EOF
{
  "receiver": "ai-incident-agent",
  "status": "firing",
  "alerts": [
    {
      "status": "firing",
      "labels": {
        "alertname": "HighRequestLatency",
        "severity": "warning",
        "service": "order-service",
        "namespace": "production",
        "endpoint": "/api/v1/orders/{id}",
        "job": "kubernetes-pods",
        "instance": "10.0.1.25:8080",
        "env": "production"
      },
      "annotations": {
        "summary": "High request latency detected",
        "description": "order-service P99 latency is 4.2 seconds (threshold: 500ms). Slow queries identified on order_items table. Missing index suspected.",
        "runbook_url": "https://wiki.example.com/runbooks/high-latency",
        "dashboard_url": "http://grafana.local/d/latency-overview",
        "current_p99": "4.2s",
        "threshold": "500ms"
      },
      "startsAt": "$timestamp",
      "endsAt": "0001-01-01T00:00:00Z",
      "generatorURL": "http://prometheus.local/graph?g0.expr=histogram_quantile%280.99%2C+rate%28http_request_duration_seconds_bucket%5B5m%5D%29%29+%3E+0.5",
      "fingerprint": "$fingerprint"
    },
    {
      "status": "firing",
      "labels": {
        "alertname": "DatabaseSlowQueries",
        "severity": "warning",
        "service": "order-service",
        "namespace": "production",
        "database": "orders-db",
        "job": "postgres-exporter"
      },
      "annotations": {
        "summary": "Database slow queries detected",
        "description": "Multiple slow queries (>3s) detected on orders-db. Top offender: SELECT * FROM order_items WHERE order_id = ?",
        "slow_query_count": "47"
      },
      "startsAt": "$timestamp",
      "endsAt": "0001-01-01T00:00:00Z",
      "fingerprint": "$(get_fingerprint)"
    }
  ],
  "groupLabels": {
    "service": "order-service"
  },
  "commonLabels": {
    "service": "order-service",
    "namespace": "production"
  },
  "commonAnnotations": {
    "summary": "Latency issues on order-service"
  },
  "externalURL": "http://alertmanager.local",
  "version": "4",
  "groupKey": "{}:{service=\"order-service\"}"
}
EOF
}

# Generate payload based on scenario
generate_payload() {
    local scenario=$1

    case "$scenario" in
        high-error-rate)
            generate_high_error_rate_payload
            ;;
        memory-leak)
            generate_memory_leak_payload
            ;;
        crash-loop)
            generate_crash_loop_payload
            ;;
        high-latency)
            generate_high_latency_payload
            ;;
        *)
            error "Unknown scenario: $scenario"
            exit 1
            ;;
    esac
}

# Send alert to AI agent
send_alert() {
    local payload=$1
    local url=$2

    if [[ "$VERBOSE" == "true" ]]; then
        info "Payload:"
        echo "$payload" | python3 -m json.tool 2>/dev/null || echo "$payload"
        echo ""
    fi

    if [[ "$DRY_RUN" == "true" ]]; then
        warn "Dry run mode - not sending alert"
        echo "$payload" | python3 -m json.tool 2>/dev/null || echo "$payload"
        return 0
    fi

    info "Sending alert to $url/webhook/alertmanager"

    local response
    local http_code

    # Send the alert and capture response
    response=$(curl -s -w "\n%{http_code}" \
        -X POST \
        -H "Content-Type: application/json" \
        -d "$payload" \
        "$url/webhook/alertmanager" 2>&1)

    # Extract HTTP code (last line) and body (everything else)
    http_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | head -n -1)

    if [[ "$http_code" == "200" ]] || [[ "$http_code" == "202" ]]; then
        success "Alert sent successfully (HTTP $http_code)"
        echo ""
        echo "Response:"
        echo "$body" | python3 -m json.tool 2>/dev/null || echo "$body"
        return 0
    else
        error "Failed to send alert (HTTP $http_code)"
        echo "$body"
        return 1
    fi
}

# Show help
show_help() {
    cat << EOF
Simulate AlertManager Webhook

Usage: $0 [OPTIONS]

Options:
  --scenario SCENARIO    Alert scenario (default: high-error-rate)
  --url URL              AI Agent URL (default: http://localhost:8000)
  --custom FILE          Use custom JSON payload file
  --dry-run              Show payload without sending
  --verbose              Show detailed output
  --help                 Show this help message

Available scenarios:
  high-error-rate        HTTP 5xx error spike
  memory-leak            Memory pressure with OOMKills
  crash-loop             CrashLoopBackOff pods
  high-latency           Slow response times

Examples:
  $0                                      # Default scenario
  $0 --scenario memory-leak               # Memory leak scenario
  $0 --url http://agent.local:8000        # Custom agent URL
  $0 --dry-run --verbose                  # Preview payload
  $0 --custom my-alert.json               # Custom payload

Environment variables:
  AGENT_URL              Override default agent URL
EOF
}

# Parse arguments
parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --scenario)
                SCENARIO="$2"
                shift 2
                ;;
            --url)
                AGENT_URL="$2"
                shift 2
                ;;
            --custom)
                CUSTOM_PAYLOAD="$2"
                shift 2
                ;;
            --dry-run)
                DRY_RUN=true
                shift
                ;;
            --verbose|-v)
                VERBOSE=true
                shift
                ;;
            --help|-h)
                show_help
                exit 0
                ;;
            *)
                error "Unknown option: $1"
                show_help
                exit 1
                ;;
        esac
    done
}

# Main
main() {
    parse_args "$@"

    local payload

    if [[ -n "$CUSTOM_PAYLOAD" ]]; then
        if [[ ! -f "$CUSTOM_PAYLOAD" ]]; then
            error "Custom payload file not found: $CUSTOM_PAYLOAD"
            exit 1
        fi
        info "Using custom payload from $CUSTOM_PAYLOAD"
        payload=$(cat "$CUSTOM_PAYLOAD")
    else
        info "Generating $SCENARIO alert payload"
        payload=$(generate_payload "$SCENARIO")
    fi

    send_alert "$payload" "$AGENT_URL"
}

main "$@"
