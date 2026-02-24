#!/bin/bash
#
# Crash Loop Scenario
# Simulates CrashLoopBackOff on notification-service
#
# This scenario demonstrates:
# - CrashLoopBackOff detection
# - Configuration error identification
# - Pod event correlation
# - ConfigMap rollback remediation
#

# Scenario metadata
SCENARIO_NAME="crash-loop"
SCENARIO_DESCRIPTION="Simulate CrashLoopBackOff on notification-service"
SCENARIO_SEVERITY="critical"
SCENARIO_SERVICE="notification-service"
SCENARIO_NAMESPACE="production"

# Expected AI analysis results
EXPECTED_ROOT_CAUSE="Missing SMTP_HOST environment variable after ConfigMap update"
EXPECTED_REMEDIATION="Rollback ConfigMap to previous version"
EXPECTED_CONFIDENCE="95%"

# Simulate crash loop
simulate_crash_loop() {
    local service="${1:-notification-service}"
    local namespace="${2:-production}"

    info "Simulating CrashLoopBackOff on $service in $namespace"

    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        # Create a broken ConfigMap to cause crash
        warn "This would modify the ConfigMap - skipping in demo"

        # In a real scenario, you might do:
        # kubectl patch configmap notification-config -n $namespace \
        #   --type=json -p='[{"op": "remove", "path": "/data/SMTP_HOST"}]'
    else
        info "Docker Compose mode: Sending simulated alert"
    fi
}

# Clean up the simulation
cleanup_crash_loop() {
    if [[ "$KUBERNETES_MODE" == "true" ]]; then
        # Restore the ConfigMap
        info "Restoring ConfigMap..."
    fi
}

# Generate mock log entries
generate_mock_logs() {
    cat << 'EOF'
{"timestamp":"2024-01-15T14:35:00.123Z","level":"INFO","service":"notification-service","message":"Starting notification service","version":"v3.0.5"}
{"timestamp":"2024-01-15T14:35:00.234Z","level":"INFO","service":"notification-service","message":"Loading configuration from environment"}
{"timestamp":"2024-01-15T14:35:00.345Z","level":"ERROR","service":"notification-service","message":"Configuration validation failed","error":"ConfigurationError: Missing required environment variable","missing_var":"SMTP_HOST"}
{"timestamp":"2024-01-15T14:35:00.456Z","level":"FATAL","service":"notification-service","message":"Application startup failed","exit_code":1}
{"timestamp":"2024-01-15T14:35:30.123Z","level":"INFO","service":"notification-service","message":"Starting notification service","version":"v3.0.5"}
{"timestamp":"2024-01-15T14:35:30.234Z","level":"ERROR","service":"notification-service","message":"Configuration validation failed","error":"ConfigurationError: Missing required environment variable","missing_var":"SMTP_HOST"}
{"timestamp":"2024-01-15T14:35:30.345Z","level":"FATAL","service":"notification-service","message":"Application startup failed","exit_code":1}
{"timestamp":"2024-01-15T14:36:00.123Z","level":"INFO","service":"notification-service","message":"Starting notification service","version":"v3.0.5"}
{"timestamp":"2024-01-15T14:36:00.234Z","level":"ERROR","service":"notification-service","message":"Configuration validation failed","error":"ConfigurationError: Missing required environment variable","missing_var":"SMTP_HOST"}
{"timestamp":"2024-01-15T14:36:00.345Z","level":"FATAL","service":"notification-service","message":"Application startup failed","exit_code":1}
EOF
}

# Generate mock metrics
generate_mock_metrics() {
    cat << 'EOF'
# HELP kube_pod_status_phase Pod status phase
# TYPE kube_pod_status_phase gauge
kube_pod_status_phase{pod="notification-service-6c8d9e7f5-crash1",phase="Running"} 0
kube_pod_status_phase{pod="notification-service-6c8d9e7f5-crash1",phase="Failed"} 1

# HELP kube_pod_container_status_restarts_total Container restart count
# TYPE kube_pod_container_status_restarts_total counter
kube_pod_container_status_restarts_total{pod="notification-service-6c8d9e7f5-crash1",container="notification-service"} 8

# HELP kube_pod_container_status_waiting_reason Container waiting reason
# TYPE kube_pod_container_status_waiting_reason gauge
kube_pod_container_status_waiting_reason{pod="notification-service-6c8d9e7f5-crash1",reason="CrashLoopBackOff"} 1

# HELP kube_pod_container_status_last_terminated_exitcode Last exit code
# TYPE kube_pod_container_status_last_terminated_exitcode gauge
kube_pod_container_status_last_terminated_exitcode{pod="notification-service-6c8d9e7f5-crash1",container="notification-service"} 1

# HELP kube_deployment_status_replicas_unavailable Unavailable replicas
# TYPE kube_deployment_status_replicas_unavailable gauge
kube_deployment_status_replicas_unavailable{deployment="notification-service"} 3
EOF
}

# Generate Kubernetes events
generate_mock_events() {
    cat << 'EOF'
LAST SEEN   TYPE      REASON              OBJECT                                      MESSAGE
30s         Warning   BackOff             pod/notification-service-6c8d9e7f5-crash1   Back-off restarting failed container
1m          Warning   BackOff             pod/notification-service-6c8d9e7f5-crash1   Back-off restarting failed container
2m          Normal    Pulled              pod/notification-service-6c8d9e7f5-crash1   Container image already present on machine
2m          Normal    Created             pod/notification-service-6c8d9e7f5-crash1   Created container notification-service
2m          Normal    Started             pod/notification-service-6c8d9e7f5-crash1   Started container notification-service
2m          Warning   Unhealthy           pod/notification-service-6c8d9e7f5-crash1   Liveness probe failed: HTTP probe failed
3m          Normal    ConfigMapUpdated    configmap/notification-config               ConfigMap notification-config was updated
EOF
}

# Generate ConfigMap diff showing the change
generate_configmap_diff() {
    cat << 'EOF'
--- a/notification-config (previous)
+++ b/notification-config (current)
@@ -1,8 +1,7 @@
 apiVersion: v1
 kind: ConfigMap
 metadata:
   name: notification-config
 data:
   LOG_LEVEL: "info"
   NOTIFICATION_QUEUE: "notifications"
-  SMTP_HOST: "smtp.internal.svc"
-  SMTP_PORT: "587"
+  # SMTP_HOST was accidentally removed
EOF
}

export -f simulate_crash_loop
export -f cleanup_crash_loop
export -f generate_mock_logs
export -f generate_mock_metrics
export -f generate_mock_events
export -f generate_configmap_diff
