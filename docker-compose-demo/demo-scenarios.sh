#!/bin/bash
# =============================================================================
# KubeAI-Ops Demo Scenarios Script
# =============================================================================
# This script triggers various incident scenarios to demonstrate the AI agent's
# capabilities for automated incident detection, analysis, and resolution.
#
# Usage:
#   ./demo-scenarios.sh [scenario]
#
# Scenarios:
#   memory-leak    - Triggers a memory leak in the sample app
#   high-errors    - Triggers high error rate (50% 500 errors)
#   latency-spike  - Triggers slow response times
#   service-down   - Stops the sample app container
#   all            - Runs all scenarios sequentially
#   cleanup        - Resets all failure modes
#
# Requirements:
#   - Docker Compose stack must be running
#   - curl and jq must be installed
# =============================================================================

set -e

# Configuration
SAMPLE_APP_URL="${SAMPLE_APP_URL:-http://localhost:8000}"
AI_AGENT_URL="${AI_AGENT_URL:-http://localhost:8085}"
DASHBOARD_URL="${DASHBOARD_URL:-http://localhost:3001}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://localhost:9090}"
ALERTMANAGER_URL="${ALERTMANAGER_URL:-http://localhost:9093}"
GRAFANA_URL="${GRAFANA_URL:-http://localhost:3002}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Helper functions
print_header() {
    echo ""
    echo -e "${CYAN}=============================================================================${NC}"
    echo -e "${CYAN}$1${NC}"
    echo -e "${CYAN}=============================================================================${NC}"
    echo ""
}

print_step() {
    echo -e "${BLUE}>> $1${NC}"
}

print_success() {
    echo -e "${GREEN}[OK] $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}[WARNING] $1${NC}"
}

print_error() {
    echo -e "${RED}[ERROR] $1${NC}"
}

print_info() {
    echo -e "    $1"
}

wait_for_key() {
    echo ""
    echo -e "${YELLOW}Press Enter to continue...${NC}"
    read -r
}

check_prerequisites() {
    print_header "Checking Prerequisites"

    # Check if docker-compose is running
    if ! docker ps | grep -q "kubeai-sample-app"; then
        print_error "Sample app container is not running!"
        print_info "Please run: docker-compose up -d"
        exit 1
    fi
    print_success "Docker Compose stack is running"

    # Check sample app health
    if curl -s -f "${SAMPLE_APP_URL}/health" > /dev/null 2>&1; then
        print_success "Sample app is healthy"
    else
        print_warning "Sample app health check failed (may still work)"
    fi

    # Check AI agent health
    if curl -s -f "${AI_AGENT_URL}/health" > /dev/null 2>&1; then
        print_success "AI Agent is healthy"
    else
        print_warning "AI Agent health check failed"
    fi

    # Check for required tools
    if command -v jq &> /dev/null; then
        print_success "jq is installed"
    else
        print_warning "jq is not installed - some output formatting may be limited"
    fi
}

show_dashboard_urls() {
    echo ""
    echo -e "${CYAN}=== Dashboard URLs ===${NC}"
    echo -e "  Incident Dashboard: ${GREEN}${DASHBOARD_URL}${NC}"
    echo -e "  Grafana:            ${GREEN}${GRAFANA_URL}${NC} (admin/admin)"
    echo -e "  Prometheus:         ${GREEN}${PROMETHEUS_URL}${NC}"
    echo -e "  AlertManager:       ${GREEN}${ALERTMANAGER_URL}${NC}"
    echo -e "  AI Agent API:       ${GREEN}${AI_AGENT_URL}${NC}"
    echo ""
}

