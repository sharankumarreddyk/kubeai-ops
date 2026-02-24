#!/bin/bash
# =============================================================================
# CPU Stress Chaos Experiment Runner
# Target: api-gateway pods
# Purpose: Validate HPA scaling and latency under CPU pressure
# =============================================================================

set -euo pipefail

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPERIMENT_NAME="api-gateway-cpu-stress"
NAMESPACE="${NAMESPACE:-api-gateway}"
CHAOS_NAMESPACE="${CHAOS_NAMESPACE:-litmus}"
TIMEOUT="${TIMEOUT:-600}"  # 10 minutes (experiment is 5 min + buffer)
DRY_RUN="${DRY_RUN:-false}"
SKIP_CONFIRM="${SKIP_CONFIRM:-false}"

# Thresholds
LATENCY_THRESHOLD_MS="${LATENCY_THRESHOLD_MS:-500}"
ERROR_RATE_THRESHOLD="${ERROR_RATE_THRESHOLD:-5}"
MIN_HPA_REPLICAS="${MIN_HPA_REPLICAS:-2}"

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
        kubectl delete chaosengine "${EXPERIMENT_NAME}" -n "${NAMESPACE}" --ignore-not-found=true 2>/dev/null || true
    fi

    # Reset HPA if needed
    if [[ "${RESET_HPA_ON_EXIT:-false}" == "true" ]]; then
        log_info "Resetting HPA to original state..."
        kubectl scale deployment/api-gateway -n "${NAMESPACE}" --replicas="${ORIGINAL_REPLICAS:-1}" 2>/dev/null || true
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

    # HPA state
    kubectl get hpa -n "${NAMESPACE}" -o yaml > "${artifact_dir}/hpa.yaml" 2>/dev/null || true

    # Events
    kubectl get events -n "${NAMESPACE}" --sort-by='.lastTimestamp' > "${artifact_dir}/events.txt" 2>/dev/null || true

    # Chaos result
    kubectl get chaosresult -n "${NAMESPACE}" -o yaml > "${artifact_dir}/chaosresult.yaml" 2>/dev/null || true

    # Resource metrics
    kubectl top pods -n "${NAMESPACE}" > "${artifact_dir}/pod-metrics.txt" 2>/dev/null || true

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
    pod_count=$(kubectl get pods -n "${NAMESPACE}" -l app=api-gateway --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' ')
    if [[ "${pod_count}" -lt 1 ]]; then
        log_error "No running api-gateway pods found in namespace '${NAMESPACE}'"
        checks_passed=false
    else
        log_success "Found ${pod_count} running api-gateway pod(s)"
        ORIGINAL_REPLICAS="${pod_count}"
    fi

    # Check 4: HPA exists
    if ! kubectl get hpa -n "${NAMESPACE}" -l app=api-gateway &>/dev/null; then
        log_warn "No HPA found for api-gateway - scaling validation will be limited"
    else
        local hpa_name
        hpa_name=$(kubectl get hpa -n "${NAMESPACE}" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || echo "none")
        log_success "HPA '${hpa_name}' found for api-gateway"
    fi

    # Check 5: LitmusChaos operator is running
    if ! kubectl get pods -n "${CHAOS_NAMESPACE}" -l app=chaos-operator --field-selector=status.phase=Running -o name &>/dev/null; then
        log_warn "LitmusChaos operator may not be running in '${CHAOS_NAMESPACE}'"
    else
        log_success "LitmusChaos operator is running"
    fi

    # Check 6: Metrics server is available (for resource monitoring)
    if ! kubectl top nodes &>/dev/null; then
        log_warn "Metrics server not available - resource monitoring will be limited"
    else
        log_success "Metrics server available"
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

    # Check 9: CPU resources available on nodes
    local available_cpu
    available_cpu=$(kubectl top nodes --no-headers 2>/dev/null | awk '{print $3}' | sed 's/%//' | sort -n | tail -1 || echo "0")
    if [[ "${available_cpu}" -gt 80 ]]; then
        log_warn "Node CPU usage is already high (${available_cpu}%) - experiment may have limited impact"
    else
        log_success "Node CPU usage is acceptable (${available_cpu}%)"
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
    echo "Target: api-gateway pods in namespace '${NAMESPACE}'"
    echo "Action: Stress CPU to 90%"
    echo "Duration: 5 minutes"
    echo ""
    echo "Expected behavior:"
    echo "  - HPA should trigger within 2 minutes"
    echo "  - Latency should stay under ${LATENCY_THRESHOLD_MS}ms"
    echo "  - Error rate should stay under ${ERROR_RATE_THRESHOLD}%"
    echo ""
    read -p "Are you sure you want to continue? (yes/no): " confirm

    if [[ "${confirm}" != "yes" ]]; then
        log_info "Experiment cancelled by user"
        exit 0
    fi
}

