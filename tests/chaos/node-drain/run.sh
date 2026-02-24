#!/bin/bash
# =============================================================================
# Node Drain Chaos Experiment Runner
# Target: Worker nodes
# Purpose: Validate pod rescheduling and PDB compliance
# =============================================================================

set -euo pipefail

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPERIMENT_NAME="worker-node-drain"
NAMESPACE="${NAMESPACE:-litmus}"
CHAOS_NAMESPACE="${CHAOS_NAMESPACE:-litmus}"
TIMEOUT="${TIMEOUT:-900}"  # 15 minutes (drain can take time)
DRY_RUN="${DRY_RUN:-false}"
SKIP_CONFIRM="${SKIP_CONFIRM:-false}"

# Thresholds
MIN_NODES="${MIN_NODES:-2}"
PDB_CHECK="${PDB_CHECK:-true}"
RECOVERY_TIMEOUT="${RECOVERY_TIMEOUT:-300}"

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

# Target node tracking
TARGET_NODE=""
ORIGINAL_NODE_STATUS=""

# Cleanup function
cleanup() {
    local exit_code=$?
    log_info "Running cleanup..."

    if [[ "${CLEANUP_ON_EXIT:-true}" == "true" ]]; then
        # Delete chaos engine
        kubectl delete chaosengine "${EXPERIMENT_NAME}" -n "${NAMESPACE}" --ignore-not-found=true 2>/dev/null || true

        # Ensure node is uncordoned
        if [[ -n "${TARGET_NODE}" ]]; then
            uncordon_node
        fi
    fi

    if [[ $exit_code -ne 0 ]]; then
        log_error "Experiment failed or was interrupted. Exit code: $exit_code"
        collect_failure_artifacts
    fi

    log_info "Cleanup complete"
    exit $exit_code
}

# Uncordon node (safety measure)
uncordon_node() {
    if [[ -z "${TARGET_NODE}" ]]; then
        return 0
    fi

    log_info "Ensuring node ${TARGET_NODE} is uncordoned..."

    # Check if node is cordoned
    local node_unschedulable
    node_unschedulable=$(kubectl get node "${TARGET_NODE}" -o jsonpath='{.spec.unschedulable}' 2>/dev/null || echo "false")

    if [[ "${node_unschedulable}" == "true" ]]; then
        log_warn "Node ${TARGET_NODE} is still cordoned. Uncordoning..."
        kubectl uncordon "${TARGET_NODE}" 2>/dev/null || true
        log_success "Node ${TARGET_NODE} uncordoned"
    else
        log_info "Node ${TARGET_NODE} is already schedulable"
    fi
}

