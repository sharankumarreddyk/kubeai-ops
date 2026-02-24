# Local Development Guide

This guide provides detailed instructions for setting up and working with the GitOps Platform in a local development environment.

## Table of Contents

- [Local Environment Setup](#local-environment-setup)
- [Kind Cluster Creation](#kind-cluster-creation)
- [LocalStack Configuration](#localstack-configuration)
- [Service Development Workflow](#service-development-workflow)
- [Testing Locally](#testing-locally)
- [Debugging Tips](#debugging-tips)
- [Common Issues and Solutions](#common-issues-and-solutions)

## Local Environment Setup

### Overview

The local development environment consists of:

| Component | Purpose | Port |
|-----------|---------|------|
| Kind Cluster | Local Kubernetes | 6443 (API) |
| PostgreSQL | Database | 5432 |
| Redis | Caching/Rate Limiting | 6379 |
| LocalStack | AWS Service Emulation | 4566 |
| Prometheus | Metrics | 9090 |
| Grafana | Visualization | 3000 |
| Local Registry | Container Images | 5001 |

### Quick Setup

The fastest way to get started:

```bash
cd local-dev
./setup.sh
```

### Manual Setup

If you prefer manual control or need to troubleshoot:

#### Step 1: Start Docker Services

```bash
cd local-dev

# Create required directories
mkdir -p prometheus grafana/provisioning/datasources

# Start all services
docker-compose up -d

# Verify services are healthy
docker-compose ps
```

#### Step 2: Create Kind Cluster

```bash
# Create cluster with configuration
kind create cluster --config kind-config.yaml

# Verify cluster
kubectl cluster-info
kubectl get nodes
```

#### Step 3: Connect Registry to Kind Network

```bash
# Connect local registry to Kind network
docker network connect kind kind-registry 2>/dev/null || true

# Configure registry in cluster
kubectl apply -f - <<EOF
apiVersion: v1
kind: ConfigMap
metadata:
  name: local-registry-hosting
  namespace: kube-public
data:
  localRegistryHosting.v1: |
    host: "localhost:5001"
    help: "https://kind.sigs.k8s.io/docs/user/local-registry/"
EOF
```

#### Step 4: Install Ingress Controller

```bash
# Add Helm repository
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update

# Install ingress-nginx
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx \
  --create-namespace \
  --set controller.hostPort.enabled=true \
  --set controller.service.type=NodePort \
  --set controller.watchIngressWithoutClass=true \
  --wait
```

#### Step 5: Create Namespaces

```bash
kubectl create namespace development --dry-run=client -o yaml | kubectl apply -f -
kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
```

#### Step 6: Deploy Applications

```bash
# Using Kustomize
kubectl apply -k ../kubernetes/overlays/local

# Or using Helm
helm upgrade --install api-gateway ../kubernetes/helm-charts/app-chart \
  -f ../kubernetes/helm-charts/app-chart/values-local.yaml \
  -n development
```

### Configure /etc/hosts (Optional)

For friendly URLs:

```bash
# Add these entries to /etc/hosts
sudo tee -a /etc/hosts << EOF
127.0.0.1 api.local.gitops.dev
127.0.0.1 grafana.local.gitops.dev
127.0.0.1 prometheus.local.gitops.dev
127.0.0.1 order.local.gitops.dev
127.0.0.1 notification.local.gitops.dev
EOF
```

## Kind Cluster Creation

### Cluster Configuration

The Kind cluster is configured in `local-dev/kind-config.yaml`:

```yaml
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: gitops-local

networking:
  podSubnet: "10.244.0.0/16"
  serviceSubnet: "10.96.0.0/12"

# Local registry configuration
containerdConfigPatches:
  - |-
    [plugins."io.containerd.grpc.v1.cri".registry.mirrors."localhost:5001"]
      endpoint = ["http://kind-registry:5000"]

nodes:
  # Control plane with ingress ports
  - role: control-plane
    kubeadmConfigPatches:
      - |
        kind: InitConfiguration
        nodeRegistration:
          kubeletExtraArgs:
            node-labels: "ingress-ready=true"
    extraPortMappings:
      - containerPort: 80
        hostPort: 80
        protocol: TCP
      - containerPort: 443
        hostPort: 443
        protocol: TCP

  # Worker nodes
  - role: worker
  - role: worker
```

### Cluster Operations

```bash
# List clusters
kind get clusters

# Get cluster info
kubectl cluster-info --context kind-gitops-local

# Access cluster nodes
docker exec -it gitops-local-control-plane bash

# Delete cluster
kind delete cluster --name gitops-local

# Export kubeconfig
kind export kubeconfig --name gitops-local
```

### Resource Allocation

Adjust Docker Desktop resources for better performance:

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| CPU | 4 cores | 6 cores |
| Memory | 8 GB | 12 GB |
| Disk | 20 GB | 40 GB |

## LocalStack Configuration

### Supported Services

LocalStack emulates the following AWS services:

| Service | Endpoint | Purpose |
|---------|----------|---------|
| S3 | http://localhost:4566 | Object storage |
| Secrets Manager | http://localhost:4566 | Secret storage |
| SQS | http://localhost:4566 | Message queues |
| SNS | http://localhost:4566 | Pub/Sub |
| SES | http://localhost:4566 | Email sending |
| IAM | http://localhost:4566 | Identity management |

### AWS CLI Configuration

```bash
# Configure AWS CLI for LocalStack
aws configure --profile localstack

# Use these values:
# AWS Access Key ID: test
# AWS Secret Access Key: test
# Default region: us-east-1
# Default output format: json

# Or set environment variables
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export AWS_DEFAULT_REGION=us-east-1
export AWS_ENDPOINT_URL=http://localhost:4566
```

### Using LocalStack

```bash
# Create S3 bucket
aws --endpoint-url=http://localhost:4566 s3 mb s3://my-bucket

# List buckets
aws --endpoint-url=http://localhost:4566 s3 ls

# Create SQS queue
aws --endpoint-url=http://localhost:4566 sqs create-queue --queue-name my-queue

# Create secret
aws --endpoint-url=http://localhost:4566 secretsmanager create-secret \
  --name my-secret \
  --secret-string '{"username":"admin","password":"secret"}'

# Create SNS topic
aws --endpoint-url=http://localhost:4566 sns create-topic --name my-topic
```

### LocalStack Dashboard

Access the LocalStack dashboard at http://localhost:4566/_localstack/health

### Initializing AWS Resources

Create an initialization script at `local-dev/scripts/init-aws.sh`:

```bash
#!/bin/bash
# Initialize AWS resources in LocalStack

ENDPOINT="http://localhost:4566"

# Create S3 buckets
aws --endpoint-url=$ENDPOINT s3 mb s3://gitops-uploads
aws --endpoint-url=$ENDPOINT s3 mb s3://gitops-logs

# Create SQS queues
aws --endpoint-url=$ENDPOINT sqs create-queue --queue-name order-events
aws --endpoint-url=$ENDPOINT sqs create-queue --queue-name notification-events

# Create SNS topics
aws --endpoint-url=$ENDPOINT sns create-topic --name order-notifications

# Create secrets
aws --endpoint-url=$ENDPOINT secretsmanager create-secret \
  --name /gitops/database \
  --secret-string '{"username":"postgres","password":"postgres"}'

echo "AWS resources initialized in LocalStack"
```

## Service Development Workflow

### Running Services Locally

#### API Gateway

```bash
cd services/api-gateway

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/gitops
export REDIS_URL=redis://localhost:6379
export LOG_LEVEL=DEBUG
export ENVIRONMENT=development

# Run with hot reload
uvicorn app.main:app --reload --port 8080
```

#### Order Service

```bash
cd services/order-service

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Set environment variables
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/orders
export REDIS_URL=redis://localhost:6379

# Run service
uvicorn app.main:app --reload --port 8001
```

#### Notification Service

```bash
cd services/notification-service

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/notifications
export AWS_ENDPOINT_URL=http://localhost:4566

# Run service
uvicorn app.main:app --reload --port 8002
```

#### Incident Dashboard

```bash
cd incident-dashboard

# Install dependencies
npm install

# Run development server
npm run dev
```

#### AI Incident Agent

```bash
cd ai-incident-agent

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export ANTHROPIC_API_KEY=your-api-key
export LOKI_URL=http://localhost:3100
export PROMETHEUS_URL=http://localhost:9090

# Run agent
python -m agent.main
```

### Building Docker Images

```bash
# Build individual service
docker build -t localhost:5001/api-gateway:latest services/api-gateway

# Push to local registry
docker push localhost:5001/api-gateway:latest

# Build all services
for service in api-gateway order-service notification-service; do
  docker build -t localhost:5001/$service:latest services/$service
  docker push localhost:5001/$service:latest
done

# Verify images in registry
curl http://localhost:5001/v2/_catalog
```

### Deploying to Kind

```bash
# Deploy using Kustomize
kubectl apply -k kubernetes/overlays/local

# Or update a specific deployment
kubectl set image deployment/api-gateway \
  api-gateway=localhost:5001/api-gateway:latest \
  -n development

# Force rollout
kubectl rollout restart deployment/api-gateway -n development

# Watch rollout
kubectl rollout status deployment/api-gateway -n development
```

### Development Loop

```
+------------------+
|   Write Code     |
+--------+---------+
         |
         v
+--------+---------+
|   Run Tests      |
|   make test      |
+--------+---------+
         |
         v
+--------+---------+
|  Build Image     |
| docker build ... |
+--------+---------+
         |
         v
+--------+---------+
|  Push to Registry|
| docker push ...  |
+--------+---------+
         |
         v
+--------+---------+
| Deploy to Kind   |
| kubectl apply    |
+--------+---------+
         |
         v
+--------+---------+
|   Test in K8s    |
+--------+---------+
         |
         v
+--------+---------+
|   Commit & Push  |
+------------------+
```

## Testing Locally

### Unit Tests

```bash
# API Gateway
cd services/api-gateway
pytest tests/ -v

# Order Service
cd services/order-service
pytest tests/ -v --cov=app

# Notification Service
cd services/notification-service
pytest tests/ -v

# AI Incident Agent
cd ai-incident-agent
pytest tests/ -v
```

### Integration Tests

```bash
# Ensure services are running
docker-compose up -d

# Run integration tests
cd tests
pytest integration/ -v --tb=long
```

### API Testing with curl

```bash
# Health check
curl http://localhost:8080/health

# Create order (via API Gateway)
curl -X POST http://localhost:8080/api/v1/orders \
  -H "Content-Type: application/json" \
  -d '{
    "customer_id": "cust-123",
    "items": [
      {"product_id": "prod-1", "quantity": 2, "price": 10.99}
    ]
  }'

# Get orders
curl http://localhost:8080/api/v1/orders

# Send notification
curl -X POST http://localhost:8080/api/v1/notifications \
  -H "Content-Type: application/json" \
  -d '{
    "type": "email",
    "recipient": "test@example.com",
    "subject": "Test",
    "body": "Hello World"
  }'
```

### Load Testing

```bash
# Install k6
brew install k6

# Run load test
k6 run tests/load/api-gateway.js
```

Example k6 script (`tests/load/api-gateway.js`):

```javascript
import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 10,
  duration: '30s',
};

export default function () {
  const res = http.get('http://localhost:8080/health');
  check(res, {
    'status is 200': (r) => r.status === 200,
    'response time < 200ms': (r) => r.timings.duration < 200,
  });
  sleep(1);
}
```

## Debugging Tips

### Viewing Logs

```bash
# Docker Compose service logs
docker-compose logs -f postgres
docker-compose logs -f redis

# Kubernetes pod logs
kubectl logs -f deployment/api-gateway -n development
kubectl logs -f deployment/order-service -n development --tail=100

# All pods in namespace
kubectl logs -l app=api-gateway -n development --all-containers

# Previous container logs (after crash)
kubectl logs deployment/api-gateway -n development --previous
```

### Port Forwarding

```bash
# Forward service to local port
kubectl port-forward svc/api-gateway 8080:80 -n development

# Forward pod directly
kubectl port-forward pod/api-gateway-xxx 8080:8000 -n development

# Forward Prometheus
kubectl port-forward svc/prometheus 9090:9090 -n monitoring
```

### Exec into Containers

```bash
# Docker container
docker exec -it gitops-postgres psql -U postgres

# Kubernetes pod
kubectl exec -it deployment/api-gateway -n development -- /bin/bash

# Run one-off command
kubectl exec deployment/order-service -n development -- python -c "print('hello')"
```

### Database Access

```bash
# Connect to PostgreSQL
docker exec -it gitops-postgres psql -U postgres -d gitops

# Common queries
\dt                     # List tables
\d+ orders              # Describe table
SELECT * FROM orders;   # Query data

# Or use psql directly
psql postgresql://postgres:postgres@localhost:5432/gitops
```

### Redis Access

```bash
# Connect to Redis
docker exec -it gitops-redis redis-cli

# Common commands
KEYS *                  # List all keys
GET key                 # Get value
INFO                    # Server info
MONITOR                 # Watch commands in real-time
```

### Network Debugging

```bash
# Check service endpoints
kubectl get endpoints -n development

# DNS resolution
kubectl run -it --rm debug --image=busybox -- nslookup api-gateway.development.svc.cluster.local

# Network connectivity
kubectl run -it --rm debug --image=curlimages/curl -- curl http://api-gateway.development.svc.cluster.local/health
```

### Prometheus Queries

Access Prometheus at http://localhost:9090 and try these queries:

```promql
# Request rate
rate(http_requests_total[5m])

# Error rate
rate(http_requests_total{status=~"5.."}[5m])

# Request duration
histogram_quantile(0.95, rate(http_request_duration_seconds_bucket[5m]))

# Pod CPU usage
sum(rate(container_cpu_usage_seconds_total[5m])) by (pod)
```

### VS Code Debugging

Create `.vscode/launch.json`:

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "API Gateway",
      "type": "python",
      "request": "launch",
      "module": "uvicorn",
      "args": ["app.main:app", "--reload", "--port", "8080"],
      "cwd": "${workspaceFolder}/services/api-gateway",
      "envFile": "${workspaceFolder}/.env",
      "console": "integratedTerminal"
    },
    {
      "name": "Order Service",
      "type": "python",
      "request": "launch",
      "module": "uvicorn",
      "args": ["app.main:app", "--reload", "--port", "8001"],
      "cwd": "${workspaceFolder}/services/order-service",
      "envFile": "${workspaceFolder}/.env"
    }
  ]
}
```

## Common Issues and Solutions

### Issue: Kind Cluster Creation Fails

**Symptoms:**
- `ERROR: failed to create cluster`
- Docker daemon not responding

**Solutions:**

```bash
# Restart Docker
# macOS
killall Docker && open -a Docker

# Linux
sudo systemctl restart docker

# Clean up and retry
kind delete cluster --name gitops-local
docker system prune -f
kind create cluster --config kind-config.yaml
```

### Issue: Cannot Pull Images from Local Registry

**Symptoms:**
- `ImagePullBackOff`
- `ErrImagePull`

**Solutions:**

```bash
# Verify registry is running
docker ps | grep registry

# Check registry connection to Kind network
docker network inspect kind | grep kind-registry

# Reconnect if needed
docker network connect kind kind-registry

# Verify image exists
curl http://localhost:5001/v2/_catalog
curl http://localhost:5001/v2/api-gateway/tags/list
```

### Issue: Services Cannot Connect to Database

**Symptoms:**
- `Connection refused`
- `FATAL: database does not exist`

**Solutions:**

```bash
# Check PostgreSQL is running
docker ps | grep postgres
docker logs gitops-postgres

# Verify database exists
docker exec -it gitops-postgres psql -U postgres -c "\l"

# Create database if missing
docker exec -it gitops-postgres psql -U postgres -c "CREATE DATABASE orders;"

# Check connectivity from Kind
kubectl run -it --rm debug --image=postgres:15 -- \
  psql postgresql://postgres:postgres@host.docker.internal:5432/gitops
```

### Issue: Ingress Not Working

**Symptoms:**
- 404 errors
- Connection refused on port 80

**Solutions:**

```bash
# Check ingress controller
kubectl get pods -n ingress-nginx
kubectl logs -n ingress-nginx -l app.kubernetes.io/component=controller

# Verify ingress resources
kubectl get ingress -n development
kubectl describe ingress -n development

# Check service endpoints
kubectl get endpoints -n development

# Test from within cluster
kubectl run -it --rm debug --image=curlimages/curl -- \
  curl http://api-gateway.development.svc.cluster.local/health
```

### Issue: Out of Memory

**Symptoms:**
- Pods in `OOMKilled` state
- Docker Desktop becomes slow

**Solutions:**

```bash
# Check resource usage
docker stats

# Reduce replicas
kubectl scale deployment --all --replicas=1 -n development

# Increase Docker Desktop memory (Settings -> Resources)

# Clean up unused resources
docker system prune -a
kubectl delete pods --field-selector=status.phase=Failed -A
```

### Issue: LocalStack Services Not Working

**Symptoms:**
- AWS CLI commands fail
- Services cannot connect to AWS

**Solutions:**

```bash
# Check LocalStack health
curl http://localhost:4566/_localstack/health

# Restart LocalStack
docker-compose restart localstack

# Check logs
docker logs gitops-localstack

# Verify endpoint configuration
aws --endpoint-url=http://localhost:4566 sts get-caller-identity
```

### Issue: Database Migrations Fail

**Symptoms:**
- Alembic errors
- Schema mismatch

**Solutions:**

```bash
# Check current migration state
alembic current

# Reset migrations (WARNING: destroys data)
alembic downgrade base
alembic upgrade head

# Generate new migration
alembic revision --autogenerate -m "description"

# Manual fix if needed
docker exec -it gitops-postgres psql -U postgres -d orders -c "DROP TABLE alembic_version;"
alembic upgrade head
```

### Issue: Hot Reload Not Working

**Symptoms:**
- Code changes not reflected
- uvicorn not detecting changes

**Solutions:**

```bash
# Ensure proper volume mounts in docker-compose
# Check file watcher limits (Linux)
echo fs.inotify.max_user_watches=524288 | sudo tee -a /etc/sysctl.conf
sudo sysctl -p

# Use polling mode
uvicorn app.main:app --reload --reload-dir app
```

---

## Useful Makefile Commands

Add these to a `Makefile` in the project root:

```makefile
.PHONY: setup teardown build deploy logs test

# Start local environment
setup:
	cd local-dev && ./setup.sh

# Stop and clean local environment
teardown:
	cd local-dev && ./teardown.sh

# Build all service images
build:
	@for service in api-gateway order-service notification-service; do \
		docker build -t localhost:5001/$$service:latest services/$$service; \
		docker push localhost:5001/$$service:latest; \
	done

# Deploy to local Kind cluster
deploy:
	kubectl apply -k kubernetes/overlays/local

# Tail logs from all services
logs:
	kubectl logs -f -l app.kubernetes.io/part-of=gitops-platform -n development --all-containers

# Run all tests
test:
	@for service in api-gateway order-service notification-service; do \
		cd services/$$service && pytest tests/ -v; \
	done

# Port forward common services
forward:
	kubectl port-forward svc/api-gateway 8080:80 -n development &
	kubectl port-forward svc/grafana 3000:80 -n monitoring &
	kubectl port-forward svc/prometheus 9090:9090 -n monitoring &

# Clean up resources
clean:
	docker system prune -f
	kubectl delete pods --field-selector=status.phase=Failed -A
```

---

## Related Documentation

- [Architecture Overview](architecture.md)
- [Getting Started Guide](getting-started.md)
- [Main README](../README.md)
