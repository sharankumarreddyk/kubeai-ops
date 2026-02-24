# Disaster Recovery Runbook

This runbook defines procedures for recovering from major disasters including region failures, data corruption, and complete infrastructure loss.

## Table of Contents

1. [DR Scenarios](#dr-scenarios)
2. [RTO and RPO Targets](#rto-and-rpo-targets)
3. [Backup Verification](#backup-verification)
4. [Database Restoration](#database-restoration)
5. [Application Recovery Steps](#application-recovery-steps)
6. [DNS Failover](#dns-failover)
7. [Communication Plan](#communication-plan)

---

## DR Scenarios

### Scenario 1: Single AZ Failure

**Impact:** Partial service degradation
**Likelihood:** Medium
**Recovery:** Automatic (if properly configured)

```bash
# Verify pods redistributed to healthy AZs
kubectl get pods -A -o wide | awk '{print $8}' | sort | uniq -c

# Check node distribution
kubectl get nodes -L topology.kubernetes.io/zone

# If pods stuck, force rescheduling
kubectl delete pod <pod-name> -n <namespace>
```

### Scenario 2: Complete Region Failure

**Impact:** Complete service outage
**Likelihood:** Low
**Recovery:** Manual failover to DR region

**Triggers:**
- AWS region status page shows outage
- All health checks failing for > 15 minutes
- AWS advisory received

### Scenario 3: Data Corruption

**Impact:** Data integrity issues
**Likelihood:** Low
**Recovery:** Point-in-time recovery

**Indicators:**
- Application errors indicating data inconsistency
- Database constraint violations
- Customer reports of missing/incorrect data

### Scenario 4: Security Breach / Ransomware

**Impact:** Complete infrastructure compromise
**Likelihood:** Low
**Recovery:** Clean rebuild from known-good backups

**Indicators:**
- Unusual access patterns
- Encryption of resources
- Security team notification

### Scenario 5: Kubernetes Control Plane Failure

**Impact:** Unable to manage workloads
**Likelihood:** Low (managed EKS)
**Recovery:** Wait for AWS restoration / rebuild cluster

```bash
# Check control plane status
aws eks describe-cluster --name gitops-platform-prod --query 'cluster.status'

# If FAILED, check AWS health dashboard
# If persistent, may need to rebuild cluster
```

### Scenario 6: Accidental Deletion

**Impact:** Varies based on what was deleted
**Likelihood:** Medium
**Recovery:** Restore from backup/Git

```bash
# If namespace deleted, restore from GitOps
argocd app sync <app-name> --prune=false

# If persistent volume deleted, restore from snapshot
aws ec2 create-volume --snapshot-id <snap-id> --availability-zone <az>
```

---

## RTO and RPO Targets

### Definitions

- **RTO (Recovery Time Objective):** Maximum acceptable downtime
- **RPO (Recovery Point Objective):** Maximum acceptable data loss

### Targets by Tier

| Tier | Service Examples | RTO | RPO |
|------|-----------------|-----|-----|
| Tier 1 | Core API, Auth, Payments | 1 hour | 5 minutes |
| Tier 2 | User Dashboard, Notifications | 4 hours | 1 hour |
| Tier 3 | Analytics, Reporting | 24 hours | 24 hours |
| Tier 4 | Internal Tools | 48 hours | 48 hours |

### Infrastructure Targets

| Component | RTO | RPO | Backup Frequency |
|-----------|-----|-----|------------------|
| Primary Database (RDS) | 1 hour | 5 minutes | Continuous (PITR) |
| Redis Cache | 2 hours | 1 hour | Hourly snapshots |
| S3 Buckets | 1 hour | 0 (cross-region) | Real-time replication |
| Elasticsearch | 4 hours | 1 hour | Daily snapshots |
| Kubernetes State | 1 hour | 0 (GitOps) | Continuous (Git) |

---

## Backup Verification

### Daily Verification Checklist

```bash
#!/bin/bash
# Run daily to verify backup health

echo "=== Verifying RDS Backups ==="
aws rds describe-db-instance-automated-backups \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBInstanceAutomatedBackups[0].{Status:Status,RestoreWindow:RestoreWindow}'

echo "=== Verifying Velero Backups ==="
velero backup get | head -10

echo "=== Verifying S3 Replication ==="
aws s3api get-bucket-replication --bucket gitops-platform-prod-data \
  --query 'ReplicationConfiguration.Rules[0].Status'

echo "=== Verifying Redis Snapshots ==="
aws elasticache describe-snapshots \
  --cache-cluster-id gitops-redis-prod \
  --query 'Snapshots[0].{Name:SnapshotName,Status:SnapshotStatus,Time:NodeSnapshots[0].SnapshotCreateTime}'
```

### Weekly Backup Test

```bash
# Test database restore to temporary instance
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier gitops-platform-prod \
  --target-db-instance-identifier gitops-platform-backup-test \
  --restore-time $(date -u +%Y-%m-%dT%H:%M:%SZ -d '1 hour ago') \
  --db-instance-class db.t3.small \
  --no-multi-az

# Wait for restore
aws rds wait db-instance-available \
  --db-instance-identifier gitops-platform-backup-test

# Run validation queries
PGPASSWORD=$DB_PASSWORD psql -h <backup-test-endpoint> -U admin -d platform -c "
SELECT COUNT(*) FROM users;
SELECT COUNT(*) FROM orders WHERE created_at > NOW() - INTERVAL '24 hours';
"

# Clean up test instance
aws rds delete-db-instance \
  --db-instance-identifier gitops-platform-backup-test \
  --skip-final-snapshot
```

### Monthly DR Drill

Schedule monthly DR drills to test:

1. Full region failover
2. Database point-in-time recovery
3. Application recovery from Git
4. DNS failover timing
5. Communication procedures

Document results in DR drill report.

---

## Database Restoration

### Point-in-Time Recovery (RDS)

```bash
# 1. Identify the target restore time
# Check CloudWatch logs for last known good time

# 2. Get available restore window
aws rds describe-db-instance-automated-backups \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBInstanceAutomatedBackups[0].RestoreWindow'

# 3. Initiate point-in-time recovery
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier gitops-platform-prod \
  --target-db-instance-identifier gitops-platform-restored \
  --restore-time "2024-01-15T10:30:00Z" \
  --db-instance-class db.r6g.large \
  --vpc-security-group-ids sg-xxxx \
  --db-subnet-group-name gitops-platform-db-subnet

# 4. Monitor restoration progress
watch -n 30 "aws rds describe-db-instances \
  --db-instance-identifier gitops-platform-restored \
  --query 'DBInstances[0].DBInstanceStatus'"

# Expected: Available after 30-60 minutes

# 5. Validate restored data
PGPASSWORD=$DB_PASSWORD psql -h <restored-endpoint> -U admin -d platform -c "
-- Check record counts
SELECT 'users' as table_name, COUNT(*) as count FROM users
UNION ALL
SELECT 'orders', COUNT(*) FROM orders
UNION ALL
SELECT 'payments', COUNT(*) FROM payments;

-- Check latest records
SELECT MAX(created_at) as latest_record FROM orders;
"

# 6. Update application configuration
kubectl set env deployment/api-gateway -n production \
  DATABASE_HOST=<restored-endpoint>

# Or update via GitOps:
# Edit kubernetes/overlays/prod/configmaps/database-config.yaml
# Commit and push, wait for ArgoCD sync
```

### Restore from Snapshot

```bash
# 1. List available snapshots
aws rds describe-db-snapshots \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBSnapshots[*].[DBSnapshotIdentifier,SnapshotCreateTime,Status]' \
  --output table

# 2. Restore from specific snapshot
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier gitops-platform-snapshot-restore \
  --db-snapshot-identifier rds:gitops-platform-prod-2024-01-15-03-00 \
  --db-instance-class db.r6g.large \
  --vpc-security-group-ids sg-xxxx \
  --db-subnet-group-name gitops-platform-db-subnet

# 3. Wait for availability
aws rds wait db-instance-available \
  --db-instance-identifier gitops-platform-snapshot-restore
```

### Cross-Region Database Restoration

```bash
# 1. Identify the DR region read replica
aws rds describe-db-instances \
  --region us-west-2 \
  --query 'DBInstances[?ReadReplicaSourceDBInstanceIdentifier!=null].[DBInstanceIdentifier,DBInstanceStatus]'

# 2. Promote read replica to standalone
aws rds promote-read-replica \
  --region us-west-2 \
  --db-instance-identifier gitops-platform-dr-replica

# 3. Wait for promotion
aws rds wait db-instance-available \
  --region us-west-2 \
  --db-instance-identifier gitops-platform-dr-replica

# 4. Update endpoint in DR region applications
```

### Redis Cache Restoration

```bash
# 1. List available snapshots
aws elasticache describe-snapshots \
  --cache-cluster-id gitops-redis-prod \
  --query 'Snapshots[*].[SnapshotName,NodeSnapshots[0].SnapshotCreateTime]'

# 2. Restore from snapshot
aws elasticache create-cache-cluster \
  --cache-cluster-id gitops-redis-restored \
  --snapshot-name gitops-redis-prod-20240115-0300 \
  --cache-node-type cache.r6g.large \
  --engine redis \
  --num-cache-nodes 1 \
  --security-group-ids sg-xxxx \
  --cache-subnet-group-name gitops-redis-subnet

# 3. Update application configuration
kubectl set env deployment/api-gateway -n production \
  REDIS_HOST=<restored-endpoint>
```

---

## Application Recovery Steps

### Full Application Recovery from Git

```bash
# 1. Ensure cluster is available
kubectl cluster-info

# 2. Verify ArgoCD is running
kubectl get pods -n argocd

# 3. If ArgoCD not available, reinstall
kubectl apply -n argocd -f argocd/install/install.yaml

# 4. Sync all applications
argocd app list | grep -v HEADER | while read app; do
  argocd app sync $(echo $app | awk '{print $1}') --prune
done

# 5. Monitor sync status
watch -n 5 "argocd app list"

# 6. Verify all pods running
kubectl get pods -A | grep -v Running
```

### Restore Specific Application

```bash
# 1. Restore from Velero backup
velero restore create --from-backup <backup-name> \
  --include-namespaces production \
  --include-resources deployments,services,configmaps,secrets

# 2. Check restore status
velero restore describe <restore-name>

# 3. Verify application
kubectl get pods -n production
kubectl get svc -n production

# 4. Test endpoints
curl -s https://api.example.com/health
```

### Restore Persistent Volumes

```bash
# 1. List available EBS snapshots
aws ec2 describe-snapshots \
  --filters "Name=tag:kubernetes.io/created-for/pvc/namespace,Values=production" \
  --query 'Snapshots[*].[SnapshotId,StartTime,VolumeSize,Tags[?Key==`Name`].Value|[0]]' \
  --output table

# 2. Create volume from snapshot
aws ec2 create-volume \
  --snapshot-id snap-xxxx \
  --availability-zone us-east-1a \
  --volume-type gp3 \
  --tag-specifications 'ResourceType=volume,Tags=[{Key=Name,Value=restored-pv}]'

# 3. Create PV pointing to restored volume
cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: PersistentVolume
metadata:
  name: restored-pv
spec:
  capacity:
    storage: 100Gi
  accessModes:
    - ReadWriteOnce
  persistentVolumeReclaimPolicy: Retain
  storageClassName: gp3
  awsElasticBlockStore:
    volumeID: vol-xxxx
    fsType: ext4
  nodeAffinity:
    required:
      nodeSelectorTerms:
        - matchExpressions:
            - key: topology.kubernetes.io/zone
              operator: In
              values:
                - us-east-1a
EOF

# 4. Bind PVC to restored PV
kubectl patch pvc <pvc-name> -n production -p '{"spec":{"volumeName":"restored-pv"}}'
```

### Application Recovery Order

For complex systems, recover in this order:

1. **Infrastructure** - DNS, load balancers, networking
2. **Databases** - Primary datastores
3. **Caches** - Redis, Memcached
4. **Message Queues** - RabbitMQ, Kafka
5. **Core Services** - Auth, API Gateway
6. **Application Services** - Business logic services
7. **Background Workers** - Async processors
8. **Monitoring** - Observability stack

---

## DNS Failover

### Route 53 Health Check Configuration

```bash
# Check current health check status
aws route53 get-health-check-status --health-check-id <health-check-id>

# List all health checks
aws route53 list-health-checks \
  --query 'HealthChecks[*].[Id,HealthCheckConfig.FullyQualifiedDomainName,HealthCheckConfig.Type]'
```

### Manual DNS Failover

```bash
# 1. Get current DNS records
aws route53 list-resource-record-sets \
  --hosted-zone-id <zone-id> \
  --query "ResourceRecordSets[?Name=='api.example.com.']"

# 2. Update to DR region endpoint
cat <<EOF > dns-failover.json
{
  "Changes": [
    {
      "Action": "UPSERT",
      "ResourceRecordSet": {
        "Name": "api.example.com",
        "Type": "A",
        "AliasTarget": {
          "DNSName": "dr-alb-xxxx.us-west-2.elb.amazonaws.com",
          "HostedZoneId": "Z35SXDOTRQ7X7K",
          "EvaluateTargetHealth": true
        }
      }
    }
  ]
}
EOF

aws route53 change-resource-record-sets \
  --hosted-zone-id <zone-id> \
  --change-batch file://dns-failover.json

# 3. Verify DNS propagation
dig api.example.com +short
# Should return DR region IP

# 4. Monitor for global propagation (may take up to 60 seconds)
watch -n 5 "dig api.example.com +short"
```

### Automatic Failover Configuration

```bash
# Create health check for primary
aws route53 create-health-check --caller-reference $(date +%s) \
  --health-check-config '{
    "IPAddress": "<primary-lb-ip>",
    "Port": 443,
    "Type": "HTTPS",
    "ResourcePath": "/health",
    "FullyQualifiedDomainName": "api.example.com",
    "RequestInterval": 10,
    "FailureThreshold": 2
  }'

# Configure failover routing policy
# Primary record (us-east-1)
cat <<EOF > primary-record.json
{
  "Changes": [{
    "Action": "UPSERT",
    "ResourceRecordSet": {
      "Name": "api.example.com",
      "Type": "A",
      "SetIdentifier": "primary",
      "Failover": "PRIMARY",
      "HealthCheckId": "<primary-health-check-id>",
      "AliasTarget": {
        "DNSName": "primary-alb.us-east-1.elb.amazonaws.com",
        "HostedZoneId": "Z35SXDOTRQ7X7K",
        "EvaluateTargetHealth": true
      }
    }
  }]
}
EOF

# Secondary record (us-west-2)
cat <<EOF > secondary-record.json
{
  "Changes": [{
    "Action": "UPSERT",
    "ResourceRecordSet": {
      "Name": "api.example.com",
      "Type": "A",
      "SetIdentifier": "secondary",
      "Failover": "SECONDARY",
      "AliasTarget": {
        "DNSName": "dr-alb.us-west-2.elb.amazonaws.com",
        "HostedZoneId": "Z1H1FL5HABSF5",
        "EvaluateTargetHealth": true
      }
    }
  }]
}
EOF

aws route53 change-resource-record-sets --hosted-zone-id <zone-id> --change-batch file://primary-record.json
aws route53 change-resource-record-sets --hosted-zone-id <zone-id> --change-batch file://secondary-record.json
```

### Failback Procedure

```bash
# 1. Verify primary region is healthy
curl -s https://primary-alb.us-east-1.elb.amazonaws.com/health

# 2. Verify data sync is complete (if applicable)
# Check database replication lag

# 3. Update health check to pass (if manually disabled)
aws route53 update-health-check \
  --health-check-id <primary-health-check-id> \
  --disabled=false

# 4. DNS should automatically fail back (if using automatic failover)
# For manual failover, reverse the DNS change

# 5. Monitor traffic shift
# Check CloudWatch metrics for both regions
```

---

## Communication Plan

### Internal Communication

#### Immediate (0-5 minutes)

```markdown
@channel :rotating_light: **DISASTER RECOVERY ACTIVATED** :rotating_light:

**Scenario:** [Region failure / Data corruption / etc.]
**Affected Systems:** [List affected services]
**Current Status:** DR procedures initiated

**Incident Commander:** @[IC Name]
**War Room:** #dr-incident-YYYYMMDD

All hands on deck. Join war room immediately.
```

#### Regular Updates (Every 15-30 minutes)

```markdown
**DR Update - [Time]**

**Progress:**
- [x] DR site activated
- [x] Database failover complete
- [ ] Application services recovering
- [ ] DNS failover pending

**Current Impact:** [Description]
**ETA to Recovery:** [Estimate]

**Next Update:** [Time]
```

### External Communication

#### Initial Customer Notification

```markdown
Subject: Service Disruption - Recovery in Progress

We are currently experiencing a service disruption affecting [services].

Our team has activated our disaster recovery procedures and is working to restore service as quickly as possible.

**Current Status:** Recovery in progress
**Expected Resolution:** Within [RTO]

We will provide updates every [30 minutes / 1 hour].

Updates will be posted at: https://status.example.com
```

#### Progress Update

```markdown
Subject: Service Disruption Update - [Time]

**Status:** Recovery in progress - [X]% complete

**Progress:**
- Core infrastructure: Restored
- Database: Restored
- Application services: In progress

**Expected Resolution:** [Updated estimate]

We apologize for the inconvenience and thank you for your patience.
```

#### Resolution Notification

```markdown
Subject: Service Restored

We are pleased to inform you that service has been fully restored.

**Incident Duration:** [Start time] - [End time]
**Total Downtime:** [Duration]

**What Happened:**
[Brief, non-technical explanation]

**What We Did:**
[Recovery actions taken]

**What We're Doing to Prevent Recurrence:**
[Preventive measures]

A detailed incident report will be published within [timeframe].

We apologize for any inconvenience this may have caused.
```

### Stakeholder Notification Matrix

| Stakeholder | Notify When | Method | Contact |
|-------------|-------------|--------|---------|
| Executive Team | DR activated | Phone + Email | distribution-list |
| Customer Success | Customer impact | Slack + Email | #cs-urgent |
| Sales | Major accounts affected | Email | sales-leadership |
| Support | DR activated | Slack | #support-urgent |
| Legal | Data loss/breach | Phone | legal-oncall |
| PR/Communications | Public impact | Phone + Email | pr-team |

### Post-DR Communication

```markdown
## Post-DR Report - [Date]

### Executive Summary
[2-3 sentences summarizing the event and recovery]

### Timeline
| Time | Event |
|------|-------|
| HH:MM | Issue detected |
| HH:MM | DR activated |
| HH:MM | Database restored |
| HH:MM | Services restored |
| HH:MM | Full recovery confirmed |

### Impact
- **Duration:** [Total downtime]
- **Users Affected:** [Number/percentage]
- **Data Loss:** [None / Description]
- **Revenue Impact:** [If applicable]

### What Worked Well
- [Point 1]
- [Point 2]

### Areas for Improvement
- [Point 1]
- [Point 2]

### Action Items
| Item | Owner | Due Date |
|------|-------|----------|
| [Action 1] | @name | YYYY-MM-DD |
| [Action 2] | @name | YYYY-MM-DD |
```