# Collect artifacts on failure
collect_failure_artifacts() {
    local artifact_dir="/tmp/chaos-artifacts/${EXPERIMENT_NAME}/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "${artifact_dir}"

    log_info "Collecting failure artifacts to ${artifact_dir}"

    # Node states
    kubectl get nodes -o yaml > "${artifact_dir}/nodes.yaml" 2>/dev/null || true
    kubectl describe nodes > "${artifact_dir}/nodes-describe.txt" 2>/dev/null || true

    # Pod states
    kubectl get pods --all-namespaces -o wide > "${artifact_dir}/pods-wide.txt" 2>/dev/null || true

    # PDB states
    kubectl get pdb --all-namespaces -o yaml > "${artifact_dir}/pdbs.yaml" 2>/dev/null || true

    # Events
    kubectl get events --all-namespaces --sort-by='.lastTimestamp' > "${artifact_dir}/events.txt" 2>/dev/null || true

    # Chaos result
    kubectl get chaosresult -n "${NAMESPACE}" -o yaml > "${artifact_dir}/chaosresult.yaml" 2>/dev/null || true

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

    # Check 2: Sufficient nodes available
    local total_nodes
    total_nodes=$(kubectl get nodes --no-headers 2>/dev/null | wc -l | tr -d ' ')
    if [[ "${total_nodes}" -lt "${MIN_NODES}" ]]; then
        log_error "Insufficient nodes: ${total_nodes} (minimum: ${MIN_NODES})"
        log_error "Node drain requires at least 2 nodes for pod rescheduling"
        checks_passed=false
    else
        log_success "Sufficient nodes available: ${total_nodes}"
    fi

    # Check 3: Ready nodes
    local ready_nodes
    ready_nodes=$(kubectl get nodes --no-headers | grep -c " Ready" || echo "0")
    if [[ "${ready_nodes}" -lt "${MIN_NODES}" ]]; then
        log_error "Insufficient ready nodes: ${ready_nodes}"
        checks_passed=false
    else
        log_success "Ready nodes: ${ready_nodes}"
    fi

    # Check 4: Identify target node
    TARGET_NODE=$(kubectl get nodes -l "node-role.kubernetes.io/worker=true" --no-headers -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || \
                  kubectl get nodes --no-headers | grep -v "control-plane\|master" | head -1 | awk '{print $1}' || echo "")
    if [[ -z "${TARGET_NODE}" ]]; then
        log_error "Could not identify a worker node to drain"
        checks_passed=false
    else
        log_success "Target node identified: ${TARGET_NODE}"
        ORIGINAL_NODE_STATUS=$(kubectl get node "${TARGET_NODE}" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || echo "Unknown")
        log_info "Target node status: ${ORIGINAL_NODE_STATUS}"
    fi

    # Check 5: Pods on target node
    local pods_on_node
    pods_on_node=$(kubectl get pods --all-namespaces --field-selector=spec.nodeName="${TARGET_NODE}" --no-headers 2>/dev/null | wc -l | tr -d ' ')
    log_info "Pods on target node: ${pods_on_node}"

    # Check 6: PodDisruptionBudgets exist
    if [[ "${PDB_CHECK}" == "true" ]]; then
        local pdb_count
        pdb_count=$(kubectl get pdb --all-namespaces --no-headers 2>/dev/null | wc -l | tr -d ' ')
        if [[ "${pdb_count}" -lt 1 ]]; then
            log_warn "No PodDisruptionBudgets found - pods may be disrupted without constraint"
        else
            log_success "Found ${pdb_count} PodDisruptionBudget(s)"

            # List PDBs that might be affected
            log_info "PDBs that may be affected:"
            kubectl get pdb --all-namespaces -o wide 2>/dev/null || true
        fi
    fi

    # Check 7: LitmusChaos operator is running
    if ! kubectl get pods -n "${CHAOS_NAMESPACE}" -l app=chaos-operator --field-selector=status.phase=Running -o name &>/dev/null; then
        log_warn "LitmusChaos operator may not be running"
    else
        log_success "LitmusChaos operator is running"
    fi

    # Check 8: No active chaos experiments
    local active_engines
    active_engines=$(kubectl get chaosengine -n "${NAMESPACE}" -o jsonpath='{.items[?(@.status.engineStatus=="active")].metadata.name}' 2>/dev/null || echo "")
    if [[ -n "${active_engines}" ]]; then
        log_error "Active chaos experiments found: ${active_engines}"
        checks_passed=false
    else
        log_success "No active chaos experiments"
    fi

    # Check 9: Environment safety check
    local context
    context=$(kubectl config current-context)
    if [[ "${context}" =~ prod|production ]]; then
        log_error "PRODUCTION ENVIRONMENT DETECTED: ${context}"
        log_error "Node drain in production requires explicit approval"
        if [[ "${ALLOW_PRODUCTION:-false}" != "true" ]]; then
            checks_passed=false
        fi
    else
        log_success "Environment check passed (context: ${context})"
    fi

    # Check 10: Critical workloads have replicas
    log_info "Checking critical workloads for replica count..."
    for ns in order-service api-gateway notification-service; do
        local replicas
        replicas=$(kubectl get deployment -n "${ns}" -o jsonpath='{.items[*].spec.replicas}' 2>/dev/null | awk '{sum=0; for(i=1;i<=NF;i++) sum+=$i; print sum}' || echo "0")
        if [[ "${replicas}" -lt 2 ]]; then
            log_warn "Namespace ${ns} has only ${replicas} replica(s) - service may be unavailable during drain"
        fi
    done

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
    echo "Target: Worker node '${TARGET_NODE}'"
    echo "Action: Drain all pods from node"
    echo "Duration: Until drain complete + recovery"
    echo ""
    echo "This will:"
    echo "  1. Cordon the node (prevent new pod scheduling)"
    echo "  2. Evict all pods from the node"
    echo "  3. Wait for pods to reschedule on other nodes"
    echo "  4. Uncordon the node"
    echo ""
    log_warn "This may cause temporary service degradation!"
    echo ""

    # Show pods that will be affected
    echo "Pods that will be evicted:"
    kubectl get pods --all-namespaces --field-selector=spec.nodeName="${TARGET_NODE}" --no-headers 2>/dev/null | head -20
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

    # Update experiment with target node
    local temp_file="/tmp/node-drain-experiment-${$}.yaml"
    sed "s/TARGET_NODE: \"\"/TARGET_NODE: \"${TARGET_NODE}\"/" "${SCRIPT_DIR}/experiment.yaml" > "${temp_file}"

    kubectl apply -f "${temp_file}"
    rm -f "${temp_file}"

    log_success "Chaos experiment applied targeting node: ${TARGET_NODE}"
}

