#!/bin/bash
# =============================================================================
# Pod Kill Chaos Experiment Runner
# Target: order-service pods
# Purpose: Validate service recovery and data consistency
# =============================================================================

set -euo pipefail

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPERIMENT_NAME="order-service-pod-kill"
NAMESPACE="${NAMESPACE:-order-service}"
CHAOS_NAMESPACE="${CHAOS_NAMESPACE:-litmus}"
TIMEOUT="${TIMEOUT:-300}"
DRY_RUN="${DRY_RUN:-false}"
SKIP_CONFIRM="${SKIP_CONFIRM:-false}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Logging functions
log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Cleanup function for rollback
cleanup() {
    local exit_code=$?
    log_info "Running cleanup..."

    if [[ "${CLEANUP_ON_EXIT:-true}" == "true" ]]; then
        kubectl delete chaosengine "${EXPERIMENT_NAME}" -n "${NAMESPACE}" --ignore-not-found=true 2>/dev/null || true
    fi

    if [[ $exit_code -ne 0 ]]; then
        log_error "Experiment failed or was interrupted. Exit code: $exit_code"
        collect_failure_artifacts
    fi

    log_info "Cleanup complete"
    exit $exit_code
}

# Collect artifacts on failure
collect_failure_artifacts() {
    local artifact_dir="/tmp/chaos-artifacts/${EXPERIMENT_NAME}/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "${artifact_dir}"

    log_info "Collecting failure artifacts to ${artifact_dir}"

    # Pod states
    kubectl get pods -n "${NAMESPACE}" -o yaml > "${artifact_dir}/pods.yaml" 2>/dev/null || true

    # Events
    kubectl get events -n "${NAMESPACE}" --sort-by='.lastTimestamp' > "${artifact_dir}/events.txt" 2>/dev/null || true

    # Chaos result
    kubectl get chaosresult -n "${NAMESPACE}" -o yaml > "${artifact_dir}/chaosresult.yaml" 2>/dev/null || true

    # Pod logs
    for pod in $(kubectl get pods -n "${NAMESPACE}" -l app=order-service -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do
        kubectl logs "${pod}" -n "${NAMESPACE}" --tail=200 > "${artifact_dir}/logs-${pod}.txt" 2>/dev/null || true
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
        log_error "No running order-service pods found in namespace '${NAMESPACE}'"
        checks_passed=false
    else
        log_success "Found ${pod_count} running order-service pod(s)"
    fi

    # Check 4: LitmusChaos operator is running
    if ! kubectl get pods -n "${CHAOS_NAMESPACE}" -l app=chaos-operator --field-selector=status.phase=Running -o name &>/dev/null; then
        log_warn "LitmusChaos operator may not be running in '${CHAOS_NAMESPACE}'"
    else
        log_success "LitmusChaos operator is running"
    fi

    # Check 5: No active chaos experiments
    local active_engines
    active_engines=$(kubectl get chaosengine -n "${NAMESPACE}" -o jsonpath='{.items[?(@.status.engineStatus=="active")].metadata.name}' 2>/dev/null || echo "")
    if [[ -n "${active_engines}" ]]; then
        log_error "Active chaos experiments found: ${active_engines}"
        log_error "Please wait for them to complete or delete them manually"
        checks_passed=false
    else
        log_success "No active chaos experiments"
    fi

    # Check 6: Environment safety check
    local context
    context=$(kubectl config current-context)
    if [[ "${context}" =~ prod|production ]]; then
        log_error "PRODUCTION ENVIRONMENT DETECTED: ${context}"
        log_error "Running chaos experiments in production requires explicit approval"
        if [[ "${ALLOW_PRODUCTION:-false}" != "true" ]]; then
            checks_passed=false
        fi
    else
        log_success "Environment check passed (context: ${context})"
    fi

    # Check 7: Service health
    local health_status
    health_status=$(kubectl exec -n "${NAMESPACE}" deploy/order-service -- wget -q -O - http://localhost:8080/health 2>/dev/null || echo "UNHEALTHY")
    if [[ "${health_status}" != *"healthy"* && "${health_status}" != *"ok"* ]]; then
        log_warn "Service health check returned: ${health_status}"
        log_warn "Service may not be fully healthy before experiment"
    else
        log_success "Service is healthy"
    fi

    # Check 8: PodDisruptionBudget exists
    if kubectl get pdb -n "${NAMESPACE}" -l app=order-service &>/dev/null; then
        log_success "PodDisruptionBudget found for order-service"
    else
        log_warn "No PodDisruptionBudget found - pods may be disrupted without constraint"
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
    echo "Action: Kill 50% of pods"
    echo "Duration: 60 seconds"
    echo ""
    echo "This will intentionally disrupt your service!"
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

# Monitor experiment progress
monitor_experiment() {
    log_info "Monitoring experiment progress..."

    local start_time
    start_time=$(date +%s)
    local end_time=$((start_time + TIMEOUT))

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

        # Get experiment status
        local exp_status
        exp_status=$(kubectl get chaosengine "${EXPERIMENT_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.experiments[0].status}' 2>/dev/null || echo "unknown")

        local elapsed=$((current_time - start_time))
        echo -ne "\r[${elapsed}s] Engine: ${engine_status}, Experiment: ${exp_status}    "

        # Check for completion
        if [[ "${engine_status}" == "completed" ]]; then
            echo ""
            log_success "Experiment completed"
            return 0
        fi

        # Check for failure
        if [[ "${engine_status}" == "stopped" ]] || [[ "${exp_status}" == "Failed" ]]; then
            echo ""
            log_error "Experiment failed"
            return 1
        fi

        sleep 5
    done
}

# Check experiment results
check_results() {
    log_info "Checking experiment results..."

    # Get chaos result
    local result_name="${EXPERIMENT_NAME}-pod-kill"
    local verdict
    verdict=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.verdict}' 2>/dev/null || echo "Unknown")

    local fail_step
    fail_step=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.failStep}' 2>/dev/null || echo "")

    local probe_success
    probe_success=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.probeSuccessPercentage}' 2>/dev/null || echo "0")

    echo ""
    echo "=========================================="
    echo "         EXPERIMENT RESULTS              "
    echo "=========================================="
    echo "Verdict: ${verdict}"
    echo "Probe Success Rate: ${probe_success}%"
    if [[ -n "${fail_step}" ]]; then
        echo "Failed Step: ${fail_step}"
    fi
    echo "=========================================="
    echo ""

    # Verify service recovery
    log_info "Verifying service recovery..."
    sleep 10  # Wait for recovery

    local running_pods
    running_pods=$(kubectl get pods -n "${NAMESPACE}" -l app=order-service --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' ')

    if [[ "${running_pods}" -ge 1 ]]; then
        log_success "Service recovered: ${running_pods} pod(s) running"
    else
        log_error "Service has not recovered: 0 running pods"
        return 1
    fi

    # Final verdict
    if [[ "${verdict}" == "Pass" ]]; then
        log_success "EXPERIMENT PASSED"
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

    local result_name="${EXPERIMENT_NAME}-pod-kill"

    kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o json > "${report_file}" 2>/dev/null || true

    log_info "Report saved to: ${report_file}"
}

# Main execution
main() {
    trap cleanup EXIT INT TERM

    echo ""
    log_info "=========================================="
    log_info "   Pod Kill Chaos Experiment             "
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
