# Cluster Upgrade Runbook

This runbook covers the complete process for upgrading EKS clusters, including control plane, node groups, and add-ons.

## Table of Contents

1. [Pre-Upgrade Checklist](#pre-upgrade-checklist)
2. [EKS Version Upgrade Steps](#eks-version-upgrade-steps)
3. [Node Group Upgrade Procedure](#node-group-upgrade-procedure)
4. [Addon Upgrades](#addon-upgrades)
5. [Rollback Procedures](#rollback-procedures)
6. [Post-Upgrade Validation](#post-upgrade-validation)
7. [Troubleshooting Common Issues](#troubleshooting-common-issues)

---

## Pre-Upgrade Checklist

Complete all items before starting the upgrade.

### 1. Review Release Notes

```bash
# Check current version
kubectl version --short

# Review AWS EKS release notes
# https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html
```

**Action Items:**
- [ ] Read Kubernetes changelog for target version
- [ ] Review EKS-specific changes and deprecations
- [ ] Check for breaking API changes
- [ ] Review add-on compatibility matrix

### 2. Verify Cluster Health

```bash
# Check all nodes are Ready
kubectl get nodes
# Expected: All nodes in Ready state

# Check system pods
kubectl get pods -n kube-system
# Expected: All pods Running/Completed

# Check for pending pods
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
# Expected: No output (no stuck pods)

# Check component statuses
kubectl get componentstatuses
# Expected: All components healthy
```

### 3. Review Deprecated APIs

```bash
# Install kubent (kube-no-trouble)
brew install kubent

# Scan for deprecated APIs
kubent

# Alternative: Use kubectl to check specific API versions
kubectl get apiservices | grep -v "True"
```

**Action Items:**
- [ ] Update any deprecated API versions in manifests
- [ ] Test applications with new API versions in staging

### 4. Backup Critical Resources

```bash
# Backup all resources
kubectl get all -A -o yaml > backup-all-resources-$(date +%Y%m%d).yaml

# Backup ConfigMaps and Secrets
kubectl get configmaps -A -o yaml > backup-configmaps-$(date +%Y%m%d).yaml
kubectl get secrets -A -o yaml > backup-secrets-$(date +%Y%m%d).yaml

# Backup CRDs
kubectl get crds -o yaml > backup-crds-$(date +%Y%m%d).yaml

# Backup PVs and PVCs
kubectl get pv,pvc -A -o yaml > backup-storage-$(date +%Y%m%d).yaml
```

### 5. Verify Backup Systems

```bash
# Check Velero backups
velero backup get
# Expected: Recent successful backup

# Create on-demand backup
velero backup create pre-upgrade-$(date +%Y%m%d) --wait

# Verify backup completed
velero backup describe pre-upgrade-$(date +%Y%m%d)
```

### 6. Communication

- [ ] Notify stakeholders of maintenance window
- [ ] Update status page with scheduled maintenance
- [ ] Confirm on-call coverage during upgrade
- [ ] Document rollback decision point (time-based)

### 7. Pre-Flight Checks

```bash
# Check PodDisruptionBudgets
kubectl get pdb -A
# Review: Ensure PDBs won't block node draining

# Check for pods without proper resource requests
kubectl get pods -A -o json | jq -r '.items[] | select(.spec.containers[].resources.requests == null) | .metadata.namespace + "/" + .metadata.name'

# Verify cluster autoscaler is healthy (if used)
kubectl get pods -n kube-system -l app.kubernetes.io/name=cluster-autoscaler
```

---

## EKS Version Upgrade Steps

### Step 1: Update Control Plane via Terraform

```hcl
# In terraform/environments/<env>/main.tf
# Update the cluster version
module "eks" {
  # ...
  cluster_version = "1.29"  # Update to target version
}
```

```bash
# Plan the change
cd terraform/environments/prod
terraform plan -target=module.eks

# Expected output should show:
# - Control plane version change
# - No node group changes yet
```

### Step 2: Apply Control Plane Upgrade

```bash
# Apply the upgrade (control plane only)
terraform apply -target=module.eks.aws_eks_cluster.this

# Monitor the upgrade (takes 15-30 minutes)
watch -n 30 "aws eks describe-cluster --name gitops-platform-prod --query 'cluster.status'"

# Expected: Status changes from UPDATING to ACTIVE
```

### Step 3: Verify Control Plane Upgrade

```bash
# Check cluster version
aws eks describe-cluster --name gitops-platform-prod --query 'cluster.version'
# Expected: "1.29" (target version)

# Verify API server
kubectl version --short
# Server Version should match target

# Check control plane components
kubectl get pods -n kube-system -l tier=control-plane
```

---

## Node Group Upgrade Procedure

### Strategy: Rolling Update (Recommended)

This approach updates nodes one at a time, minimizing disruption.

### Step 1: Update Node Group Launch Template

```hcl
# In terraform/environments/<env>/main.tf
module "eks" {
  # ...
  eks_managed_node_groups = {
    general = {
      # Update AMI to match new Kubernetes version
      ami_type = "AL2_x86_64"
      # EKS will automatically select correct AMI for cluster version
    }
  }
}
```

### Step 2: Initiate Node Group Update

```bash
# Update via Terraform
terraform apply -target=module.eks.aws_eks_node_group.this

# Or update via AWS CLI
aws eks update-nodegroup-version \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general \
  --kubernetes-version 1.29
```

### Step 3: Monitor Node Rotation

```bash
# Watch node status
watch -n 10 "kubectl get nodes -o wide"

# Monitor node group update
aws eks describe-update \
  --name gitops-platform-prod \
  --update-id <update-id> \
  --nodegroup-name general

# Check for scheduling issues
kubectl get events --sort-by='.lastTimestamp' -A | grep -i schedul
```

### Step 4: Verify Node Health

```bash
# All nodes should be Ready with new version
kubectl get nodes -o custom-columns=NAME:.metadata.name,VERSION:.status.nodeInfo.kubeletVersion,STATUS:.status.conditions[-1].type

# Check node resources
kubectl top nodes

# Verify pods redistributed correctly
kubectl get pods -A -o wide | grep -v Running
```

### Alternative: Blue-Green Node Groups

For zero-downtime upgrades with more control:

```bash
# 1. Create new node group with updated version
aws eks create-nodegroup \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general-v129 \
  --kubernetes-version 1.29 \
  --node-role <node-role-arn> \
  --subnets <subnet-ids> \
  --instance-types t3.large \
  --scaling-config minSize=2,maxSize=10,desiredSize=3

# 2. Wait for new nodes to be Ready
kubectl get nodes -w

# 3. Cordon old nodes
kubectl cordon -l eks.amazonaws.com/nodegroup=general

# 4. Drain old nodes (respecting PDBs)
for node in $(kubectl get nodes -l eks.amazonaws.com/nodegroup=general -o name); do
  kubectl drain $node --ignore-daemonsets --delete-emptydir-data
done

# 5. Verify all pods running on new nodes
kubectl get pods -A -o wide

# 6. Delete old node group
aws eks delete-nodegroup \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general
```

---

## Addon Upgrades

### Check Current Addon Versions

```bash
# List installed addons
aws eks list-addons --cluster-name gitops-platform-prod

# Get addon versions
for addon in vpc-cni coredns kube-proxy; do
  echo "=== $addon ==="
  aws eks describe-addon \
    --cluster-name gitops-platform-prod \
    --addon-name $addon \
    --query 'addon.addonVersion'
done
```

### Check Compatible Versions

```bash
# List available versions for each addon
aws eks describe-addon-versions \
  --addon-name vpc-cni \
  --kubernetes-version 1.29 \
  --query 'addons[0].addonVersions[*].addonVersion'
```

### Upgrade VPC CNI

```bash
# Update VPC CNI addon
aws eks update-addon \
  --cluster-name gitops-platform-prod \
  --addon-name vpc-cni \
  --addon-version v1.15.0-eksbuild.2 \
  --resolve-conflicts OVERWRITE

# Verify update
kubectl get daemonset aws-node -n kube-system
kubectl get pods -n kube-system -l k8s-app=aws-node
```

### Upgrade CoreDNS

```bash
# Update CoreDNS addon
aws eks update-addon \
  --cluster-name gitops-platform-prod \
  --addon-name coredns \
  --addon-version v1.10.1-eksbuild.6

# Verify DNS is working
kubectl run dns-test --image=busybox:1.28 --rm -it --restart=Never -- nslookup kubernetes
```

### Upgrade kube-proxy

```bash
# Update kube-proxy addon
aws eks update-addon \
  --cluster-name gitops-platform-prod \
  --addon-name kube-proxy \
  --addon-version v1.29.0-eksbuild.1

# Verify kube-proxy
kubectl get daemonset kube-proxy -n kube-system
kubectl get pods -n kube-system -l k8s-app=kube-proxy
```

### Upgrade EBS CSI Driver

```bash
# Update EBS CSI Driver
aws eks update-addon \
  --cluster-name gitops-platform-prod \
  --addon-name aws-ebs-csi-driver \
  --addon-version v1.25.0-eksbuild.1

# Verify EBS CSI
kubectl get pods -n kube-system -l app.kubernetes.io/name=aws-ebs-csi-driver
```

---

## Rollback Procedures

### When to Rollback

- Control plane upgrade fails with errors
- Nodes cannot join cluster after upgrade
- Critical application failures post-upgrade
- Addon incompatibilities causing outages

### Control Plane Rollback

**Note:** EKS does not support downgrading the control plane version. Instead:

1. **If upgrade is in progress:** Wait for it to complete or fail
2. **If upgrade failed:** AWS automatically rolls back
3. **If upgrade succeeded but issues found:**
   - Keep control plane at new version
   - Rollback node groups to previous version
   - Fix application compatibility issues

### Node Group Rollback

```bash
# Option 1: Update node group to previous AMI
aws eks update-nodegroup-version \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general \
  --release-version 1.28.5-20240110 \
  --force

# Option 2: Create new node group with previous version
aws eks create-nodegroup \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general-rollback \
  --kubernetes-version 1.28 \
  --node-role <node-role-arn> \
  --subnets <subnet-ids> \
  --instance-types t3.large \
  --scaling-config minSize=2,maxSize=10,desiredSize=3

# Drain and remove problematic nodes
kubectl cordon <problematic-node>
kubectl drain <problematic-node> --ignore-daemonsets --delete-emptydir-data
```

### Addon Rollback

```bash
# Rollback addon to previous version
aws eks update-addon \
  --cluster-name gitops-platform-prod \
  --addon-name <addon-name> \
  --addon-version <previous-version>

# Or delete and reinstall
aws eks delete-addon \
  --cluster-name gitops-platform-prod \
  --addon-name <addon-name>

aws eks create-addon \
  --cluster-name gitops-platform-prod \
  --addon-name <addon-name> \
  --addon-version <previous-version>
```

---

## Post-Upgrade Validation

### Comprehensive Validation Checklist

```bash
# 1. Cluster version verification
echo "=== Cluster Version ==="
kubectl version --short

# 2. All nodes Ready and correct version
echo "=== Node Status ==="
kubectl get nodes -o wide

# 3. System pods healthy
echo "=== System Pods ==="
kubectl get pods -n kube-system

# 4. Application pods healthy
echo "=== Application Pods ==="
kubectl get pods -n production
kubectl get pods -n staging

# 5. Services accessible
echo "=== Services ==="
kubectl get svc -A

# 6. DNS working
echo "=== DNS Test ==="
kubectl run dns-test --image=busybox:1.28 --rm -it --restart=Never -- nslookup kubernetes

# 7. Ingress working
echo "=== Ingress ==="
kubectl get ingress -A

# 8. Storage working
echo "=== Storage ==="
kubectl get pvc -A
kubectl get pv

# 9. Metrics available
echo "=== Metrics ==="
kubectl top nodes
kubectl top pods -A --sort-by=cpu | head -20

# 10. ArgoCD sync status
echo "=== ArgoCD ==="
argocd app list
```

### Application Health Checks

```bash
# Check all deployments are available
kubectl get deployments -A -o custom-columns=NAMESPACE:.metadata.namespace,NAME:.metadata.name,READY:.status.readyReplicas,AVAILABLE:.status.availableReplicas

# Check for any pods in bad state
kubectl get pods -A | grep -v "Running\|Completed"

# Test critical endpoints
for endpoint in api.example.com app.example.com; do
  echo "Testing $endpoint..."
  curl -s -o /dev/null -w "%{http_code}" https://$endpoint/health
done
```

### Monitoring Validation

```bash
# Verify Prometheus is scraping
kubectl port-forward -n monitoring svc/prometheus 9090:9090 &
curl -s localhost:9090/api/v1/targets | jq '.data.activeTargets | length'
# Expected: Number of active targets > 0

# Check Grafana dashboards
kubectl port-forward -n monitoring svc/grafana 3000:3000 &
# Manually verify dashboards are loading

# Check alerting
kubectl port-forward -n monitoring svc/alertmanager 9093:9093 &
curl -s localhost:9093/api/v2/status | jq '.cluster.status'
# Expected: "ready"
```

---

## Troubleshooting Common Issues

### Issue: Nodes Not Joining Cluster

**Symptoms:**
- New nodes stuck in NotReady state
- Node group update stuck

**Diagnosis:**
```bash
# Check node status
kubectl describe node <node-name>

# Check AWS auth ConfigMap
kubectl get configmap aws-auth -n kube-system -o yaml

# Check node instance logs (from EC2 console or SSM)
# /var/log/messages
# /var/log/cloud-init-output.log
```

**Resolution:**
```bash
# Verify IAM role is correct
aws eks describe-nodegroup \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general \
  --query 'nodegroup.nodeRole'

# Check security groups allow required ports
aws ec2 describe-security-groups --group-ids <sg-id>

# Verify VPC CNI is running
kubectl get pods -n kube-system -l k8s-app=aws-node
```

### Issue: Pods Stuck in Pending

**Symptoms:**
- Pods not scheduling after upgrade
- "Insufficient resources" or "No nodes available"

**Diagnosis:**
```bash
# Check pod events
kubectl describe pod <pod-name> -n <namespace>

# Check node capacity
kubectl describe nodes | grep -A 5 "Allocated resources"

# Check taints on new nodes
kubectl get nodes -o custom-columns=NAME:.metadata.name,TAINTS:.spec.taints
```

**Resolution:**
```bash
# Remove unexpected taints if present
kubectl taint nodes <node-name> <taint-key>-

# Scale up node group if capacity issue
aws eks update-nodegroup-config \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general \
  --scaling-config desiredSize=5
```

### Issue: CoreDNS Not Working

**Symptoms:**
- DNS resolution failing
- Services not reachable by name

**Diagnosis:**
```bash
# Check CoreDNS pods
kubectl get pods -n kube-system -l k8s-app=kube-dns

# Check CoreDNS logs
kubectl logs -n kube-system -l k8s-app=kube-dns

# Test DNS from a pod
kubectl run dns-test --image=busybox:1.28 --rm -it --restart=Never -- nslookup kubernetes
```

**Resolution:**
```bash
# Restart CoreDNS
kubectl rollout restart deployment coredns -n kube-system

# If still failing, check CoreDNS ConfigMap
kubectl get configmap coredns -n kube-system -o yaml

# Verify cluster DNS service
kubectl get svc kube-dns -n kube-system
```

### Issue: VPC CNI Problems

**Symptoms:**
- Pods cannot communicate
- New pods not getting IP addresses

**Diagnosis:**
```bash
# Check aws-node pods
kubectl get pods -n kube-system -l k8s-app=aws-node

# Check aws-node logs
kubectl logs -n kube-system -l k8s-app=aws-node

# Check ENI allocation
aws ec2 describe-network-interfaces --filters "Name=description,Values=*EKS*"
```

**Resolution:**
```bash
# Restart aws-node daemonset
kubectl rollout restart daemonset aws-node -n kube-system

# Check IPAMD logs
kubectl logs -n kube-system -l k8s-app=aws-node -c aws-node | grep -i error

# Verify IAM permissions for VPC CNI
aws iam get-role-policy --role-name <node-role> --policy-name <policy-name>
```

### Issue: Addon Update Conflict

**Symptoms:**
- "Conflicts found" error during addon update
- Addon stuck in DEGRADED state

**Diagnosis:**
```bash
# Check addon status
aws eks describe-addon \
  --cluster-name gitops-platform-prod \
  --addon-name <addon-name>

# Check for manual modifications
kubectl get -n kube-system <resource-type> -l app.kubernetes.io/managed-by
```

**Resolution:**
```bash
# Force update with OVERWRITE
aws eks update-addon \
  --cluster-name gitops-platform-prod \
  --addon-name <addon-name> \
  --addon-version <version> \
  --resolve-conflicts OVERWRITE

# Or delete and recreate
aws eks delete-addon --cluster-name gitops-platform-prod --addon-name <addon-name>
aws eks create-addon --cluster-name gitops-platform-prod --addon-name <addon-name> --addon-version <version>
```

### Issue: API Deprecation Errors

**Symptoms:**
- "resource X is deprecated" warnings
- Resources not applying correctly

**Diagnosis:**
```bash
# Scan for deprecated APIs
kubent

# Check specific API versions
kubectl api-versions | grep -E "extensions/v1beta1|apps/v1beta"
```

**Resolution:**
```bash
# Update manifests to use current API versions
# Example: Ingress from extensions/v1beta1 to networking.k8s.io/v1

# Validate updated manifests
kubectl apply --dry-run=server -f <manifest.yaml>
```