# =============================================================================
# Scenario: Memory Leak
# =============================================================================
scenario_memory_leak() {
    print_header "Scenario: Memory Leak Detection"

    print_info "This scenario simulates a memory leak in the sample application."
    print_info "The AI agent will:"
    print_info "  1. Detect increasing memory usage through Prometheus metrics"
    print_info "  2. Analyze the trend to identify it as a memory leak"
    print_info "  3. Suggest remediation (restart pod/container)"
    print_info "  4. Optionally auto-remediate if configured"
    echo ""

    print_step "Starting memory leak (1 MB/second)..."
    response=$(curl -s "${SAMPLE_APP_URL}/leak?rate=1")
    print_success "Memory leak started"
    print_info "Response: $response"

    echo ""
    print_step "Generating traffic to accelerate memory growth..."
    for i in {1..20}; do
        curl -s "${SAMPLE_APP_URL}/" > /dev/null &
    done
    wait
    print_success "Traffic generated"

    echo ""
    print_info "Memory will grow continuously. Watch the following:"
    print_info "  - Grafana Memory dashboard: ${GRAFANA_URL}/d/sample-app"
    print_info "  - Prometheus alerts: ${PROMETHEUS_URL}/alerts"
    print_info "  - Incident Dashboard: ${DASHBOARD_URL}"
    echo ""
    print_info "Expected alerts:"
    print_info "  - HighMemoryUsage (when >100MB)"
    print_info "  - MemoryLeakDetected (when growth is continuous)"
    echo ""

    print_step "Waiting 30 seconds for metrics to accumulate..."
    sleep 30

    print_step "Checking current memory status..."
    status=$(curl -s "${SAMPLE_APP_URL}/status")
    echo "$status" | jq . 2>/dev/null || echo "$status"

    echo ""
    print_step "Checking for incidents..."
    incidents=$(curl -s "${AI_AGENT_URL}/incidents" 2>/dev/null)
    if [ -n "$incidents" ]; then
        echo "$incidents" | jq . 2>/dev/null || echo "$incidents"
    else
        print_info "No incidents yet - alerts may still be pending"
    fi
}

# =============================================================================
# Scenario: High Error Rate
# =============================================================================
scenario_high_errors() {
    print_header "Scenario: High Error Rate Detection"

    print_info "This scenario triggers a high error rate (500 errors) in the application."
    print_info "The AI agent will:"
    print_info "  1. Detect high error rate through Prometheus metrics"
    print_info "  2. Analyze recent logs to find error patterns"
    print_info "  3. Correlate with recent deployments/changes"
    print_info "  4. Suggest root cause and remediation"
    echo ""

    print_step "Enabling error mode (50% failure rate)..."
    response=$(curl -s "${SAMPLE_APP_URL}/crash?rate=0.5")
    print_success "Error mode enabled"
    print_info "Response: $response"

    echo ""
    print_step "Generating traffic to trigger errors..."
    for i in {1..100}; do
        curl -s "${SAMPLE_APP_URL}/" > /dev/null 2>&1 &
        if [ $((i % 10)) -eq 0 ]; then
            echo -ne "  Progress: $i/100 requests\r"
        fi
    done
    wait
    echo ""
    print_success "Traffic generated - errors should be occurring"

    echo ""
    print_info "Watch the following dashboards:"
    print_info "  - Grafana Error Rate: ${GRAFANA_URL}/d/sample-app"
    print_info "  - Prometheus alerts: ${PROMETHEUS_URL}/alerts"
    print_info "  - Incident Dashboard: ${DASHBOARD_URL}"
    echo ""
    print_info "Expected alerts:"
    print_info "  - HighErrorRate (when >10% errors for 1 minute)"
    echo ""

    print_step "Waiting 60 seconds for alert to fire..."
    for i in {60..1}; do
        echo -ne "  Waiting: $i seconds remaining\r"
        sleep 1
    done
    echo ""

    print_step "Checking AlertManager for firing alerts..."
    alerts=$(curl -s "${ALERTMANAGER_URL}/api/v2/alerts")
    echo "$alerts" | jq '.[].labels.alertname' 2>/dev/null || echo "$alerts"

    print_step "Checking for incidents created..."
    incidents=$(curl -s "${AI_AGENT_URL}/incidents" 2>/dev/null)
    if [ -n "$incidents" ]; then
        echo "$incidents" | jq '.[] | {id, title, severity, status}' 2>/dev/null || echo "$incidents"
    fi
}

