# Troubleshooting Guide

This guide provides step-by-step troubleshooting procedures for common issues in the GitOps Platform.

## Table of Contents

1. [Pod Not Starting](#pod-not-starting)
2. [Service Unreachable](#service-unreachable)
3. [High Latency](#high-latency)
4. [Memory/CPU Issues](#memorycpu-issues)
5. [Database Connection Issues](#database-connection-issues)
6. [Certificate Problems](#certificate-problems)
7. [ArgoCD Sync Issues](#argocd-sync-issues)

---

## Pod Not Starting

### Symptom: Pod Stuck in Pending

**Step 1: Check pod status and events**

```bash
kubectl describe pod <pod-name> -n <namespace>
```

**Expected Output Analysis:**

Look for the "Events" section at the bottom.

**Common Causes and Solutions:**

#### Insufficient Resources

```
Events:
  Warning  FailedScheduling  pod/example  0/5 nodes are available: 5 Insufficient cpu, 5 Insufficient memory
```

**Solution:**

```bash
# Check node resources
kubectl describe nodes | grep -A 5 "Allocated resources"

# Option 1: Scale up cluster
aws eks update-nodegroup-config \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general \
  --scaling-config desiredSize=6

# Option 2: Reduce pod resource requests
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name>",
          "resources": {
            "requests": {
              "cpu": "100m",
              "memory": "128Mi"
            }
          }
        }]
      }
    }
  }
}'
```

#### No Matching Nodes (Node Selector/Affinity)

```
Events:
  Warning  FailedScheduling  pod/example  0/5 nodes are available: 5 node(s) didn't match node selector
```

**Solution:**

```bash
# Check pod's node selector
kubectl get pod <pod-name> -n <namespace> -o jsonpath='{.spec.nodeSelector}'

# Check node labels
kubectl get nodes --show-labels

# Add missing label to nodes
kubectl label nodes <node-name> <label-key>=<label-value>

# Or remove incorrect node selector from deployment
kubectl patch deployment <deployment-name> -n <namespace> --type=json \
  -p='[{"op": "remove", "path": "/spec/template/spec/nodeSelector"}]'
```

#### PersistentVolumeClaim Pending

```
Events:
  Warning  FailedScheduling  pod/example  0/5 nodes are available: 5 node(s) had volume node affinity conflict
```

**Solution:**

```bash
# Check PVC status
kubectl get pvc -n <namespace>

# Check PVC events
kubectl describe pvc <pvc-name> -n <namespace>

# If storage class issue:
kubectl get storageclass

# Recreate PVC with correct storage class
kubectl delete pvc <pvc-name> -n <namespace>
# Update PVC manifest and reapply
```

### Symptom: Pod Stuck in ContainerCreating

**Step 1: Check pod events**

```bash
kubectl describe pod <pod-name> -n <namespace>
```

**Common Causes and Solutions:**

#### Image Pull Error

```
Events:
  Warning  Failed  pod/example  Failed to pull image "registry.example.com/app:v1": rpc error: code = Unknown desc = Error response from daemon: pull access denied
```

**Solution:**

```bash
# Check image pull secret exists
kubectl get secrets -n <namespace> | grep docker

# Check secret is referenced in pod
kubectl get pod <pod-name> -n <namespace> -o jsonpath='{.spec.imagePullSecrets}'

# Create image pull secret if missing
kubectl create secret docker-registry regcred \
  --namespace <namespace> \
  --docker-server=<registry-server> \
  --docker-username=<username> \
  --docker-password=<password>

# Add secret to service account
kubectl patch serviceaccount default -n <namespace> -p '{"imagePullSecrets": [{"name": "regcred"}]}'
```

#### ConfigMap/Secret Not Found

```
Events:
  Warning  Failed  pod/example  Error: configmap "app-config" not found
```

**Solution:**

```bash
# Check if ConfigMap exists
kubectl get configmap <configmap-name> -n <namespace>

# If missing, sync from ArgoCD or create manually
argocd app sync <app-name>

# Or check GitOps repo for the ConfigMap
```

### Symptom: Pod CrashLoopBackOff

**Step 1: Check pod logs**

```bash
# Current logs
kubectl logs <pod-name> -n <namespace>

# Previous container logs (if crashed)
kubectl logs <pod-name> -n <namespace> --previous

# All containers in pod
kubectl logs <pod-name> -n <namespace> --all-containers
```

**Common Causes and Solutions:**

#### Application Error

```
Error: Cannot connect to database
Traceback: ...
```

**Solution:**

```bash
# Check environment variables
kubectl get pod <pod-name> -n <namespace> -o jsonpath='{.spec.containers[0].env}' | jq .

# Check secrets are correct
kubectl get secret <secret-name> -n <namespace> -o jsonpath='{.data.<key>}' | base64 -d

# Test connectivity from debug pod
kubectl run debug --image=busybox --rm -it --restart=Never -n <namespace> -- \
  nc -zv <database-host> 5432
```

#### OOMKilled

```bash
# Check pod status
kubectl get pod <pod-name> -n <namespace> -o jsonpath='{.status.containerStatuses[0].lastState.terminated.reason}'
# Output: OOMKilled
```

**Solution:**

```bash
# Increase memory limit
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name>",
          "resources": {
            "limits": {
              "memory": "1Gi"
            }
          }
        }]
      }
    }
  }
}'
```

#### Liveness/Readiness Probe Failure

```
Events:
  Warning  Unhealthy  pod/example  Liveness probe failed: HTTP probe failed with statuscode: 503
```

**Solution:**

```bash
# Test probe manually
kubectl exec <pod-name> -n <namespace> -- curl -s localhost:8080/health

# Adjust probe settings
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name>",
          "livenessProbe": {
            "initialDelaySeconds": 60,
            "periodSeconds": 30,
            "timeoutSeconds": 10,
            "failureThreshold": 5
          }
        }]
      }
    }
  }
}'
```

---

## Service Unreachable

### Symptom: 503 Service Unavailable

**Step 1: Check service and endpoints**

```bash
# Check service exists
kubectl get svc <service-name> -n <namespace>

# Check endpoints
kubectl get endpoints <service-name> -n <namespace>
# Expected: Should show pod IPs, not "<none>"
```

**If no endpoints:**

```bash
# Check service selector
kubectl get svc <service-name> -n <namespace> -o jsonpath='{.spec.selector}'

# Check pod labels match
kubectl get pods -n <namespace> --show-labels

# Fix labels if mismatched
kubectl label pod <pod-name> -n <namespace> <label-key>=<label-value>
```

**Step 2: Check pods are ready**

```bash
kubectl get pods -n <namespace> -l <selector-key>=<selector-value>

# All pods should show READY 1/1 (or appropriate count)
```

**Step 3: Test connectivity from within cluster**

```bash
# Run debug pod
kubectl run debug --image=busybox:1.28 --rm -it --restart=Never -n <namespace> -- sh

# Inside debug pod:
nslookup <service-name>
wget -qO- http://<service-name>:<port>/health
```

### Symptom: Connection Refused

**Step 1: Verify port configuration**

```bash
# Check service port
kubectl get svc <service-name> -n <namespace> -o jsonpath='{.spec.ports}'

# Check pod container port
kubectl get pod <pod-name> -n <namespace> -o jsonpath='{.spec.containers[0].ports}'

# Verify they match (service targetPort = container port)
```

**Step 2: Check if app is listening**

```bash
# Exec into pod
kubectl exec -it <pod-name> -n <namespace> -- sh

# Check listening ports
netstat -tlnp
# Or
ss -tlnp
```

### Symptom: DNS Resolution Failure

**Step 1: Check CoreDNS**

```bash
# Check CoreDNS pods
kubectl get pods -n kube-system -l k8s-app=kube-dns

# Check CoreDNS logs
kubectl logs -n kube-system -l k8s-app=kube-dns

# Test DNS from pod
kubectl run dns-test --image=busybox:1.28 --rm -it --restart=Never -- nslookup kubernetes
```

**Step 2: Check DNS configuration in pod**

```bash
# Check resolv.conf
kubectl exec <pod-name> -n <namespace> -- cat /etc/resolv.conf

# Expected:
# nameserver 172.20.0.10 (cluster DNS IP)
# search <namespace>.svc.cluster.local svc.cluster.local cluster.local
```

**Step 3: Restart CoreDNS if needed**

```bash
kubectl rollout restart deployment coredns -n kube-system
```

---

## High Latency

### Step 1: Identify the Slow Component

```bash
# Check service latency metrics in Prometheus
# Query: histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket[5m])) by (le, service))

# Check pod resource utilization
kubectl top pods -n <namespace> --sort-by=cpu

# Check for throttling
kubectl describe pod <pod-name> -n <namespace> | grep -A 3 "State"
```

### Step 2: Check CPU Throttling

```bash
# Check if pods are being throttled
kubectl get pod <pod-name> -n <namespace> -o json | \
  jq '.status.containerStatuses[0].state'

# Check cgroup CPU stats (inside container)
kubectl exec <pod-name> -n <namespace> -- cat /sys/fs/cgroup/cpu/cpu.stat

# Look for: nr_throttled (should be low)
```

**Solution for CPU throttling:**

```bash
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name>",
          "resources": {
            "limits": {
              "cpu": "2"
            }
          }
        }]
      }
    }
  }
}'
```

### Step 3: Check Network Latency

```bash
# Test latency between pods
kubectl exec <pod-1> -n <namespace> -- ping -c 5 <pod-2-ip>

# Test latency to external service
kubectl exec <pod-name> -n <namespace> -- curl -w "@curl-format.txt" -o /dev/null -s https://api.example.com
```

**curl-format.txt:**
```
     time_namelookup:  %{time_namelookup}s\n
        time_connect:  %{time_connect}s\n
     time_appconnect:  %{time_appconnect}s\n
    time_pretransfer:  %{time_pretransfer}s\n
       time_redirect:  %{time_redirect}s\n
  time_starttransfer:  %{time_starttransfer}s\n
                     ----------\n
          time_total:  %{time_total}s\n
```

### Step 4: Check Database Latency

```bash
# Check slow queries (PostgreSQL)
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT pid, now() - pg_stat_activity.query_start AS duration, query
FROM pg_stat_activity
WHERE state != 'idle'
ORDER BY duration DESC
LIMIT 10;
"

# Check connection pool exhaustion
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT count(*) as connections, state
FROM pg_stat_activity
GROUP BY state;
"
```

### Step 5: Check Cache Performance

```bash
# Test Redis latency
kubectl exec <redis-pod> -n <namespace> -- redis-cli --latency

# Check Redis memory usage
kubectl exec <redis-pod> -n <namespace> -- redis-cli INFO memory

# Check hit rate
kubectl exec <redis-pod> -n <namespace> -- redis-cli INFO stats | grep hit
```

---

## Memory/CPU Issues

### Symptom: High Memory Usage

**Step 1: Identify high-memory pods**

```bash
# Top memory consumers
kubectl top pods -n <namespace> --sort-by=memory

# Check memory limits vs usage
kubectl get pods -n <namespace> -o custom-columns=\
NAME:.metadata.name,\
MEM_LIMIT:.spec.containers[0].resources.limits.memory,\
MEM_REQUEST:.spec.containers[0].resources.requests.memory
```

**Step 2: Analyze memory usage**

```bash
# Get detailed memory info from node
kubectl describe node <node-name> | grep -A 10 "Allocated resources"

# Check for memory leaks (if Java application)
kubectl exec <pod-name> -n <namespace> -- jcmd 1 GC.heap_info
```

**Step 3: Solutions**

```bash
# Option 1: Increase memory limits
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "containers": [{
          "name": "<container-name>",
          "resources": {
            "limits": {"memory": "2Gi"},
            "requests": {"memory": "1Gi"}
          }
        }]
      }
    }
  }
}'

# Option 2: Add more replicas to distribute load
kubectl scale deployment <deployment-name> -n <namespace> --replicas=5

# Option 3: Restart pods to clear memory
kubectl rollout restart deployment <deployment-name> -n <namespace>
```

### Symptom: High CPU Usage

**Step 1: Identify high-CPU pods**

```bash
# Top CPU consumers
kubectl top pods -n <namespace> --sort-by=cpu

# Check node CPU pressure
kubectl top nodes
```

**Step 2: Check for runaway processes**

```bash
# Exec into pod and check processes
kubectl exec <pod-name> -n <namespace> -- top -bn1

# Check for infinite loops or high processing
kubectl logs <pod-name> -n <namespace> --tail=100 | grep -i error
```

**Step 3: Solutions**

```bash
# Enable HPA if not already
kubectl autoscale deployment <deployment-name> -n <namespace> \
  --min=2 --max=10 --cpu-percent=70

# Or manually scale
kubectl scale deployment <deployment-name> -n <namespace> --replicas=5
```

### Symptom: Node NotReady Due to Resource Pressure

```bash
# Check node conditions
kubectl describe node <node-name> | grep -A 5 Conditions

# Look for:
# - MemoryPressure
# - DiskPressure
# - PIDPressure
```

**Solution:**

```bash
# Find resource-heavy pods on the node
kubectl get pods -A -o wide --field-selector spec.nodeName=<node-name>

kubectl top pods -A --field-selector spec.nodeName=<node-name>

# Evict non-critical pods
kubectl drain <node-name> --ignore-daemonsets --delete-emptydir-data

# Or manually delete problematic pods
kubectl delete pod <pod-name> -n <namespace>
```

---

## Database Connection Issues

### Symptom: Cannot Connect to Database

**Step 1: Verify database is accessible**

```bash
# Check RDS status
aws rds describe-db-instances \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBInstances[0].{Status:DBInstanceStatus,Endpoint:Endpoint.Address}'

# Test connection from pod
kubectl run db-test --image=postgres:14 --rm -it --restart=Never -n <namespace> -- \
  psql -h <db-host> -U <username> -d <database> -c "SELECT 1"
```

**Step 2: Check security groups**

```bash
# Get pod's node
kubectl get pod <pod-name> -n <namespace> -o jsonpath='{.spec.nodeName}'

# Get node's security group
aws ec2 describe-instances --filters "Name=private-dns-name,Values=<node-name>" \
  --query 'Reservations[0].Instances[0].SecurityGroups'

# Check RDS security group allows inbound from node SG
aws ec2 describe-security-groups --group-ids <rds-sg-id> \
  --query 'SecurityGroups[0].IpPermissions'
```

**Step 3: Check credentials**

```bash
# Verify secret exists and has correct format
kubectl get secret <db-secret> -n <namespace> -o jsonpath='{.data}' | jq -r 'keys[]'

# Decode and verify password (carefully!)
kubectl get secret <db-secret> -n <namespace> -o jsonpath='{.data.password}' | base64 -d
```

### Symptom: Too Many Connections

```bash
# Check current connections
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT count(*) as total_connections FROM pg_stat_activity;
"

# Check max connections
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SHOW max_connections;
"

# See connection breakdown
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT application_name, state, count(*)
FROM pg_stat_activity
GROUP BY application_name, state
ORDER BY count DESC;
"
```

**Solution:**

```bash
# Kill idle connections
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE state = 'idle'
  AND query_start < now() - interval '10 minutes';
"

# Implement connection pooling (PgBouncer)
# Or reduce pool size in application config
```

### Symptom: Slow Queries

```bash
# Enable slow query log if not enabled
# Check pg_stat_statements
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT query, calls, mean_time, total_time
FROM pg_stat_statements
ORDER BY mean_time DESC
LIMIT 10;
"

# Check for missing indexes
kubectl exec <db-pod> -n <namespace> -- psql -U admin -d platform -c "
SELECT relname, seq_scan, seq_tup_read, idx_scan, idx_tup_fetch
FROM pg_stat_user_tables
WHERE seq_scan > 1000
ORDER BY seq_tup_read DESC;
"
```

---

## Certificate Problems

### Symptom: Certificate Expired

**Step 1: Check certificate expiration**

```bash
# Check cert-manager certificates
kubectl get certificates -A

# Describe problematic certificate
kubectl describe certificate <cert-name> -n <namespace>

# Check certificate secret
kubectl get secret <tls-secret-name> -n <namespace> -o jsonpath='{.data.tls\.crt}' | \
  base64 -d | openssl x509 -noout -dates
```

**Step 2: Force certificate renewal**

```bash
# Delete the certificate secret to trigger renewal
kubectl delete secret <tls-secret-name> -n <namespace>

# Or annotate certificate to trigger renewal
kubectl annotate certificate <cert-name> -n <namespace> \
  cert-manager.io/issuer-name- cert-manager.io/issuer-name=<issuer-name>

# Watch for renewal
kubectl get certificate <cert-name> -n <namespace> -w
```

### Symptom: Certificate Not Issued

**Step 1: Check certificate status**

```bash
# Check certificate
kubectl describe certificate <cert-name> -n <namespace>

# Check certificate request
kubectl get certificaterequest -n <namespace>
kubectl describe certificaterequest <cr-name> -n <namespace>

# Check cert-manager logs
kubectl logs -n cert-manager -l app=cert-manager
```

**Common Issues:**

#### DNS Challenge Failed

```bash
# Check DNS propagation
dig TXT _acme-challenge.<domain>

# Check Route53 records
aws route53 list-resource-record-sets \
  --hosted-zone-id <zone-id> \
  --query "ResourceRecordSets[?Type=='TXT']"
```

#### HTTP Challenge Failed

```bash
# Check ingress for challenge path
kubectl get ingress -n <namespace> -o yaml | grep -A 5 "acme"

# Test challenge URL
curl -v http://<domain>/.well-known/acme-challenge/<token>
```

### Symptom: TLS Handshake Failure

**Step 1: Test TLS connection**

```bash
# Test from outside cluster
openssl s_client -connect <domain>:443 -servername <domain>

# Test from inside cluster
kubectl run tls-test --image=curlimages/curl --rm -it --restart=Never -- \
  curl -v https://<domain>/health
```

**Step 2: Check certificate chain**

```bash
# Get full certificate chain
kubectl get secret <tls-secret-name> -n <namespace> -o jsonpath='{.data.tls\.crt}' | \
  base64 -d | openssl crl2pkcs7 -nocrl -certfile /dev/stdin | \
  openssl pkcs7 -print_certs -noout

# Verify chain
openssl verify -CAfile <ca-cert> <server-cert>
```

---

## ArgoCD Sync Issues

### Symptom: Application Out of Sync

**Step 1: Check sync status**

```bash
# List all applications
argocd app list

# Get detailed status
argocd app get <app-name>

# Check diff
argocd app diff <app-name>
```

**Step 2: Check sync error**

```bash
# View sync history
argocd app history <app-name>

# Get sync result details
argocd app get <app-name> -o json | jq '.status.operationState'
```

### Symptom: Sync Failed

**Common Causes and Solutions:**

#### Resource Already Exists

```
Error: resources "configmap/app-config" already exists
```

**Solution:**

```bash
# Option 1: Adopt existing resource
kubectl annotate configmap app-config -n <namespace> \
  argocd.argoproj.io/tracking-id=<app-name>:<group>/<kind>:<namespace>/<name>

# Option 2: Delete and let ArgoCD recreate
kubectl delete configmap app-config -n <namespace>
argocd app sync <app-name>
```

#### Invalid Manifest

```
Error: error validating data: unknown field "spec.foo"
```

**Solution:**

```bash
# Validate manifest locally
kubectl apply --dry-run=server -f <manifest.yaml>

# Check API version
kubectl api-resources | grep <resource-kind>

# Update manifest to use correct API version/schema
```

#### Namespace Not Found

```
Error: namespace "production" not found
```

**Solution:**

```bash
# Create namespace
kubectl create namespace production

# Or add namespace to sync wave -1 in ArgoCD app
# kubernetes/base/namespace.yaml should be synced first
```

### Symptom: Application Stuck in Progressing

**Step 1: Check application health**

```bash
# Get application details
argocd app get <app-name> -o json | jq '.status.health'

# Check which resources are not healthy
argocd app get <app-name> -o json | jq '.status.resources[] | select(.health.status != "Healthy")'
```

**Step 2: Check resource status**

```bash
# Find stuck deployment
kubectl get deployment -n <namespace>

# Check rollout status
kubectl rollout status deployment/<deployment-name> -n <namespace>

# Check for stuck pods
kubectl get pods -n <namespace> | grep -v Running
```

**Step 3: Force sync or rollback**

```bash
# Force sync (replace resources)
argocd app sync <app-name> --force

# Rollback to previous version
argocd app rollback <app-name>

# Or sync specific revision
argocd app sync <app-name> --revision <git-sha>
```

### Symptom: Git Repository Unreachable

**Step 1: Check repository connection**

```bash
# List repositories
argocd repo list

# Test repository connection
argocd repo get <repo-url>
```

**Step 2: Check credentials**

```bash
# Check repository secret
kubectl get secret -n argocd -l argocd.argoproj.io/secret-type=repository

# Update credentials if needed
argocd repo add <repo-url> \
  --username <username> \
  --password <password>
```

### Symptom: Webhook Not Triggering Sync

**Step 1: Check webhook configuration**

```bash
# Check ArgoCD server logs for webhook events
kubectl logs -n argocd -l app.kubernetes.io/name=argocd-server | grep webhook

# Verify webhook secret
kubectl get secret argocd-secret -n argocd -o jsonpath='{.data.webhook\.github\.secret}' | base64 -d
```

**Step 2: Test webhook manually**

```bash
# Trigger sync manually
argocd app sync <app-name>

# Or use API
curl -X POST https://argocd.example.com/api/v1/applications/<app-name>/sync \
  -H "Authorization: Bearer <token>"
```

---

## Quick Diagnostic Commands

### Cluster Overview

```bash
# Quick health check
kubectl get nodes && echo "---" && \
kubectl get pods -A | grep -v Running | grep -v Completed && echo "---" && \
kubectl top nodes
```

### Pod Diagnostics

```bash
# Full pod diagnostic
POD=<pod-name>
NS=<namespace>

echo "=== Pod Status ===" && \
kubectl get pod $POD -n $NS -o wide && \
echo "=== Events ===" && \
kubectl get events -n $NS --field-selector involvedObject.name=$POD --sort-by='.lastTimestamp' && \
echo "=== Logs (last 50 lines) ===" && \
kubectl logs $POD -n $NS --tail=50
```

### Network Diagnostics

```bash
# Network debug pod
kubectl run netdebug --image=nicolaka/netshoot --rm -it --restart=Never -- bash

# Inside debug pod:
# DNS test
nslookup kubernetes
# TCP test
nc -zv <service> <port>
# HTTP test
curl -v http://<service>:<port>/health
```

### Storage Diagnostics

```bash
# Check PVs and PVCs
kubectl get pv,pvc -A

# Check storage class
kubectl get storageclass

# Check CSI driver
kubectl get pods -n kube-system -l app.kubernetes.io/name=aws-ebs-csi-driver
```
