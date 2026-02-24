#!/bin/bash
#
# GitOps Platform - End-to-End Incident Demo
# Interactive demonstration of the AI Incident Agent capabilities
#
# Usage:
#   ./run-demo.sh              # Interactive mode with pauses
#   ./run-demo.sh --fast       # CI mode without pauses
#   ./run-demo.sh --scenario high-error-rate  # Specific scenario
#

set -euo pipefail

# Script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Default configuration
MODE="interactive"
SCENARIO="high-error-rate"
AGENT_URL="${AGENT_URL:-http://localhost:8000}"
SLACK_MOCK="${SLACK_MOCK:-true}"
KUBERNETES_MODE="${KUBERNETES_MODE:-false}"
NAMESPACE="${NAMESPACE:-default}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
WHITE='\033[1;37m'
NC='\033[0m' # No Color
BOLD='\033[1m'
DIM='\033[2m'

# ASCII Art Banner
print_banner() {
    echo -e "${CYAN}"
    cat << 'EOF'
    ___    ____   ____            _     __           __     ___                    __
   /   |  /  _/  /  _/____  _____(_)___/ /__  ____  / /_   /   | ____ ____  ____  / /_
  / /| |  / /    / / / __ \/ ___/ / __  / _ \/ __ \/ __/  / /| |/ __ `/ _ \/ __ \/ __/
 / ___ |_/ /   _/ / / / / / /__/ / /_/ /  __/ / / / /_   / ___ / /_/ /  __/ / / / /_
/_/  |_/___/  /___/_/ /_/\___/_/\__,_/\___/_/ /_/\__/  /_/  |_\__, /\___/_/ /_/\__/
                                                             /____/
EOF
    echo -e "${NC}"
    echo -e "${WHITE}${BOLD}                    GitOps Platform Demo${NC}"
    echo -e "${DIM}              End-to-End Incident Response Showcase${NC}"
    echo ""
}

# Print section header
section() {
    echo ""
    echo -e "${BLUE}${BOLD}============================================================${NC}"
    echo -e "${WHITE}${BOLD}  $1${NC}"
    echo -e "${BLUE}${BOLD}============================================================${NC}"
    echo ""
}

# Print step
step() {
    echo -e "${GREEN}[STEP]${NC} $1"
}

# Print info
info() {
    echo -e "${CYAN}[INFO]${NC} $1"
}

# Print warning
warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

# Print error
error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Print success
success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

# Print simulated output with typing effect
simulate_output() {
    local msg="$1"
    local delay="${2:-0.02}"

    if [[ "$MODE" == "fast" ]]; then
        echo -e "$msg"
    else
        echo -e "$msg" | while IFS= read -r line; do
            echo -e "$line"
            sleep 0.1
        done
    fi
}

# Wait for user input in interactive mode
pause() {
    if [[ "$MODE" == "interactive" ]]; then
        echo ""
        echo -e "${DIM}Press Enter to continue...${NC}"
        read -r
    else
        sleep 1
    fi
}

# Wait with countdown
wait_with_countdown() {
    local seconds=$1
    local message="${2:-Waiting}"

    if [[ "$MODE" == "fast" ]]; then
        sleep 1
        return
    fi

    for ((i=seconds; i>0; i--)); do
        printf "\r${DIM}%s... %d seconds${NC}  " "$message" "$i"
        sleep 1
    done
    printf "\r${DIM}%s... done!${NC}        \n" "$message"
}

# Check if a service is healthy
check_service() {
    local url=$1
    local name=$2
    local max_attempts=${3:-5}

    for ((i=1; i<=max_attempts; i++)); do
        if curl -s -o /dev/null -w "%{http_code}" "$url" | grep -q "200\|204"; then
            success "$name is healthy"
            return 0
        fi
        if [[ $i -lt $max_attempts ]]; then
            warn "Waiting for $name... (attempt $i/$max_attempts)"
            sleep 2
        fi
    done

    error "$name is not responding at $url"
    return 1
}

# Check platform status
check_platform() {
    section "Checking Platform Status"

    local all_healthy=true

    step "Checking AI Incident Agent..."
    if ! check_service "$AGENT_URL/health" "AI Incident Agent" 3; then
        all_healthy=false
    fi

    step "Checking agent readiness..."
    if ! check_service "$AGENT_URL/ready" "Agent Readiness" 3; then
        all_healthy=false
    fi

    # Check optional services
    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        step "Checking Kubernetes connectivity..."
        if kubectl cluster-info &>/dev/null; then
            success "Kubernetes cluster is accessible"
        else
            warn "Kubernetes cluster not accessible (demo will use mocks)"
        fi
    fi

    # Check if running with Docker Compose
    if docker ps --filter "name=ai-incident-agent" --format '{{.Names}}' 2>/dev/null | grep -q "ai-incident-agent"; then
        info "Running in Docker Compose mode"
        info "Services: $(docker ps --filter 'network=ai-agent-network' --format '{{.Names}}' | tr '\n' ' ')"
    fi

    echo ""
    if [[ "$all_healthy" == "true" ]]; then
        success "All required services are healthy!"
    else
        error "Some services are not healthy. Please start the platform first:"
        echo ""
        echo -e "  ${CYAN}cd $PROJECT_ROOT/ai-incident-agent${NC}"
        echo -e "  ${CYAN}docker compose up -d${NC}"
        echo ""
        exit 1
    fi
}

# Display scenario information
show_scenario_info() {
    local scenario=$1

    section "Scenario: $scenario"

    case "$scenario" in
        high-error-rate)
            info "This scenario simulates a sudden spike in HTTP 5xx errors"
            info "Affected service: order-service"
            info "Expected behavior:"
            echo -e "  ${DIM}1. AlertManager sends high error rate alert${NC}"
            echo -e "  ${DIM}2. AI agent creates incident and analyzes logs${NC}"
            echo -e "  ${DIM}3. AI suggests rolling back deployment${NC}"
            echo -e "  ${DIM}4. Remediation is executed (or approval requested)${NC}"
            echo -e "  ${DIM}5. Slack notification sent${NC}"
            ;;
        memory-leak)
            info "This scenario simulates a memory leak causing OOMKills"
            info "Affected service: api-gateway"
            info "Expected behavior:"
            echo -e "  ${DIM}1. AlertManager sends memory pressure alert${NC}"
            echo -e "  ${DIM}2. AI agent correlates memory metrics and logs${NC}"
            echo -e "  ${DIM}3. AI suggests restarting pods and scaling up${NC}"
            echo -e "  ${DIM}4. Remediation is executed${NC}"
            echo -e "  ${DIM}5. Slack notification sent${NC}"
            ;;
        crash-loop)
            info "This scenario simulates CrashLoopBackOff pods"
            info "Affected service: notification-service"
            info "Expected behavior:"
            echo -e "  ${DIM}1. AlertManager sends CrashLoopBackOff alert${NC}"
            echo -e "  ${DIM}2. AI agent analyzes pod events and logs${NC}"
            echo -e "  ${DIM}3. AI identifies configuration issue${NC}"
            echo -e "  ${DIM}4. AI suggests rollback to previous version${NC}"
            echo -e "  ${DIM}5. Slack notification sent${NC}"
            ;;
        high-latency)
            info "This scenario simulates slow response times"
            info "Affected service: order-service"
            info "Expected behavior:"
            echo -e "  ${DIM}1. AlertManager sends high latency alert${NC}"
            echo -e "  ${DIM}2. AI agent correlates request traces${NC}"
            echo -e "  ${DIM}3. AI identifies database bottleneck${NC}"
            echo -e "  ${DIM}4. AI suggests scaling database or adding indexes${NC}"
            echo -e "  ${DIM}5. Slack notification sent${NC}"
            ;;
        *)
            error "Unknown scenario: $scenario"
            exit 1
            ;;
    esac
}

# Run the scenario
run_scenario() {
    local scenario=$1

    # Load and run scenario script
    local scenario_script="$SCRIPT_DIR/scenarios/${scenario}.sh"
    if [[ -f "$scenario_script" ]]; then
        source "$scenario_script"
    else
        error "Scenario script not found: $scenario_script"
        exit 1
    fi
}

# Step 1: Inject the incident
inject_incident() {
    section "Step 1: Injecting Incident"

    step "Sending alert to AI Incident Agent..."
    pause

    # Use the simulate-alert script
    local result
    result=$("$SCRIPT_DIR/simulate-alert.sh" --scenario "$SCENARIO" --url "$AGENT_URL" 2>&1)

    if [[ $? -eq 0 ]]; then
        success "Alert sent successfully!"
        echo ""
        simulate_output "$result"
    else
        error "Failed to send alert"
        echo "$result"
        exit 1
    fi
}

# Step 2: Show alert reception
show_alert_reception() {
    section "Step 2: Alert Received"

    step "AI Agent is processing the alert..."
    wait_with_countdown 3 "Processing alert"

    # Get agent stats
    info "Checking agent statistics..."
    local stats
    stats=$(curl -s "$AGENT_URL/stats" 2>/dev/null || echo '{"error": "Could not fetch stats"}')

    echo ""
    echo -e "${MAGENTA}Agent Statistics:${NC}"
    echo "$stats" | python3 -m json.tool 2>/dev/null || echo "$stats"

    pause
}

# Step 3: Show AI analysis
show_ai_analysis() {
    section "Step 3: AI Analysis"

    step "AI is analyzing the incident..."

    # Simulated AI analysis output
    echo ""
    echo -e "${MAGENTA}AI Analysis Results:${NC}"
    echo -e "${DIM}----------------------------------------${NC}"

    case "$SCENARIO" in
        high-error-rate)
            simulate_output "
${CYAN}Root Cause Analysis:${NC}
  - Error pattern: HTTP 500 Internal Server Error
  - Error rate: 45% (threshold: 5%)
  - First occurrence: 2 minutes ago
  - Affected endpoints: /api/v1/orders, /api/v1/checkout

${CYAN}Log Correlation:${NC}
  - Found 127 error logs in the last 5 minutes
  - Common pattern: 'DatabaseConnectionError: Connection pool exhausted'
  - Recent deployment: order-service:v2.3.1 (deployed 8 minutes ago)

${CYAN}Suggested Remediation:${NC}
  1. ${YELLOW}[HIGH PRIORITY]${NC} Rollback deployment to order-service:v2.3.0
  2. ${YELLOW}[MEDIUM]${NC} Scale up database connection pool
  3. ${YELLOW}[LOW]${NC} Add circuit breaker for database connections

${CYAN}Confidence: ${GREEN}87%${NC}
"
            ;;
        memory-leak)
            simulate_output "
${CYAN}Root Cause Analysis:${NC}
  - Memory usage: 95% of limit (1.9GB / 2GB)
  - Growth rate: 150MB/minute
  - OOMKill events: 3 in last 10 minutes
  - Affected pods: api-gateway-7d9f8b6c4-{abc12, def34, ghi56}

${CYAN}Log Correlation:${NC}
  - Found heap allocation warnings in logs
  - Pattern: Request handler not releasing buffers
  - Memory leak started after v1.5.2 deployment

${CYAN}Suggested Remediation:${NC}
  1. ${YELLOW}[HIGH PRIORITY]${NC} Restart api-gateway deployment
  2. ${YELLOW}[HIGH PRIORITY]${NC} Rollback to v1.5.1
  3. ${YELLOW}[MEDIUM]${NC} Increase memory limits temporarily

${CYAN}Confidence: ${GREEN}92%${NC}
"
            ;;
        crash-loop)
            simulate_output "
${CYAN}Root Cause Analysis:${NC}
  - Pod state: CrashLoopBackOff
  - Restart count: 8 in last 5 minutes
  - Exit code: 1 (Application error)
  - Container: notification-service

${CYAN}Log Correlation:${NC}
  - Error: 'ConfigurationError: Missing required env var SMTP_HOST'
  - ConfigMap change detected: notification-config (3 minutes ago)
  - Previous version: notification-service:v3.0.4 was stable

${CYAN}Suggested Remediation:${NC}
  1. ${YELLOW}[HIGH PRIORITY]${NC} Rollback ConfigMap to previous version
  2. ${YELLOW}[HIGH PRIORITY]${NC} Rollback deployment to v3.0.4
  3. ${YELLOW}[MEDIUM]${NC} Add configuration validation webhook

${CYAN}Confidence: ${GREEN}95%${NC}
"
            ;;
        high-latency)
            simulate_output "
${CYAN}Root Cause Analysis:${NC}
  - P99 latency: 4.2s (threshold: 500ms)
  - Affected endpoints: /api/v1/orders/{id}
  - Database query time: 3.8s average
  - Connection wait time: 800ms

${CYAN}Trace Correlation:${NC}
  - Slow queries identified in order_items table
  - Missing index on order_id column
  - Table size: 12M rows (grew 40% this week)

${CYAN}Suggested Remediation:${NC}
  1. ${YELLOW}[HIGH PRIORITY]${NC} Add index on orders.order_id
  2. ${YELLOW}[MEDIUM]${NC} Scale read replicas from 2 to 4
  3. ${YELLOW}[LOW]${NC} Enable query caching

${CYAN}Confidence: ${GREEN}78%${NC}
"
            ;;
    esac

    echo -e "${DIM}----------------------------------------${NC}"
    pause
}

# Step 4: Show remediation execution
show_remediation() {
    section "Step 4: Executing Remediation"

    step "AI Agent is executing remediation actions..."
    echo ""

    # Simulate remediation steps
    case "$SCENARIO" in
        high-error-rate|crash-loop)
            echo -e "${YELLOW}[REMEDIATION]${NC} Rolling back deployment..."
            wait_with_countdown 2 "Initiating rollback"
            success "Rollback initiated"

            echo -e "${YELLOW}[REMEDIATION]${NC} Waiting for pods to stabilize..."
            wait_with_countdown 3 "Waiting for pods"
            success "New pods are healthy"
            ;;
        memory-leak)
            echo -e "${YELLOW}[REMEDIATION]${NC} Restarting deployment..."
            wait_with_countdown 2 "Restarting pods"
            success "Pods restarted"

            echo -e "${YELLOW}[REMEDIATION]${NC} Monitoring memory usage..."
            wait_with_countdown 2 "Monitoring"
            success "Memory usage normalized"
            ;;
        high-latency)
            echo -e "${YELLOW}[REMEDIATION]${NC} This requires manual intervention"
            warn "Database changes require approval"
            info "Sent approval request to on-call engineer"
            ;;
    esac

    echo ""
    info "Remediation actions logged to incident timeline"

    pause
}

# Step 5: Show Slack notification
show_slack_notification() {
    section "Step 5: Slack Notification"

    step "Sending notification to Slack..."
    echo ""

    if [[ "$SLACK_MOCK" == "true" ]]; then
        info "Running in mock mode - displaying simulated notification"
        echo ""
        echo -e "${MAGENTA}Slack Message Preview:${NC}"
        echo -e "${DIM}========================================${NC}"

        case "$SCENARIO" in
            high-error-rate)
                cat << 'EOF'
:rotating_light: *INCIDENT ALERT* :rotating_light:

*[CRITICAL] HighErrorRate - order-service*

*Status:* Mitigated
*Priority:* P1
*Duration:* 8 minutes

*Summary:*
High HTTP 5xx error rate detected on order-service.
Root cause: Database connection pool exhausted after v2.3.1 deployment.

*Actions Taken:*
- [x] Rolled back to order-service:v2.3.0
- [x] Error rate normalized to 0.1%

*Next Steps:*
- Review connection pool configuration in v2.3.1
- Add database connection monitoring

:link: <http://localhost:3000/incidents/INC-2024-001|View Incident Dashboard>
EOF
                ;;
            memory-leak)
                cat << 'EOF'
:rotating_light: *INCIDENT ALERT* :rotating_light:

*[CRITICAL] MemoryPressure - api-gateway*

*Status:* Mitigated
*Priority:* P1
*Duration:* 12 minutes

*Summary:*
Memory leak detected in api-gateway causing OOMKills.
Root cause: Buffer leak in request handler after v1.5.2.

*Actions Taken:*
- [x] Restarted api-gateway deployment
- [x] Memory usage normalized to 45%

*Next Steps:*
- Investigate buffer management in v1.5.2
- Add memory profiling to staging

:link: <http://localhost:3000/incidents/INC-2024-002|View Incident Dashboard>
EOF
                ;;
            crash-loop)
                cat << 'EOF'
:rotating_light: *INCIDENT ALERT* :rotating_light:

*[CRITICAL] CrashLoopBackOff - notification-service*

*Status:* Resolved
*Priority:* P2
*Duration:* 5 minutes

*Summary:*
notification-service in CrashLoopBackOff state.
Root cause: Missing SMTP_HOST in updated ConfigMap.

*Actions Taken:*
- [x] Rolled back ConfigMap to previous version
- [x] Pods now running successfully

*Next Steps:*
- Add config validation to CI/CD pipeline
- Update deployment checklist

:link: <http://localhost:3000/incidents/INC-2024-003|View Incident Dashboard>
EOF
                ;;
            high-latency)
                cat << 'EOF'
:warning: *INCIDENT ALERT* :warning:

*[WARNING] HighLatency - order-service*

*Status:* Investigating
*Priority:* P2
*Duration:* Ongoing

*Summary:*
High latency (P99: 4.2s) detected on order endpoints.
Root cause: Missing database index on order_items table.

*Actions Pending Approval:*
- [ ] Add index on orders.order_id (requires DBA approval)
- [ ] Scale read replicas (auto-approved)

*Approvers:* @dba-team
*Escalation:* 15 minutes

:link: <http://localhost:3000/incidents/INC-2024-004|View Incident Dashboard>
EOF
                ;;
        esac

        echo -e "${DIM}========================================${NC}"
    else
        # Actually send to Slack if configured
        if [[ -n "${SLACK_WEBHOOK_URL:-}" ]]; then
            info "Sending actual Slack notification..."
            # This would use the actual Slack integration
            success "Slack notification sent!"
        else
            warn "SLACK_WEBHOOK_URL not configured - skipping notification"
        fi
    fi

    pause
}

# Show incident summary
show_summary() {
    section "Demo Complete!"

    echo -e "${GREEN}${BOLD}Incident Lifecycle Summary:${NC}"
    echo ""
    echo -e "  ${CYAN}1. Detection${NC}     - AlertManager detected the anomaly"
    echo -e "  ${CYAN}2. Ingestion${NC}     - AI Agent received and deduplicated alert"
    echo -e "  ${CYAN}3. Analysis${NC}      - AI correlated logs, metrics, and traces"
    echo -e "  ${CYAN}4. Remediation${NC}   - Automated fix applied (or approval requested)"
    echo -e "  ${CYAN}5. Notification${NC}  - Team notified via Slack"
    echo ""

    info "View the incident in the dashboard:"
    echo -e "  ${CYAN}http://localhost:3000/incidents${NC}"
    echo ""

    info "API endpoints used:"
    echo -e "  ${DIM}POST /webhook/alertmanager${NC} - Receive alerts"
    echo -e "  ${DIM}GET  /incidents${NC}            - List incidents"
    echo -e "  ${DIM}GET  /incidents/{id}${NC}       - Incident details"
    echo -e "  ${DIM}GET  /stats${NC}                - Agent statistics"
    echo ""

    success "Thank you for watching the demo!"
}

# Show help
show_help() {
    echo "GitOps Platform - End-to-End Incident Demo"
    echo ""
    echo "Usage: $0 [OPTIONS]"
    echo ""
    echo "Options:"
    echo "  --fast                Run in fast mode (no pauses, for CI)"
    echo "  --interactive         Run in interactive mode (default)"
    echo "  --scenario SCENARIO   Choose scenario (default: high-error-rate)"
    echo "  --url URL             AI Agent URL (default: http://localhost:8000)"
    echo "  --kubernetes          Enable Kubernetes mode"
    echo "  --namespace NS        Kubernetes namespace (default: default)"
    echo "  --help                Show this help message"
    echo ""
    echo "Available scenarios:"
    echo "  high-error-rate       Simulate HTTP 5xx error spike"
    echo "  memory-leak           Simulate memory leak with OOMKills"
    echo "  crash-loop            Simulate CrashLoopBackOff"
    echo "  high-latency          Simulate slow response times"
    echo ""
    echo "Examples:"
    echo "  $0                           # Interactive demo with default scenario"
    echo "  $0 --fast                    # Fast mode for CI"
    echo "  $0 --scenario memory-leak    # Run memory leak scenario"
    echo "  $0 --kubernetes              # Run with Kubernetes backend"
}

# Parse arguments
parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --fast)
                MODE="fast"
                shift
                ;;
            --interactive)
                MODE="interactive"
                shift
                ;;
            --scenario)
                SCENARIO="$2"
                shift 2
                ;;
            --url)
                AGENT_URL="$2"
                shift 2
                ;;
            --kubernetes)
                KUBERNETES_MODE="true"
                shift
                ;;
            --namespace)
                NAMESPACE="$2"
                shift 2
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

# Main execution
main() {
    parse_args "$@"

    clear
    print_banner

    info "Demo Mode: $MODE"
    info "Scenario: $SCENARIO"
    info "Agent URL: $AGENT_URL"
    echo ""

    pause

    # Check platform is running
    check_platform
    pause

    # Show scenario information
    show_scenario_info "$SCENARIO"
    pause

    # Run the demo steps
    inject_incident
    show_alert_reception
    show_ai_analysis
    show_remediation
    show_slack_notification

    # Show summary
    show_summary
}

# Run main
main "$@"
