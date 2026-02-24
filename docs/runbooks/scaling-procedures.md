# Scaling Procedures Runbook

This runbook covers procedures for scaling applications and infrastructure to handle increased load, including horizontal scaling, vertical scaling, database scaling, and cost considerations.

## Table of Contents

1. [Horizontal Scaling (HPA, Replicas)](#horizontal-scaling-hpa-replicas)
2. [Vertical Scaling (Node Sizes)](#vertical-scaling-node-sizes)
3. [Database Scaling](#database-scaling)
4. [Cache Scaling](#cache-scaling)
5. [Load Testing Before Scaling](#load-testing-before-scaling)
6. [Cost Considerations](#cost-considerations)

---

## Horizontal Scaling (HPA, Replicas)

### Manual Replica Scaling

Use for immediate scaling needs or when HPA is not configured.

```bash
# Check current replica count
kubectl get deployment <deployment-name> -n <namespace> -o wide

# Scale up manually
kubectl scale deployment <deployment-name> -n <namespace> --replicas=10

# Verify scaling
kubectl get pods -n <namespace> -l app=<app-name> -w
# Expected: New pods starting, eventually all in Running state

# Check distribution across nodes
kubectl get pods -n <namespace> -l app=<app-name> -o wide
```

### Horizontal Pod Autoscaler (HPA)

#### Check Existing HPA Configuration

```bash
# List all HPAs
kubectl get hpa -A

# Describe specific HPA
kubectl describe hpa <hpa-name> -n <namespace>

# Check HPA metrics
kubectl get hpa <hpa-name> -n <namespace> -o yaml
```

#### Create or Update HPA

```yaml
# hpa.yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: api-gateway-hpa
  namespace: production
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api-gateway
  minReplicas: 3
  maxReplicas: 50
  metrics:
    # CPU-based scaling
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
    # Memory-based scaling
    - type: Resource
      resource:
        name: memory
        target:
          type: Utilization
          averageUtilization: 80
    # Custom metric (requests per second)
    - type: Pods
      pods:
        metric:
          name: http_requests_per_second
        target:
          type: AverageValue
          averageValue: 1000
  behavior:
    scaleDown:
      stabilizationWindowSeconds: 300  # Wait 5 min before scaling down
      policies:
        - type: Percent
          value: 10
          periodSeconds: 60
    scaleUp:
      stabilizationWindowSeconds: 0  # Scale up immediately
      policies:
        - type: Percent
          value: 100
          periodSeconds: 15
        - type: Pods
          value: 4
          periodSeconds: 15
      selectPolicy: Max
```

```bash
# Apply HPA
kubectl apply -f hpa.yaml

# Verify HPA is working
kubectl get hpa api-gateway-hpa -n production -w
```

#### HPA Troubleshooting

```bash
# Check if metrics-server is running
kubectl get pods -n kube-system -l k8s-app=metrics-server

# Check if metrics are available
kubectl top pods -n <namespace>

# Check HPA events for issues
kubectl describe hpa <hpa-name> -n <namespace> | grep -A 10 Events

# Common issues:
# - "unable to get metrics": metrics-server not running
# - "missing request for cpu": resource requests not set on pods
```

### Pod Disruption Budgets (PDB)

Ensure PDBs are configured before scaling to prevent disruptions.

```yaml
# pdb.yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: api-gateway-pdb
  namespace: production
spec:
  minAvailable: 2  # Or use maxUnavailable: 1
  selector:
    matchLabels:
      app: api-gateway
```

```bash
# Check existing PDBs
kubectl get pdb -n <namespace>

# Apply PDB
kubectl apply -f pdb.yaml
```

### KEDA (Kubernetes Event-Driven Autoscaling)

For advanced autoscaling based on external metrics.

```yaml
# keda-scaledobject.yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: order-service-scaler
  namespace: production
spec:
  scaleTargetRef:
    name: order-service
  minReplicaCount: 2
  maxReplicaCount: 100
  pollingInterval: 15
  cooldownPeriod: 300
  triggers:
    # Scale based on SQS queue length
    - type: aws-sqs-queue
      metadata:
        queueURL: https://sqs.us-east-1.amazonaws.com/123456789/orders
        queueLength: "10"
        awsRegion: us-east-1
    # Scale based on Prometheus metric
    - type: prometheus
      metadata:
        serverAddress: http://prometheus.monitoring:9090
        metricName: http_requests_total
        threshold: "100"
        query: sum(rate(http_requests_total{service="order-service"}[2m]))
```

---

## Vertical Scaling (Node Sizes)

### Adding Larger Node Groups

```bash
# 1. Create new node group with larger instances
aws eks create-nodegroup \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general-large \
  --node-role arn:aws:iam::123456789:role/EKSNodeRole \
  --subnets subnet-xxx subnet-yyy subnet-zzz \
  --instance-types m6i.2xlarge m6i.4xlarge \
  --scaling-config minSize=2,maxSize=20,desiredSize=3 \
  --labels workload=general,size=large \
  --taints dedicated=high-memory:NoSchedule  # Optional: taint for specific workloads

# 2. Wait for nodes to be ready
kubectl get nodes -w

# 3. Migrate workloads to new nodes
# Option A: Update deployment with node selector
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "nodeSelector": {
          "size": "large"
        }
      }
    }
  }
}'

# Option B: Use tolerations for tainted nodes
kubectl patch deployment <deployment-name> -n <namespace> -p '
{
  "spec": {
    "template": {
      "spec": {
        "tolerations": [
          {
            "key": "dedicated",
            "operator": "Equal",
            "value": "high-memory",
            "effect": "NoSchedule"
          }
        ]
      }
    }
  }
}'

# 4. Verify pods moved to new nodes
kubectl get pods -n <namespace> -o wide
```

### Vertical Pod Autoscaler (VPA)

For automatically adjusting resource requests.

```yaml
# vpa.yaml
apiVersion: autoscaling.k8s.io/v1
kind: VerticalPodAutoscaler
metadata:
  name: api-gateway-vpa
  namespace: production
spec:
  targetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: api-gateway
  updatePolicy:
    updateMode: "Auto"  # Options: Off, Initial, Recreate, Auto
  resourcePolicy:
    containerPolicies:
      - containerName: api-gateway
        minAllowed:
          cpu: 100m
          memory: 128Mi
        maxAllowed:
          cpu: 4
          memory: 8Gi
        controlledResources: ["cpu", "memory"]
```

```bash
# Check VPA recommendations
kubectl describe vpa api-gateway-vpa -n production

# View recommended resources
kubectl get vpa api-gateway-vpa -n production -o jsonpath='{.status.recommendation.containerRecommendations[0]}'
```

### Node Scaling with Cluster Autoscaler

```bash
# Check cluster autoscaler status
kubectl get pods -n kube-system -l app.kubernetes.io/name=cluster-autoscaler

# Check autoscaler logs
kubectl logs -n kube-system -l app.kubernetes.io/name=cluster-autoscaler --tail=100

# Check autoscaler activity
kubectl get configmap cluster-autoscaler-status -n kube-system -o yaml

# Manually trigger scale-up by creating pending pods
# (Cluster autoscaler will add nodes when pods can't be scheduled)
```

### Node Group Scaling

```bash
# Scale node group via AWS CLI
aws eks update-nodegroup-config \
  --cluster-name gitops-platform-prod \
  --nodegroup-name general \
  --scaling-config minSize=3,maxSize=30,desiredSize=10

# Scale via Terraform (preferred for GitOps)
# Update in terraform/environments/prod/main.tf:
# eks_managed_node_groups.general.scaling_config.desired_size = 10
terraform apply -target=module.eks.aws_eks_node_group.this
```

---

## Database Scaling

### RDS Read Replicas

```bash
# 1. Create read replica
aws rds create-db-instance-read-replica \
  --db-instance-identifier gitops-platform-prod-replica-1 \
  --source-db-instance-identifier gitops-platform-prod \
  --db-instance-class db.r6g.xlarge \
  --availability-zone us-east-1b \
  --no-publicly-accessible

# 2. Wait for replica to be available
aws rds wait db-instance-available \
  --db-instance-identifier gitops-platform-prod-replica-1

# 3. Get replica endpoint
aws rds describe-db-instances \
  --db-instance-identifier gitops-platform-prod-replica-1 \
  --query 'DBInstances[0].Endpoint.Address'

# 4. Update application configuration for read replica
kubectl create configmap db-read-config -n production \
  --from-literal=READ_DB_HOST=gitops-platform-prod-replica-1.xxxxx.us-east-1.rds.amazonaws.com \
  --dry-run=client -o yaml | kubectl apply -f -

# 5. Update deployment to use read replica for read operations
kubectl set env deployment/api-gateway -n production \
  READ_DATABASE_HOST=gitops-platform-prod-replica-1.xxxxx.us-east-1.rds.amazonaws.com
```

### RDS Instance Vertical Scaling

```bash
# 1. Check current instance class
aws rds describe-db-instances \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBInstances[0].DBInstanceClass'

# 2. Modify instance class (will cause brief downtime during maintenance window)
aws rds modify-db-instance \
  --db-instance-identifier gitops-platform-prod \
  --db-instance-class db.r6g.2xlarge \
  --apply-immediately  # Remove for maintenance window application

# 3. Monitor modification progress
aws rds describe-db-instances \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBInstances[0].{Status:DBInstanceStatus,PendingModifications:PendingModifiedValues}'

# Expected: Status changes to "modifying", then "available"
```

### RDS Storage Scaling

```bash
# 1. Check current storage
aws rds describe-db-instances \
  --db-instance-identifier gitops-platform-prod \
  --query 'DBInstances[0].{Storage:AllocatedStorage,MaxStorage:MaxAllocatedStorage,StorageType:StorageType}'

# 2. Increase storage (no downtime for gp2/gp3)
aws rds modify-db-instance \
  --db-instance-identifier gitops-platform-prod \
  --allocated-storage 500 \
  --apply-immediately

# 3. Enable storage autoscaling
aws rds modify-db-instance \
  --db-instance-identifier gitops-platform-prod \
  --max-allocated-storage 1000 \
  --apply-immediately
```

### RDS Aurora Scaling

```bash
# Add Aurora replica
aws rds create-db-instance \
  --db-instance-identifier gitops-aurora-replica-2 \
  --db-instance-class db.r6g.large \
  --engine aurora-postgresql \
  --db-cluster-identifier gitops-aurora-cluster

# Configure Aurora Auto Scaling
aws application-autoscaling register-scalable-target \
  --service-namespace rds \
  --resource-id cluster:gitops-aurora-cluster \
  --scalable-dimension rds:cluster:ReadReplicaCount \
  --min-capacity 1 \
  --max-capacity 5

aws application-autoscaling put-scaling-policy \
  --service-namespace rds \
  --resource-id cluster:gitops-aurora-cluster \
  --scalable-dimension rds:cluster:ReadReplicaCount \
  --policy-name aurora-scaling-policy \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration '{
    "TargetValue": 70.0,
    "PredefinedMetricSpecification": {
      "PredefinedMetricType": "RDSReaderAverageCPUUtilization"
    },
    "ScaleOutCooldown": 300,
    "ScaleInCooldown": 300
  }'
```

### Database Connection Pooling

For high connection scenarios, implement PgBouncer.

```yaml
# pgbouncer-deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: pgbouncer
  namespace: production
spec:
  replicas: 2
  selector:
    matchLabels:
      app: pgbouncer
  template:
    metadata:
      labels:
        app: pgbouncer
    spec:
      containers:
        - name: pgbouncer
          image: edoburu/pgbouncer:1.21.0
          ports:
            - containerPort: 5432
          env:
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: database-credentials
                  key: url
            - name: POOL_MODE
              value: transaction
            - name: MAX_CLIENT_CONN
              value: "1000"
            - name: DEFAULT_POOL_SIZE
              value: "50"
          resources:
            requests:
              cpu: 100m
              memory: 128Mi
            limits:
              cpu: 500m
              memory: 256Mi
```

---

## Cache Scaling

### Redis Cluster Mode

```bash
# 1. Create Redis cluster with sharding
aws elasticache create-replication-group \
  --replication-group-id gitops-redis-cluster \
  --replication-group-description "Redis cluster for GitOps Platform" \
  --engine redis \
  --cache-node-type cache.r6g.large \
  --num-node-groups 3 \
  --replicas-per-node-group 2 \
  --automatic-failover-enabled \
  --cache-subnet-group-name gitops-redis-subnet \
  --security-group-ids sg-xxxx

# 2. Check cluster status
aws elasticache describe-replication-groups \
  --replication-group-id gitops-redis-cluster \
  --query 'ReplicationGroups[0].Status'
```

### Redis Horizontal Scaling (Add Shards)

```bash
# Add shards to existing cluster
aws elasticache modify-replication-group-shard-configuration \
  --replication-group-id gitops-redis-cluster \
  --node-group-count 5 \
  --apply-immediately

# Monitor resharding progress
aws elasticache describe-replication-groups \
  --replication-group-id gitops-redis-cluster \
  --query 'ReplicationGroups[0].{Status:Status,ReshardingProgress:ReshardingStatus}'
```

### Redis Vertical Scaling

```bash
# Scale up node type
aws elasticache modify-replication-group \
  --replication-group-id gitops-redis-cluster \
  --cache-node-type cache.r6g.xlarge \
  --apply-immediately

# Monitor scaling progress
watch -n 30 "aws elasticache describe-replication-groups \
  --replication-group-id gitops-redis-cluster \
  --query 'ReplicationGroups[0].Status'"
```

### Application-Level Caching

```yaml
# Configure application caching layers
apiVersion: v1
kind: ConfigMap
metadata:
  name: cache-config
  namespace: production
data:
  REDIS_CLUSTER_ENDPOINTS: |
    gitops-redis-cluster.xxxx.clustercfg.use1.cache.amazonaws.com:6379
  CACHE_TTL_SECONDS: "300"
  CACHE_MAX_CONNECTIONS: "100"
  LOCAL_CACHE_SIZE_MB: "256"
  LOCAL_CACHE_TTL_SECONDS: "60"
```

---

## Load Testing Before Scaling

### Pre-Scaling Load Test

Always load test before making scaling decisions.

```bash
# 1. Set up load testing environment
kubectl create namespace load-test

# 2. Deploy k6 load testing
cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: ConfigMap
metadata:
  name: k6-script
  namespace: load-test
data:
  script.js: |
    import http from 'k6/http';
    import { check, sleep } from 'k6';

    export const options = {
      stages: [
        { duration: '2m', target: 100 },   // Ramp up
        { duration: '5m', target: 100 },   // Steady state
        { duration: '2m', target: 200 },   // Increase load
        { duration: '5m', target: 200 },   // Steady state
        { duration: '2m', target: 0 },     // Ramp down
      ],
      thresholds: {
        http_req_duration: ['p(95)<500'],  // 95% of requests under 500ms
        http_req_failed: ['rate<0.01'],    // Error rate under 1%
      },
    };

    export default function () {
      const res = http.get('https://api.example.com/health');
      check(res, {
        'status is 200': (r) => r.status === 200,
        'response time < 500ms': (r) => r.timings.duration < 500,
      });
      sleep(1);
    }
---
apiVersion: batch/v1
kind: Job
metadata:
  name: k6-load-test
  namespace: load-test
spec:
  template:
    spec:
      containers:
        - name: k6
          image: grafana/k6:latest
          command: ["k6", "run", "/scripts/script.js"]
          volumeMounts:
            - name: k6-script
              mountPath: /scripts
      volumes:
        - name: k6-script
          configMap:
            name: k6-script
      restartPolicy: Never
EOF

# 3. Monitor load test
kubectl logs -f -n load-test job/k6-load-test
```

### Monitoring During Load Test

```bash
# Watch pod metrics
watch -n 5 "kubectl top pods -n production"

# Watch HPA behavior
watch -n 5 "kubectl get hpa -n production"

# Check for throttling
kubectl get events -n production --sort-by='.lastTimestamp' | grep -i throttl

# Monitor error rates in Prometheus
# Query: sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m]))
```

### Load Test Checklist

```markdown
## Pre-Load Test Checklist

- [ ] Notify stakeholders of load test schedule
- [ ] Verify monitoring is working
- [ ] Check current resource utilization
- [ ] Ensure sufficient headroom in limits
- [ ] Have rollback plan ready
- [ ] Disable auto-scaling during test (if testing specific config)

## During Load Test

- [ ] Monitor error rates
- [ ] Monitor latency (p50, p95, p99)
- [ ] Monitor CPU/memory usage
- [ ] Monitor database connections
- [ ] Monitor cache hit rates
- [ ] Watch for any alerts firing

## Post-Load Test

- [ ] Analyze results
- [ ] Document findings
- [ ] Update scaling recommendations
- [ ] Clean up test resources
```

---

## Cost Considerations

### Cost Monitoring

```bash
# Check current EC2 instance costs
aws ce get-cost-and-usage \
  --time-period Start=$(date -d '30 days ago' +%Y-%m-%d),End=$(date +%Y-%m-%d) \
  --granularity DAILY \
  --metrics "UnblendedCost" \
  --group-by Type=DIMENSION,Key=SERVICE \
  --filter '{"Dimensions":{"Key":"SERVICE","Values":["Amazon Elastic Compute Cloud - Compute"]}}'

# Check RDS costs
aws ce get-cost-and-usage \
  --time-period Start=$(date -d '30 days ago' +%Y-%m-%d),End=$(date +%Y-%m-%d) \
  --granularity MONTHLY \
  --metrics "UnblendedCost" \
  --filter '{"Dimensions":{"Key":"SERVICE","Values":["Amazon Relational Database Service"]}}'
```

### Cost-Effective Scaling Strategies

#### 1. Use Spot Instances for Non-Critical Workloads

```yaml
# Spot instance node group
apiVersion: eksctl.io/v1alpha5
kind: ClusterConfig
metadata:
  name: gitops-platform-prod
managedNodeGroups:
  - name: spot-workers
    instanceTypes: ["m5.large", "m5a.large", "m5d.large"]
    spot: true
    minSize: 2
    maxSize: 20
    labels:
      lifecycle: spot
    taints:
      - key: lifecycle
        value: spot
        effect: NoSchedule
```

#### 2. Right-Size Containers

```bash
# Check actual resource usage vs requests
kubectl top pods -n production --containers | while read line; do
  echo "$line"
done

# Compare with requests
kubectl get pods -n production -o custom-columns=\
NAME:.metadata.name,\
CPU_REQ:.spec.containers[0].resources.requests.cpu,\
MEM_REQ:.spec.containers[0].resources.requests.memory
```

#### 3. Use Reserved Instances for Baseline

```bash
# Check RI coverage
aws ce get-reservation-coverage \
  --time-period Start=$(date -d '30 days ago' +%Y-%m-%d),End=$(date +%Y-%m-%d) \
  --granularity MONTHLY \
  --group-by Type=DIMENSION,Key=INSTANCE_TYPE
```

#### 4. Implement Scheduled Scaling

```yaml
# Scale down during off-hours
apiVersion: batch/v1
kind: CronJob
metadata:
  name: scale-down-non-prod
  namespace: kube-system
spec:
  schedule: "0 22 * * 1-5"  # 10 PM weekdays
  jobTemplate:
    spec:
      template:
        spec:
          containers:
            - name: kubectl
              image: bitnami/kubectl:latest
              command:
                - /bin/sh
                - -c
                - |
                  kubectl scale deployment --all -n staging --replicas=1
                  kubectl scale deployment --all -n dev --replicas=0
          restartPolicy: OnFailure
---
apiVersion: batch/v1
kind: CronJob
metadata:
  name: scale-up-non-prod
  namespace: kube-system
spec:
  schedule: "0 7 * * 1-5"  # 7 AM weekdays
  jobTemplate:
    spec:
      template:
        spec:
          containers:
            - name: kubectl
              image: bitnami/kubectl:latest
              command:
                - /bin/sh
                - -c
                - |
                  kubectl scale deployment --all -n staging --replicas=2
                  kubectl scale deployment --all -n dev --replicas=1
          restartPolicy: OnFailure
```

### Cost Estimation Before Scaling

```bash
# Estimate EC2 costs for scaling
# m6i.xlarge: ~$0.192/hour = ~$138/month
# m6i.2xlarge: ~$0.384/hour = ~$276/month

# Calculate scaling cost
CURRENT_NODES=5
NEW_NODES=10
HOURLY_COST=0.192
MONTHLY_HOURS=730

echo "Current monthly cost: \$$(echo "$CURRENT_NODES * $HOURLY_COST * $MONTHLY_HOURS" | bc)"
echo "New monthly cost: \$$(echo "$NEW_NODES * $HOURLY_COST * $MONTHLY_HOURS" | bc)"
echo "Additional monthly cost: \$$(echo "($NEW_NODES - $CURRENT_NODES) * $HOURLY_COST * $MONTHLY_HOURS" | bc)"
```

### Cost Alerts

```bash
# Set up AWS Budget alert
aws budgets create-budget \
  --account-id 123456789012 \
  --budget '{
    "BudgetName": "EKS-Monthly-Budget",
    "BudgetLimit": {"Amount": "10000", "Unit": "USD"},
    "TimeUnit": "MONTHLY",
    "BudgetType": "COST"
  }' \
  --notifications-with-subscribers '[{
    "Notification": {
      "NotificationType": "ACTUAL",
      "ComparisonOperator": "GREATER_THAN",
      "Threshold": 80,
      "ThresholdType": "PERCENTAGE"
    },
    "Subscribers": [{
      "SubscriptionType": "EMAIL",
      "Address": "ops-team@example.com"
    }]
  }]'
```
