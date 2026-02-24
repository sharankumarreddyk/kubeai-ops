#!/bin/bash
#
# Memory Leak Scenario
# Simulates memory pressure and OOMKills on api-gateway
#
# This scenario demonstrates:
# - Memory pressure alerts
# - OOMKill event correlation
# - Pod restart remediation
# - Memory metrics analysis
#

# Scenario metadata
SCENARIO_NAME="memory-leak"
SCENARIO_DESCRIPTION="Simulate memory leak causing OOMKills on api-gateway"
SCENARIO_SEVERITY="critical"
SCENARIO_SERVICE="api-gateway"
SCENARIO_NAMESPACE="production"

# Expected AI analysis results
EXPECTED_ROOT_CAUSE="Memory leak in request handler after v1.5.2 deployment"
EXPECTED_REMEDIATION="Restart deployment and rollback to v1.5.1"
EXPECTED_CONFIDENCE="92%"

# Simulate memory pressure
simulate_memory_pressure() {
    local service="${1:-api-gateway}"
    local namespace="${2:-production}"
    local duration="${3:-120}"

    info "Simulating memory leak on $service in $namespace"

    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        # Check if stress-ng is available or use chaos-mesh
        if kubectl get crd stresschaos.chaos-mesh.org &>/dev/null; then
            cat << EOF | kubectl apply -f -
apiVersion: chaos-mesh.org/v1alpha1
kind: StressChaos
metadata:
  name: demo-memory-stress
  namespace: $namespace
spec:
  mode: all
  selector:
    labelSelectors:
      app: $service
  stressors:
    memory:
      workers: 2
      size: '1800MB'
  duration: "${duration}s"
EOF
            success "Memory stress experiment created"
        else
            warn "chaos-mesh not available, using mock simulation"
        fi
    else
        info "Docker Compose mode: Sending simulated alert"
    fi
}

# Clean up the simulation
cleanup_memory_pressure() {
    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        kubectl delete stresschaos demo-memory-stress -n "$SCENARIO_NAMESPACE" 2>/dev/null || true
    fi
}

# Generate mock log entries for memory issues
generate_mock_logs() {
    cat << 'EOF'
{"timestamp":"2024-01-15T14:30:00.123Z","level":"WARN","service":"api-gateway","message":"Memory usage high","current_mb":1600,"limit_mb":2048,"percentage":78}
{"timestamp":"2024-01-15T14:31:00.123Z","level":"WARN","service":"api-gateway","message":"Memory usage high","current_mb":1750,"limit_mb":2048,"percentage":85}
{"timestamp":"2024-01-15T14:32:00.123Z","level":"WARN","service":"api-gateway","message":"Memory usage critical","current_mb":1900,"limit_mb":2048,"percentage":93}
{"timestamp":"2024-01-15T14:32:30.456Z","level":"ERROR","service":"api-gateway","message":"Request buffer not released","request_id":"req-123456","buffer_size_kb":512}
{"timestamp":"2024-01-15T14:32:45.789Z","level":"ERROR","service":"api-gateway","message":"Heap allocation failed","error":"OutOfMemoryError: Java heap space"}
{"timestamp":"2024-01-15T14:33:00.000Z","level":"FATAL","service":"api-gateway","message":"Container OOMKilled","exit_code":137,"restart_count":3}
{"timestamp":"2024-01-15T14:33:15.123Z","level":"INFO","service":"api-gateway","message":"Container starting","version":"v1.5.2","memory_limit":"2Gi"}
{"timestamp":"2024-01-15T14:33:30.456Z","level":"WARN","service":"api-gateway","message":"Previous instance terminated due to OOM","last_memory_usage_mb":1980}
EOF
}

# Generate mock metrics
generate_mock_metrics() {
    cat << 'EOF'
# HELP container_memory_working_set_bytes Current working set memory
# TYPE container_memory_working_set_bytes gauge
container_memory_working_set_bytes{pod="api-gateway-5f8d7c6b9-xyz89",container="api-gateway"} 1992294400

# HELP container_memory_usage_bytes Current memory usage
# TYPE container_memory_usage_bytes gauge
container_memory_usage_bytes{pod="api-gateway-5f8d7c6b9-xyz89",container="api-gateway"} 2040109056

# HELP container_spec_memory_limit_bytes Memory limit
# TYPE container_spec_memory_limit_bytes gauge
container_spec_memory_limit_bytes{pod="api-gateway-5f8d7c6b9-xyz89",container="api-gateway"} 2147483648

# HELP kube_pod_container_status_restarts_total Container restart count
# TYPE kube_pod_container_status_restarts_total counter
kube_pod_container_status_restarts_total{pod="api-gateway-5f8d7c6b9-xyz89",container="api-gateway"} 3

# HELP kube_pod_container_status_last_terminated_reason Last termination reason
# TYPE kube_pod_container_status_last_terminated_reason gauge
kube_pod_container_status_last_terminated_reason{pod="api-gateway-5f8d7c6b9-xyz89",container="api-gateway",reason="OOMKilled"} 1

# HELP process_resident_memory_bytes Resident memory size
# TYPE process_resident_memory_bytes gauge
process_resident_memory_bytes{service="api-gateway",instance="10.0.2.15:8080"} 1950000000
EOF
}

# Generate Kubernetes events that would be seen
generate_mock_events() {
    cat << 'EOF'
LAST SEEN   TYPE      REASON      OBJECT                                MESSAGE
2m          Warning   OOMKilling  pod/api-gateway-5f8d7c6b9-xyz89       Memory cgroup out of memory: Killed process 1234
3m          Warning   OOMKilling  pod/api-gateway-5f8d7c6b9-old01       Memory cgroup out of memory: Killed process 5678
5m          Warning   OOMKilling  pod/api-gateway-5f8d7c6b9-prev02      Memory cgroup out of memory: Killed process 9012
2m          Normal    Pulled      pod/api-gateway-5f8d7c6b9-xyz89       Container image "api-gateway:v1.5.2" already present
2m          Normal    Created     pod/api-gateway-5f8d7c6b9-xyz89       Created container api-gateway
2m          Normal    Started     pod/api-gateway-5f8d7c6b9-xyz89       Started container api-gateway
EOF
}

export -f simulate_memory_pressure
export -f cleanup_memory_pressure
export -f generate_mock_logs
export -f generate_mock_metrics
export -f generate_mock_events