# Monitor experiment
monitor_experiment() {
    log_info "Monitoring experiment progress..."

    local start_time
    start_time=$(date +%s)
    local end_time=$((start_time + TIMEOUT))
    local drain_started=false
    local drain_completed=false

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

        # Check node status
        local node_schedulable
        node_schedulable=$(kubectl get node "${TARGET_NODE}" -o jsonpath='{.spec.unschedulable}' 2>/dev/null || echo "false")

        if [[ "${node_schedulable}" == "true" ]] && [[ "${drain_started}" == "false" ]]; then
            drain_started=true
            log_info "Node drain started - node is now unschedulable"
        fi

        # Count pods on node
        local pods_on_node
        pods_on_node=$(kubectl get pods --all-namespaces --field-selector=spec.nodeName="${TARGET_NODE}" --no-headers 2>/dev/null | grep -v "^kube-system" | wc -l | tr -d ' ')

        # Check for PDB violations
        local pdb_violations
        pdb_violations=$(kubectl get events --all-namespaces --field-selector=reason=CannotEvictPodViolation 2>/dev/null | grep -c "${TARGET_NODE}" || echo "0")

        if [[ "${pods_on_node}" -eq 0 ]] && [[ "${drain_started}" == "true" ]] && [[ "${drain_completed}" == "false" ]]; then
            drain_completed=true
            log_success "Node drain completed - all pods evicted"
        fi

        local elapsed=$((current_time - start_time))
        echo -ne "\r[${elapsed}s] Status: ${engine_status} | Cordoned: ${node_schedulable} | Pods remaining: ${pods_on_node} | PDB violations: ${pdb_violations}    "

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
    log_info "Verifying cluster recovery..."

    local recovery_start
    recovery_start=$(date +%s)
    local recovery_end=$((recovery_start + RECOVERY_TIMEOUT))

    while true; do
        local current_time
        current_time=$(date +%s)

        if [[ ${current_time} -ge ${recovery_end} ]]; then
            log_error "Cluster did not recover within ${RECOVERY_TIMEOUT} seconds"
            return 1
        fi

        # Check if node is uncordoned
        local node_schedulable
        node_schedulable=$(kubectl get node "${TARGET_NODE}" -o jsonpath='{.spec.unschedulable}' 2>/dev/null || echo "true")

        # Check node ready status
        local node_ready
        node_ready=$(kubectl get node "${TARGET_NODE}" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || echo "Unknown")

        # Check critical services
        local services_healthy=true
        for ns in order-service api-gateway; do
            local ready_pods
            ready_pods=$(kubectl get pods -n "${ns}" --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' ')
            if [[ "${ready_pods}" -lt 1 ]]; then
                services_healthy=false
            fi
        done

        if [[ "${node_schedulable}" != "true" ]] && [[ "${node_ready}" == "True" ]] && [[ "${services_healthy}" == "true" ]]; then
            log_success "Cluster has recovered"
            log_info "Node ${TARGET_NODE} is schedulable: $([ "${node_schedulable}" != "true" ] && echo "yes" || echo "no")"
            log_info "Node ${TARGET_NODE} is ready: ${node_ready}"
            log_info "Critical services are healthy"
            return 0
        fi

        local elapsed=$((current_time - recovery_start))
        echo -ne "\rWaiting for recovery... [${elapsed}s] Node ready: ${node_ready}, Schedulable: $([ "${node_schedulable}" != "true" ] && echo "yes" || echo "no")    "
        sleep 10
    done
}

# Check experiment results
check_results() {
    log_info "Checking experiment results..."

    # Get chaos result
    local result_name="${EXPERIMENT_NAME}-node-drain"
    local verdict
    verdict=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.verdict}' 2>/dev/null || echo "Unknown")

    local probe_success
    probe_success=$(kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o jsonpath='{.status.experimentStatus.probeSuccessPercentage}' 2>/dev/null || echo "0")

    # Check for PDB violations
    local pdb_violations
    pdb_violations=$(kubectl get events --all-namespaces --field-selector=reason=CannotEvictPodViolation 2>/dev/null | wc -l | tr -d ' ')

    echo ""
    echo "=========================================="
    echo "         EXPERIMENT RESULTS              "
    echo "=========================================="
    echo "Verdict: ${verdict}"
    echo "Probe Success Rate: ${probe_success}%"
    echo "PDB Violations: ${pdb_violations}"
    echo "=========================================="
    echo ""

    # Verify recovery
    verify_recovery
    local recovery_status=$?

    # Final verdict
    if [[ "${verdict}" == "Pass" ]] && [[ "${recovery_status}" -eq 0 ]] && [[ "${pdb_violations}" -eq 0 ]]; then
        log_success "EXPERIMENT PASSED"
        echo ""
        echo "Key findings:"
        echo "  - Node was successfully drained"
        echo "  - All pods were rescheduled"
        echo "  - PodDisruptionBudgets were respected"
        echo "  - Node was successfully uncordoned"
        echo "  - Services recovered"
        return 0
    else
        log_error "EXPERIMENT FAILED"
        if [[ "${pdb_violations}" -gt 0 ]]; then
            log_error "PDB violations detected - check events for details"
        fi
        return 1
    fi
}

# Generate report
generate_report() {
    local report_file="/tmp/chaos-report-${EXPERIMENT_NAME}-$(date +%Y%m%d-%H%M%S).json"

    log_info "Generating experiment report..."

    local result_name="${EXPERIMENT_NAME}-node-drain"

    kubectl get chaosresult "${result_name}" -n "${NAMESPACE}" -o json > "${report_file}" 2>/dev/null || true

    log_info "Report saved to: ${report_file}"
}

# Main execution
main() {
    trap cleanup EXIT INT TERM

    echo ""
    log_info "=========================================="
    log_info "   Node Drain Chaos Experiment           "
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