# =============================================================================
# Scenario: Latency Spike
# =============================================================================
scenario_latency_spike() {
    print_header "Scenario: Latency Spike Detection"

    print_info "This scenario triggers slow response times in the application."
    print_info "The AI agent will:"
    print_info "  1. Detect high latency through Prometheus histograms"
    print_info "  2. Analyze resource utilization (CPU, memory, I/O)"
    print_info "  3. Check for external dependencies (database, APIs)"
    print_info "  4. Suggest performance optimizations"
    echo ""

    print_step "Generating slow requests (3 second delay each)..."
    for i in {1..20}; do
        curl -s "${SAMPLE_APP_URL}/slow?delay=3" > /dev/null &
        echo -ne "  Started slow request $i/20\r"
    done
    echo ""
    print_success "Slow requests initiated"

    echo ""
    print_info "Watch the following:"
    print_info "  - Grafana Latency Panel: ${GRAFANA_URL}/d/sample-app"
    print_info "  - Prometheus alerts: ${PROMETHEUS_URL}/alerts"
    echo ""
    print_info "Expected alerts:"
    print_info "  - HighLatency (when P95 > 1 second)"
    echo ""

    print_step "Waiting for slow requests to complete..."
    wait
    print_success "Slow requests completed"

    print_step "Current latency metrics from Prometheus..."
    latency=$(curl -s "${PROMETHEUS_URL}/api/v1/query?query=histogram_quantile(0.95,sum(rate(http_request_duration_seconds_bucket{job=\"sample-app\"}[5m]))by(le))")
    echo "$latency" | jq '.data.result[0].value[1]' 2>/dev/null || echo "$latency"
}

# =============================================================================
# Scenario: Service Down
# =============================================================================
scenario_service_down() {
    print_header "Scenario: Service Down Detection"

    print_info "This scenario stops the sample application container."
    print_info "The AI agent will:"
    print_info "  1. Detect service unavailability through scrape failures"
    print_info "  2. Check container/pod status"
    print_info "  3. Analyze recent logs for crash reasons"
    print_info "  4. Attempt to restart the service if auto-remediation is enabled"
    echo ""

    print_warning "This will stop the sample-app container!"
    wait_for_key

    print_step "Stopping sample-app container..."
    docker-compose stop sample-app
    print_success "Container stopped"

    echo ""
    print_info "Watch the following:"
    print_info "  - Prometheus targets: ${PROMETHEUS_URL}/targets"
    print_info "  - AlertManager: ${ALERTMANAGER_URL}"
    print_info "  - Incident Dashboard: ${DASHBOARD_URL}"
    echo ""
    print_info "Expected alerts:"
    print_info "  - ServiceDown (after 15 seconds)"
    print_info "  - TargetDown (Prometheus scrape failure)"
    echo ""

    print_step "Waiting 20 seconds for alert to fire..."
    sleep 20

    print_step "Checking for ServiceDown alert..."
    alerts=$(curl -s "${ALERTMANAGER_URL}/api/v2/alerts")
    echo "$alerts" | jq '.[].labels.alertname' 2>/dev/null || echo "$alerts"

    echo ""
    print_step "Would you like to restart the service? (y/n)"
    read -r restart
    if [ "$restart" = "y" ]; then
        print_step "Restarting sample-app..."
        docker-compose start sample-app
        print_success "Service restarted"
        print_info "The ServiceDown alert should resolve automatically"
    fi
}

# =============================================================================
# Cleanup - Reset all failure modes
# =============================================================================
cleanup() {
    print_header "Cleanup: Resetting All Failure Modes"

    print_step "Disabling error mode..."
    curl -s -X DELETE "${SAMPLE_APP_URL}/crash" > /dev/null 2>&1 || true
    print_success "Error mode disabled"

    print_step "Stopping memory leak..."
    curl -s -X DELETE "${SAMPLE_APP_URL}/leak" > /dev/null 2>&1 || true
    print_success "Memory leak stopped"

    print_step "Ensuring sample-app is running..."
    docker-compose start sample-app 2>/dev/null || true
    print_success "Sample app running"

    print_step "Waiting for services to stabilize..."
    sleep 5

    print_step "Checking service health..."
    if curl -s -f "${SAMPLE_APP_URL}/health" > /dev/null 2>&1; then
        print_success "Sample app is healthy"
    else
        print_warning "Sample app health check failed"
    fi

    print_step "Current application status:"
    status=$(curl -s "${SAMPLE_APP_URL}/status" 2>/dev/null)
    echo "$status" | jq . 2>/dev/null || echo "$status"

    echo ""
    print_success "Cleanup complete! All failure modes have been reset."
}

