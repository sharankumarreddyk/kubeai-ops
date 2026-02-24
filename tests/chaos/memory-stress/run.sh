#!/bin/bash
# =============================================================================
# Memory Stress Chaos Experiment Runner
# Target: notification-service pods
# Purpose: Validate OOM handling and graceful degradation
# =============================================================================

set -euo pipefail

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPERIMENT_NAME="notification-service-memory-stress"
NAMESPACE="${NAMESPACE:-notification-service}"
CHAOS_NAMESPACE="${CHAOS_NAMESPACE:-litmus}"
TIMEOUT="${TIMEOUT:-400}"  # ~7 minutes (experiment is 3 min + buffer)
DRY_RUN="${DRY_RUN:-false}"
SKIP_CONFIRM="${SKIP_CONFIRM:-false}"

# Thresholds
MAX_RESTARTS="${MAX_RESTARTS:-3}"
RECOVERY_TIMEOUT="${RECOVERY_TIMEOUT:-120}"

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

    # Pod descriptions (includes OOM events)
    kubectl describe pods -n "${NAMESPACE}" -l app=notification-service > "${artifact_dir}/pod-describe.txt" 2>/dev/null || true

    # Events (sorted by time)
    kubectl get events -n "${NAMESPACE}" --sort-by='.lastTimestamp' > "${artifact_dir}/events.txt" 2>/dev/null || true

    # Chaos result
    kubectl get chaosresult -n "${NAMESPACE}" -o yaml > "${artifact_dir}/chaosresult.yaml" 2>/dev/null || true

    # Memory metrics
    kubectl top pods -n "${NAMESPACE}" > "${artifact_dir}/pod-metrics.txt" 2>/dev/null || true

    # Container logs
    for pod in $(kubectl get pods -n "${NAMESPACE}" -l app=notification-service -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do
        kubectl logs "${pod}" -n "${NAMESPACE}" --tail=500 > "${artifact_dir}/logs-${pod}.txt" 2>/dev/null || true
        kubectl logs "${pod}" -n "${NAMESPACE}" --previous --tail=500 > "${artifact_dir}/logs-${pod}-previous.txt" 2>/dev/null || true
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
    pod_count=$(kubectl get pods -n "${NAMESPACE}" -l app=notification-service --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' ')
    if [[ "${pod_count}" -lt 1 ]]; then
        log_error "No running notification-service pods found"
        checks_passed=false
    else
        log_success "Found ${pod_count} running notification-service pod(s)"
    fi

    # Check 4: Capture baseline restart count
    BASELINE_RESTARTS=$(kubectl get pods -n "${NAMESPACE}" -l app=notification-service -o jsonpath='{.items[*].status.containerStatuses[*].restartCount}' 2>/dev/null | awk '{sum=0; for(i=1;i<=NF;i++) sum+=$i; print sum}' || echo "0")
    log_info "Baseline restart count: ${BASELINE_RESTARTS}"

    # Check 5: Memory resources configured
    local memory_limit
    memory_limit=$(kubectl get deployment notification-service -n "${NAMESPACE}" -o jsonpath='{.spec.template.spec.containers[0].resources.limits.memory}' 2>/dev/null || echo "not set")
    if [[ "${memory_limit}" == "not set" ]]; then
        log_warn "No memory limit configured - OOM behavior may vary"
    else
        log_success "Memory limit configured: ${memory_limit}"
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

    # Check 9: Current memory usage
    local current_memory
    current_memory=$(kubectl top pods -n "${NAMESPACE}" -l app=notification-service --no-headers 2>/dev/null | awk '{print $3}' | head -1 || echo "unknown")
    log_info "Current memory usage: ${current_memory}"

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
    echo "Target: notification-service pods in namespace '${NAMESPACE}'"
    echo "Action: Consume memory to trigger pressure"
    echo "Duration: 3 minutes"
    echo ""
    echo "Expected behavior:"
    echo "  - Memory pressure will trigger on pods"
    echo "  - OOM killer may terminate containers"
    echo "  - Pods should restart gracefully"
    echo "  - Service should recover within ${RECOVERY_TIMEOUT}s"
    echo ""
    log_warn "This may cause temporary service degradation!"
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

# Monitor experiment with memory focus
monitor_experiment() {
    log_info "Monitoring experiment progress..."

    local start_time
    start_time=$(date +%s)
    local end_time=$((start_time + TIMEOUT))
    local oom_detected=false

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

        # Get memory usage
        local memory_usage
        memory_usage=$(kubectl top pods -n "${NAMESPACE}" -l app=notification-service --no-headers 2>/dev/null | awk '{print $3}' | head -1 || echo "N/A")

        # Check for OOM events
        local oom_events
        oom_events=$(kubectl get events -n "${NAMESPACE}" --field-selector=reason=OOMKilled 2>/dev/null | wc -l | tr -d ' ')
        if [[ "${oom_events}" -gt 0 ]] && [[ "${oom_detected}" == "false" ]]; then
            oom_detected=true
            log_warn "OOM event detected - this is expected behavior"
        fi

        # Get restart count
        local current_restarts
        current_restarts=$(kubectl get pods -n "${NAMESPACE}" -l app=notification-service -o jsonpath='{.items[*].status.containerStatuses[*].restartCount}' 2>/dev/null | awk '{sum=0; for(i=1;i<=NF;i++) sum+=$i; print sum}' || echo "0")
        local new_restarts=$((current_restarts - BASELINE_RESTARTS))

        local elapsed=$((current_time - start_time))
        echo -ne "\r[${elapsed}s] Status: ${engine_status} | Memory: ${memory_usage} | Restarts: +${new_restarts}    "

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

        # Check if pods are running
        local running_pods
        running_pods=$(kubectl get pods -n "${NAMESPACE}" -l app=notification-service --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' ')

        # Check health endpoint
        local health_status
        health_status=$(kubectl exec -n "${NAMESPACE}" deploy/notification-service -- wget -q -O - http://localhost:8080/health 2>/dev/null || echo "UNHEALTHY")

        if [[ "${running_pods}" -ge 1 ]] && [[ "${health_status}" == *"healthy"* || "${health_status}" == *"ok"* ]]; then
            log_success "Service has recovered"
            log_info "Running pods: ${running_pods}"
            return 0
        fi

        local elapsed=$((current_time - recovery_start))
        echo -ne "\rWaiting for recovery... [${elapsed}s] Running pods: ${running_pods}    "
        sleep 5
    done
}

# Check experiment results
check_results() {
    log_info "Checking experiment results..."

    # Get chaos result
    local result_name="${EXPERIMENT_NAME}-pod-memory-hog"
    local verdict
    verdict=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.verdict}' 2>/dev/null || echo "Unknown")

    local probe_success
    probe_success=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.probeSuccessPercentage}' 2>/dev/null || echo "0")

    # Calculate restart delta
    local final_restarts
    final_restarts=$(kubectl get pods -n "${NAMESPACE}" -l app=notification-service -o jsonpath='{.items[*].status.containerStatuses[*].restartCount}' 2>/dev/null | awk '{sum=0; for(i=1;i<=NF;i++) sum+=$i; print sum}' || echo "0")
    local restart_delta=$((final_restarts - BASELINE_RESTARTS))

    echo ""
    echo "=========================================="
    echo "         EXPERIMENT RESULTS              "
    echo "=========================================="
    echo "Verdict: ${verdict}"
    echo "Probe Success Rate: ${probe_success}%"
    echo "Container Restarts: +${restart_delta} (threshold: ${MAX_RESTARTS})"
    echo "=========================================="
    echo ""

    # Verify recovery
    verify_recovery
    local recovery_status=$?

    # Evaluate results
    local success=true

    if [[ "${restart_delta}" -gt "${MAX_RESTARTS}" ]]; then
        log_warn "Restart count (${restart_delta}) exceeded threshold (${MAX_RESTARTS})"
        success=false
    else
        log_success "Restart count within acceptable range"
    fi

    if [[ "${recovery_status}" -ne 0 ]]; then
        log_error "Service recovery failed"
        success=false
    fi

    if [[ "${verdict}" == "Pass" ]] && [[ "${success}" == "true" ]]; then
        log_success "EXPERIMENT PASSED"
        echo ""
        echo "Key findings:"
        echo "  - Memory pressure handled correctly"
        echo "  - OOM handling was graceful"
        echo "  - Service recovered successfully"
        echo "  - Restarts: ${restart_delta} (max allowed: ${MAX_RESTARTS})"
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

    local result_name="${EXPERIMENT_NAME}-pod-memory-hog"

    kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o json > "${report_file}" 2>/dev/null || true

    log_info "Report saved to: ${report_file}"
}

# Main execution
main() {
    trap cleanup EXIT INT TERM

    echo ""
    log_info "=========================================="
    log_info "   Memory Stress Chaos Experiment        "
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