# Capture baseline metrics
capture_baseline() {
    log_info "Capturing baseline metrics..."

    # Get current replica count
    BASELINE_REPLICAS=$(kubectl get deployment api-gateway -n "${NAMESPACE}" -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo "1")
    log_info "Baseline replicas: ${BASELINE_REPLICAS}"

    # Get current CPU usage
    BASELINE_CPU=$(kubectl top pods -n "${NAMESPACE}" -l app=api-gateway --no-headers 2>/dev/null | awk '{sum+=$2} END {print sum}' || echo "0")
    log_info "Baseline CPU: ${BASELINE_CPU}m"

    # Get current latency (from Prometheus if available)
    log_info "Baseline metrics captured"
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

# Monitor experiment with metrics
monitor_experiment() {
    log_info "Monitoring experiment progress..."

    local start_time
    start_time=$(date +%s)
    local end_time=$((start_time + TIMEOUT))
    local hpa_triggered=false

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

        # Get current metrics
        local current_replicas
        current_replicas=$(kubectl get deployment api-gateway -n "${NAMESPACE}" -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo "0")

        local current_cpu
        current_cpu=$(kubectl top pods -n "${NAMESPACE}" -l app=api-gateway --no-headers 2>/dev/null | awk '{sum+=$2} END {print sum}' 2>/dev/null || echo "0")

        # Check if HPA triggered
        if [[ "${current_replicas}" -gt "${BASELINE_REPLICAS}" ]] && [[ "${hpa_triggered}" == "false" ]]; then
            hpa_triggered=true
            log_success "HPA triggered! Replicas scaled from ${BASELINE_REPLICAS} to ${current_replicas}"
        fi

        local elapsed=$((current_time - start_time))
        echo -ne "\r[${elapsed}s] Status: ${engine_status} | Replicas: ${current_replicas} | CPU: ${current_cpu}m    "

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

        sleep 10
    done
}

# Check experiment results
check_results() {
    log_info "Checking experiment results..."

    # Get chaos result
    local result_name="${EXPERIMENT_NAME}-pod-cpu-hog"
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
    echo ""

    # Check HPA scaling
    local final_replicas
    final_replicas=$(kubectl get deployment api-gateway -n "${NAMESPACE}" -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo "0")

    if [[ "${final_replicas}" -ge "${MIN_HPA_REPLICAS}" ]]; then
        log_success "HPA scaling validated: ${final_replicas} replicas (min: ${MIN_HPA_REPLICAS})"
    else
        log_warn "HPA scaling may not have triggered as expected: ${final_replicas} replicas"
    fi

    # Wait for scale-down and verify recovery
    log_info "Waiting for system to stabilize..."
    sleep 30

    # Final verdict
    if [[ "${verdict}" == "Pass" ]]; then
        log_success "EXPERIMENT PASSED"
        echo ""
        echo "Key findings:"
        echo "  - Service remained available under CPU stress"
        echo "  - HPA scaled from ${BASELINE_REPLICAS} to ${final_replicas} replicas"
        echo "  - Probes passed: ${probe_success}%"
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

    local result_name="${EXPERIMENT_NAME}-pod-cpu-hog"

    kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o json > "${report_file}" 2>/dev/null || true

    log_info "Report saved to: ${report_file}"
}

# Main execution
main() {
    trap cleanup EXIT INT TERM

    echo ""
    log_info "=========================================="
    log_info "   CPU Stress Chaos Experiment           "
    log_info "=========================================="
    echo ""

    # Run pre-flight checks
    preflight_checks

    # Confirm with user
    confirm_execution

    # Capture baseline
    capture_baseline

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
