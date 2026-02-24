#!/bin/bash
# =============================================================================
# Network Partition Chaos Experiment Runner
# Target: order-service to database communication
# Purpose: Validate circuit breaker and graceful failure handling
# =============================================================================

set -euo pipefail

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPERIMENT_NAME="order-service-network-partition"
NAMESPACE="${NAMESPACE:-order-service}"
CHAOS_NAMESPACE="${CHAOS_NAMESPACE:-litmus}"
TIMEOUT="${TIMEOUT:-300}"  # 5 minutes (experiment is 2 min + buffer)
DRY_RUN="${DRY_RUN:-false}"
SKIP_CONFIRM="${SKIP_CONFIRM:-false}"

# Thresholds
CIRCUIT_BREAKER_TIMEOUT="${CIRCUIT_BREAKER_TIMEOUT:-30}"
RECOVERY_TIMEOUT="${RECOVERY_TIMEOUT:-60}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Logging functions
log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Cleanup function
cleanup() {
    local exit_code=$?
    log_info "Running cleanup..."

    if [[ "${CLEANUP_ON_EXIT:-true}" == "true" ]]; then
        # Delete chaos engine
        kubectl delete chaosengine "${EXPERIMENT_NAME}" -n "${NAMESPACE}" --ignore-not-found=true 2>/dev/null || true

        # Ensure network is restored (safety measure)
        restore_network
    fi

    if [[ $exit_code -ne 0 ]]; then
        log_error "Experiment failed or was interrupted. Exit code: $exit_code"
        collect_failure_artifacts
    fi

    log_info "Cleanup complete"
    exit $exit_code
}

# Restore network (safety measure)
restore_network() {
    log_info "Ensuring network connectivity is restored..."

    # Delete any lingering network policies created by chaos
    kubectl delete networkpolicy -n "${NAMESPACE}" -l chaos=litmus --ignore-not-found=true 2>/dev/null || true

    # Force delete any stuck chaos pods
    kubectl delete pods -n "${NAMESPACE}" -l app=chaos-network --force --grace-period=0 --ignore-not-found=true 2>/dev/null || true

    log_info "Network restoration complete"
}

