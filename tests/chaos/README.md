# Chaos Engineering Tests

## Overview

This directory contains chaos engineering experiments designed to validate the resilience and fault tolerance of our GitOps platform. These tests intentionally introduce failures to ensure our systems can withstand real-world disruptions.

### Experiments Included

| Experiment | Target | Purpose |
|------------|--------|---------|
| **pod-kill** | order-service | Validates pod recovery and data consistency |
| **cpu-stress** | api-gateway | Tests HPA scaling and latency under CPU pressure |
| **memory-stress** | notification-service | Validates OOM handling and graceful degradation |
| **network-partition** | order-service ↔ database | Tests circuit breaker and failure handling |
| **node-drain** | worker nodes | Validates pod rescheduling and PDB compliance |

## Prerequisites

### Required Tools

1. **LitmusChaos** (v3.0+)
   ```bash
   # Install LitmusChaos operator
   kubectl apply -f litmus/install.yaml
   ```

2. **kubectl** (v1.25+)
   ```bash
   kubectl version --client
   ```

3. **Prometheus/Grafana** (for observability during experiments)

4. **Cluster Access**
   - Requires cluster-admin or equivalent permissions
   - Access to target namespaces

### Namespace Setup

```bash
# Create chaos testing namespace
kubectl create namespace litmus

# Label namespaces for chaos experiments
kubectl label namespace order-service chaos=enabled
kubectl label namespace api-gateway chaos=enabled
kubectl label namespace notification-service chaos=enabled
```

## Safety Guidelines

### CRITICAL: Read Before Running Any Experiment

1. **Environment Classification**
   - **Production**: NEVER run chaos experiments without explicit approval
   - **Staging**: Run with caution during low-traffic periods
   - **Development**: Safe for regular chaos testing

2. **Pre-Flight Checklist**
   - [ ] Verify target environment (NEVER production without approval)
   - [ ] Confirm rollback procedures are in place
   - [ ] Ensure monitoring dashboards are accessible
   - [ ] Notify team members before starting
   - [ ] Check current system health (no active incidents)
   - [ ] Verify backup and recovery procedures

3. **Blast Radius Control**
   - Start with minimal impact (single pod, short duration)
   - Gradually increase scope after validating recovery
   - Always set experiment timeouts
   - Use namespace selectors to limit scope

4. **Emergency Abort Procedures**
   ```bash
   # Abort all running chaos experiments
   kubectl delete chaosengine --all -n <namespace>

   # Delete specific experiment
   kubectl delete chaosengine <experiment-name> -n <namespace>

   # Force cleanup
   ./cleanup-chaos.sh
   ```

5. **Prohibited Actions**
   - Running experiments during peak traffic
   - Targeting stateful services without backup verification
   - Running multiple experiments simultaneously (initially)
   - Ignoring pre-flight check failures

## How to Run Experiments

### Quick Start

```bash
# 1. Install LitmusChaos (if not installed)
kubectl apply -f litmus/install.yaml

# 2. Wait for operator to be ready
kubectl wait --for=condition=Ready pods -l app=chaos-operator -n litmus --timeout=300s

# 3. Run an experiment
cd pod-kill
./run.sh
```

### Running Individual Experiments

Each experiment directory contains:
- `experiment.yaml`: The chaos experiment definition
- `run.sh`: Script with pre-flight checks and monitoring

```bash
# Example: Run pod-kill experiment
cd pod-kill
./run.sh

# Example: Run with custom namespace
NAMESPACE=staging ./run.sh

# Example: Dry-run mode
DRY_RUN=true ./run.sh
```

### Running All Experiments (Sequentially)

```bash
# Run all experiments with safety checks
./run-all.sh

# Skip confirmation prompts (use with caution)
SKIP_CONFIRM=true ./run-all.sh
```

## Interpreting Results

### Success Criteria

| Experiment | Success Indicators |
|------------|-------------------|
| **pod-kill** | Service recovers within 30s, no 5xx errors after recovery, no data loss |
| **cpu-stress** | HPA triggers within 2 minutes, latency stays under 500ms, no dropped requests |
| **memory-stress** | OOM killer activates gracefully, pod restarts successfully, no cascade failures |
| **network-partition** | Circuit breaker opens within 10s, graceful fallback responses, recovery on reconnect |
| **node-drain** | All pods rescheduled, PDB violations prevented, zero downtime |

### Failure Analysis

1. **Check Chaos Result**
   ```bash
   kubectl get chaosresult -n <namespace>
   kubectl describe chaosresult <result-name> -n <namespace>
   ```

2. **Review Pod Events**
   ```bash
   kubectl get events -n <namespace> --sort-by='.lastTimestamp'
   ```

3. **Check Application Logs**
   ```bash
   kubectl logs -l app=<service> -n <namespace> --tail=100
   ```

4. **Prometheus Queries**
   ```promql
   # Error rate during experiment
   sum(rate(http_requests_total{status=~"5.."}[5m])) by (service)

   # Latency percentiles
   histogram_quantile(0.99, rate(http_request_duration_seconds_bucket[5m]))

   # Pod restart count
   sum(kube_pod_container_status_restarts_total) by (pod)
   ```

### Result Storage

Experiment results are stored in:
- Kubernetes: `ChaosResult` custom resources
- Prometheus: Metrics with `chaos_` prefix
- Logs: `/var/log/chaos/<experiment>/<timestamp>/`

## Experiment Progression

Follow this order for new environments:

1. **Level 1 - Basic Recovery**
   - pod-kill (single pod)
   - Basic health check validation

2. **Level 2 - Resource Pressure**
   - cpu-stress
   - memory-stress
   - Validate autoscaling

3. **Level 3 - Network Resilience**
   - network-partition
   - Validate circuit breakers

4. **Level 4 - Infrastructure**
   - node-drain
   - Validate HA setup

## Cleanup

```bash
# Remove all chaos resources
kubectl delete chaosengine --all -n litmus
kubectl delete chaosresult --all -n litmus

# Uninstall LitmusChaos (if needed)
kubectl delete -f litmus/install.yaml
```

## Troubleshooting

### Common Issues

1. **Experiment stuck in "Running"**
   ```bash
   # Check chaos runner logs
   kubectl logs -l app=chaos-runner -n litmus

   # Force delete
   kubectl delete chaosengine <name> --grace-period=0 --force -n litmus
   ```

2. **RBAC permission errors**
   ```bash
   # Verify service account permissions
   kubectl auth can-i create pods --as=system:serviceaccount:litmus:litmus-admin -n <namespace>
   ```

3. **Target pods not found**
   - Verify label selectors match target pods
   - Check namespace configuration
   - Ensure chaos is enabled for the namespace

## Contributing

When adding new experiments:

1. Create a new directory with `experiment.yaml` and `run.sh`
2. Update this README with the new experiment
3. Add success criteria and safety considerations
4. Test in development environment first
5. Document any special requirements

## References

- [LitmusChaos Documentation](https://docs.litmuschaos.io/)
- [Chaos Engineering Principles](https://principlesofchaos.org/)
- [Kubernetes Reliability Best Practices](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)