# =============================================================================
# Run All Scenarios
# =============================================================================
run_all() {
    print_header "Running All Demo Scenarios"

    print_info "This will run through all scenarios sequentially."
    print_info "Each scenario will wait for you to observe the results."
    echo ""

    # Memory Leak
    scenario_memory_leak
    wait_for_key

    # Cleanup memory leak before next scenario
    curl -s -X DELETE "${SAMPLE_APP_URL}/leak" > /dev/null 2>&1 || true

    # High Errors
    scenario_high_errors
    wait_for_key

    # Cleanup errors before next scenario
    curl -s -X DELETE "${SAMPLE_APP_URL}/crash" > /dev/null 2>&1 || true

    # Latency Spike
    scenario_latency_spike
    wait_for_key

    # Service Down
    scenario_service_down
    wait_for_key

    # Final cleanup
    cleanup

    print_header "All Scenarios Complete!"
    print_info "Review the incidents created in the dashboard: ${DASHBOARD_URL}"
}

# =============================================================================
# Interactive Menu
# =============================================================================
interactive_menu() {
    while true; do
        print_header "KubeAI-Ops Demo Scenarios"

        echo "Select a scenario to run:"
        echo ""
        echo "  1) Memory Leak      - Trigger continuous memory growth"
        echo "  2) High Error Rate  - Trigger 50% HTTP 500 errors"
        echo "  3) Latency Spike    - Trigger slow response times"
        echo "  4) Service Down     - Stop the sample app container"
        echo "  5) Run All          - Run all scenarios sequentially"
        echo "  6) Cleanup          - Reset all failure modes"
        echo "  7) Show URLs        - Display dashboard URLs"
        echo "  8) Check Status     - Check current app status"
        echo "  0) Exit"
        echo ""
        echo -n "Enter choice [0-8]: "
        read -r choice

        case $choice in
            1) scenario_memory_leak ;;
            2) scenario_high_errors ;;
            3) scenario_latency_spike ;;
            4) scenario_service_down ;;
            5) run_all ;;
            6) cleanup ;;
            7) show_dashboard_urls ;;
            8)
                print_step "Current application status:"
                status=$(curl -s "${SAMPLE_APP_URL}/status" 2>/dev/null)
                echo "$status" | jq . 2>/dev/null || echo "$status"
                ;;
            0)
                echo "Goodbye!"
                exit 0
                ;;
            *)
                print_error "Invalid choice"
                ;;
        esac

        wait_for_key
    done
}

# =============================================================================
# Main
# =============================================================================
main() {
    # Handle command line arguments
    case "${1:-}" in
        memory-leak)
            check_prerequisites
            scenario_memory_leak
            ;;
        high-errors)
            check_prerequisites
            scenario_high_errors
            ;;
        latency-spike)
            check_prerequisites
            scenario_latency_spike
            ;;
        service-down)
            check_prerequisites
            scenario_service_down
            ;;
        all)
            check_prerequisites
            run_all
            ;;
        cleanup)
            cleanup
            ;;
        urls)
            show_dashboard_urls
            ;;
        help|--help|-h)
            echo "Usage: $0 [scenario]"
            echo ""
            echo "Scenarios:"
            echo "  memory-leak    - Triggers a memory leak"
            echo "  high-errors    - Triggers high error rate"
            echo "  latency-spike  - Triggers slow responses"
            echo "  service-down   - Stops the sample app"
            echo "  all            - Runs all scenarios"
            echo "  cleanup        - Resets all failure modes"
            echo "  urls           - Shows dashboard URLs"
            echo ""
            echo "Run without arguments for interactive menu."
            ;;
        "")
            check_prerequisites
            show_dashboard_urls
            interactive_menu
            ;;
        *)
            print_error "Unknown scenario: $1"
            echo "Run '$0 help' for usage information."
            exit 1
            ;;
    esac
}

main "$@"