# Collect artifacts on failure
collect_failure_artifacts() {
    local artifact_dir="/tmp/chaos-artifacts/${EXPERIMENT_NAME}/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "${artifact_dir}"

    log_info "Collecting failure artifacts to ${artifact_dir}"

    # Pod states
    kubectl get pods -n "${NAMESPACE}" -o yaml > "${artifact_dir}/pods.yaml" 2>/dev/null || true

    # Network policies
    kubectl get networkpolicy -n "${NAMESPACE}" -o yaml > "${artifact_dir}/networkpolicies.yaml" 2>/dev/null || true

    # Events
    kubectl get events -n "${NAMESPACE}" --sort-by='.lastTimestamp' > "${artifact_dir}/events.txt" 2>/dev/null || true

    # Chaos result
    kubectl get chaosresult -n "${NAMESPACE}" -o yaml > "${artifact_dir}/chaosresult.yaml" 2>/dev/null || true

    # Database connectivity test
    kubectl exec -n "${NAMESPACE}" deploy/order-service -- nc -zv postgres.database.svc.cluster.local 5432 > "${artifact_dir}/db-connectivity.txt" 2>&1 || true

    # Container logs
    for pod in $(kubectl get pods -n "${NAMESPACE}" -l app=order-service -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do
        kubectl logs "${pod}" -n "${NAMESPACE}" --tail=500 > "${artifact_dir}/logs-${pod}.txt" 2>/dev/null || true
    done

    log_info "Artifacts saved to ${artifact_dir}"
}

# Pre-flight checks
preflight_checks() {
    log_info "Running pre-flight checks..."
    local checks_passed=true

    # Check 1: kubectl access
    if ! kubectl cluster-info &>/dev/null; then
        log_error "Cannot connect to Kubernetes cluster"
        checks_passed=false
    else
        log_success "Kubernetes cluster accessible"
    fi

    # Check 2: Target namespace exists
    if ! kubectl get namespace "${NAMESPACE}" &>/dev/null; then
        log_error "Target namespace '${NAMESPACE}' does not exist"
        checks_passed=false
    else
        log_success "Target namespace '${NAMESPACE}' exists"
    fi

    # Check 3: Target pods exist and are running
    local pod_count
    pod_count=$(kubectl get pods -n "${NAMESPACE}" -l app=order-service --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' ')
    if [[ "${pod_count}" -lt 1 ]]; then
        log_error "No running order-service pods found"
        checks_passed=false
    else
        log_success "Found ${pod_count} running order-service pod(s)"
    fi

    # Check 4: Database service is accessible
    local db_endpoint
    db_endpoint=$(kubectl get endpoints -n database postgres -o jsonpath='{.subsets[0].addresses[0].ip}' 2>/dev/null || echo "")
    if [[ -z "${db_endpoint}" ]]; then
        log_warn "Database endpoint not found - experiment will use service name"
    else
        log_success "Database endpoint found: ${db_endpoint}"
    fi

    # Check 5: Current database connectivity
    if kubectl exec -n "${NAMESPACE}" deploy/order-service -- nc -zv postgres.database.svc.cluster.local 5432 2>&1 | grep -q "succeeded"; then
        log_success "Database connectivity verified"
    else
        log_warn "Cannot verify database connectivity - service may not be accessible"
    fi

    # Check 6: LitmusChaos operator is running
    if ! kubectl get pods -n "${CHAOS_NAMESPACE}" -l app=chaos-operator --field-selector=status.phase=Running -o name &>/dev/null; then
        log_warn "LitmusChaos operator may not be running"
    else
        log_success "LitmusChaos operator is running"
    fi

    # Check 7: No active chaos experiments
    local active_engines
    active_engines=$(kubectl get chaosengine -n "${NAMESPACE}" -o jsonpath='{.items[?(@.status.engineStatus=="active")].metadata.name}' 2>/dev/null || echo "")
    if [[ -n "${active_engines}" ]]; then
        log_error "Active chaos experiments found: ${active_engines}"
        checks_passed=false
    else
        log_success "No active chaos experiments"
    fi

    # Check 8: Environment safety check
    local context
    context=$(kubectl config current-context)
    if [[ "${context}" =~ prod|production ]]; then
        log_error "PRODUCTION ENVIRONMENT DETECTED: ${context}"
        if [[ "${ALLOW_PRODUCTION:-false}" != "true" ]]; then
            checks_passed=false
        fi
    else
        log_success "Environment check passed (context: ${context})"
    fi

    # Check 9: Circuit breaker metrics available
    if kubectl exec -n "${NAMESPACE}" deploy/order-service -- wget -q -O - http://localhost:8080/metrics 2>/dev/null | grep -q "circuit_breaker"; then
        log_success "Circuit breaker metrics available"
    else
        log_warn "Circuit breaker metrics not found - manual verification may be needed"
    fi

    if [[ "${checks_passed}" == "false" ]]; then
        log_error "Pre-flight checks failed. Aborting experiment."
        exit 1
    fi

    log_success "All pre-flight checks passed"
}

# User confirmation
confirm_execution() {
    if [[ "${SKIP_CONFIRM}" == "true" ]]; then
        return 0
    fi

    echo ""
    log_warn "=========================================="
    log_warn "         CHAOS EXPERIMENT WARNING         "
    log_warn "=========================================="
    echo ""
    echo "Experiment: ${EXPERIMENT_NAME}"
    echo "Target: order-service pods in namespace '${NAMESPACE}'"
    echo "Action: Network partition to database (100% packet loss)"
    echo "Duration: 2 minutes"
    echo ""
    echo "Expected behavior:"
    echo "  - Circuit breaker should open within ${CIRCUIT_BREAKER_TIMEOUT}s"
    echo "  - Service should return graceful fallback responses"
    echo "  - No 500 errors during partition"
    echo "  - Connection restored after experiment"
    echo ""
    log_warn "This will temporarily break database connectivity!"
    echo ""
    read -p "Are you sure you want to continue? (yes/no): " confirm

    if [[ "${confirm}" != "yes" ]]; then
        log_info "Experiment cancelled by user"
        exit 0
    fi
}

# Apply chaos experiment
apply_experiment() {
    log_info "Applying chaos experiment..."

    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "DRY RUN: Would apply experiment.yaml"
        kubectl apply -f "${SCRIPT_DIR}/experiment.yaml" --dry-run=client
        return 0
    fi

    kubectl apply -f "${SCRIPT_DIR}/experiment.yaml"
    log_success "Chaos experiment applied"
}

# Monitor experiment with network focus
monitor_experiment() {
    log_info "Monitoring experiment progress..."

    local start_time
    start_time=$(date +%s)
    local end_time=$((start_time + TIMEOUT))
    local circuit_opened=false
    local circuit_open_time=""

    while true; do
        local current_time
        current_time=$(date +%s)

        if [[ ${current_time} -ge ${end_time} ]]; then
            log_error "Experiment timed out after ${TIMEOUT} seconds"
            return 1
        fi

        # Get engine status
        local engine_status
        engine_status=$(kubectl get chaosengine "${EXPERIMENT_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.engineStatus}' 2>/dev/null || echo "unknown")

        # Check database connectivity
        local db_connected="NO"
        if kubectl exec -n "${NAMESPACE}" deploy/order-service -- timeout 2 nc -zv postgres.database.svc.cluster.local 5432 2>&1 | grep -q "succeeded"; then
            db_connected="YES"
        fi

        # Check if circuit breaker opened (via API response or metrics)
        local api_response
        api_response=$(kubectl exec -n "${NAMESPACE}" deploy/order-service -- wget -q -O - http://localhost:8080/api/v1/orders/health-check 2>/dev/null | head -c 50 || echo "ERROR")

        if [[ "${api_response}" == *"circuit"* || "${api_response}" == *"unavailable"* || "${api_response}" == *"fallback"* ]] && [[ "${circuit_opened}" == "false" ]]; then
            circuit_opened=true
            circuit_open_time=$((current_time - start_time))
            log_success "Circuit breaker opened after ${circuit_open_time}s"
        fi

        local elapsed=$((current_time - start_time))
        echo -ne "\r[${elapsed}s] Status: ${engine_status} | DB Connected: ${db_connected} | Circuit Open: ${circuit_opened}    "

        # Check for completion
        if [[ "${engine_status}" == "completed" ]]; then
            echo ""
            log_success "Experiment completed"
            return 0
        fi

        # Check for failure
        if [[ "${engine_status}" == "stopped" ]]; then
            echo ""
            log_error "Experiment was stopped"
            return 1
        fi

        sleep 5
    done
}

# Verify recovery
verify_recovery() {
    log_info "Verifying service recovery..."

    local recovery_start
    recovery_start=$(date +%s)
    local recovery_end=$((recovery_start + RECOVERY_TIMEOUT))

    while true; do
        local current_time
        current_time=$(date +%s)

        if [[ ${current_time} -ge ${recovery_end} ]]; then
            log_error "Service did not recover within ${RECOVERY_TIMEOUT} seconds"
            return 1
        fi

        # Check database connectivity restored
        local db_connected=false
        if kubectl exec -n "${NAMESPACE}" deploy/order-service -- timeout 5 nc -zv postgres.database.svc.cluster.local 5432 2>&1 | grep -q "succeeded"; then
            db_connected=true
        fi

        # Check API health
        local health_status
        health_status=$(kubectl exec -n "${NAMESPACE}" deploy/order-service -- wget -q -O - http://localhost:8080/api/v1/orders/health-check 2>/dev/null || echo "UNHEALTHY")

        if [[ "${db_connected}" == "true" ]] && [[ "${health_status}" == *"healthy"* || "${health_status}" == *"ok"* ]]; then
            log_success "Service has recovered"
            log_info "Database connectivity restored"
            log_info "API health check passed"
            return 0
        fi

        local elapsed=$((current_time - recovery_start))
        echo -ne "\rWaiting for recovery... [${elapsed}s] DB: ${db_connected}    "
        sleep 5
    done
}

# Check experiment results
check_results() {
    log_info "Checking experiment results..."

    # Get chaos result
    local result_name="${EXPERIMENT_NAME}-pod-network-partition"
    local verdict
    verdict=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.verdict}' 2>/dev/null || echo "Unknown")

    local probe_success
    probe_success=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.probeSuccessPercentage}' 2>/dev/null || echo "0")

    echo ""
    echo "=========================================="
    echo "         EXPERIMENT RESULTS              "
    echo "=========================================="
    echo "Verdict: ${verdict}"
    echo "Probe Success Rate: ${probe_success}%"
    echo "=========================================="
    echo ""

    # Verify recovery
    verify_recovery
    local recovery_status=$?

    # Final verdict
    if [[ "${verdict}" == "Pass" ]] && [[ "${recovery_status}" -eq 0 ]]; then
        log_success "EXPERIMENT PASSED"
        echo ""
        echo "Key findings:"
        echo "  - Network partition was successfully injected"
        echo "  - Circuit breaker activated correctly"
        echo "  - Service provided graceful fallback responses"
        echo "  - Database connectivity recovered"
        return 0
    else
        log_error "EXPERIMENT FAILED"
        return 1
    fi
}

# Generate report
generate_report() {
    local report_file="/tmp/chaos-report-${EXPERIMENT_NAME}-$(date +%Y%m%d-%H%M%S).json"

    log_info "Generating experiment report..."

    local result_name="${EXPERIMENT_NAME}-pod-network-partition"

    kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o json > "${report_file}" 2>/dev/null || true

    log_info "Report saved to: ${report_file}"
}

# Main execution
main() {
    trap cleanup EXIT INT TERM

    echo ""
    log_info "=========================================="
    log_info "   Network Partition Chaos Experiment    "
    log_info "=========================================="
    echo ""

    # Run pre-flight checks
    preflight_checks

    # Confirm with user
    confirm_execution

    # Apply experiment
    apply_experiment

    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "Dry run complete. No experiment was executed."
        exit 0
    fi

    # Monitor progress
    monitor_experiment

    # Check results
    check_results
    local result=$?

    # Generate report
    generate_report

    exit ${result}
}

# Run main
main "$@"
