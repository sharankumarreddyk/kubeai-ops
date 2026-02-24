# Architecture Overview

This document provides a comprehensive overview of the GitOps Platform architecture, including system components, data flows, security considerations, and deployment strategies.

## Table of Contents

- [System Architecture](#system-architecture)
- [Component Diagram](#component-diagram)
- [Service Descriptions](#service-descriptions)
- [Infrastructure Components](#infrastructure-components)
- [Data Flow Diagrams](#data-flow-diagrams)
- [Security Architecture](#security-architecture)
- [Deployment Architecture](#deployment-architecture)

## System Architecture

The GitOps Platform follows a microservices architecture deployed on Kubernetes, with infrastructure provisioned on AWS. The system is designed for:

- **High Availability**: Multi-AZ deployment with auto-scaling
- **Scalability**: Horizontal scaling of stateless services
- **Observability**: Full-stack monitoring and tracing
- **Security**: Defense in depth with multiple security layers
- **GitOps**: Declarative infrastructure and application management

### Architecture Principles

| Principle | Implementation |
|-----------|---------------|
| Loose Coupling | Services communicate via REST APIs and async events |
| Single Responsibility | Each service handles one business domain |
| Infrastructure as Code | All infrastructure defined in Terraform |
| GitOps | ArgoCD manages all deployments from Git |
| Observability | OpenTelemetry for traces, Prometheus for metrics, Loki for logs |
| Security by Default | Network policies, RBAC, secret management |

## Component Diagram

### High-Level Architecture

```
+-----------------------------------------------------------------------------------+
|                                    AWS Cloud                                       |
|  +-----------------------------------------------------------------------------+  |
|  |                              VPC (10.0.0.0/16)                              |  |
|  |                                                                             |  |
|  |  +------------------------+  +------------------------+  +---------------+ |  |
|  |  |   Public Subnet (AZ-a) |  |   Public Subnet (AZ-b) |  | Public Subnet | |  |
|  |  |      10.0.1.0/24       |  |      10.0.2.0/24       |  |   (AZ-c)      | |  |
|  |  |  +------------------+  |  |  +------------------+  |  +---------------+ |  |
|  |  |  |   NAT Gateway   |  |  |  |   NAT Gateway   |  |                     |  |
|  |  |  +------------------+  |  |  +------------------+  |                     |  |
|  |  +------------------------+  +------------------------+                     |  |
|  |                                                                             |  |
|  |  +------------------------+  +------------------------+  +---------------+ |  |
|  |  |  Private Subnet (AZ-a) |  |  Private Subnet (AZ-b) |  | Private Subnet| |  |
|  |  |      10.0.11.0/24      |  |      10.0.12.0/24      |  |    (AZ-c)     | |  |
|  |  |  +------------------+  |  |  +------------------+  |  +---------------+ |  |
|  |  |  |  EKS Node Group  |  |  |  |  EKS Node Group  |  |                     |  |
|  |  |  |  +-----------+   |  |  |  |  +-----------+   |  |                     |  |
|  |  |  |  | Pods      |   |  |  |  |  | Pods      |   |  |                     |  |
|  |  |  |  +-----------+   |  |  |  |  +-----------+   |  |                     |  |
|  |  |  +------------------+  |  |  +------------------+  |                     |  |
|  |  +------------------------+  +------------------------+                     |  |
|  |                                                                             |  |
|  |  +------------------------+  +------------------------+                     |  |
|  |  |   DB Subnet (AZ-a)     |  |   DB Subnet (AZ-b)     |                     |  |
|  |  |      10.0.21.0/24      |  |      10.0.22.0/24      |                     |  |
|  |  |  +------------------+  |  |  +------------------+  |                     |  |
|  |  |  | RDS Primary      |  |  |  | RDS Standby     |  |                     |  |
|  |  |  +------------------+  |  |  +------------------+  |                     |  |
|  |  +------------------------+  +------------------------+                     |  |
|  +-----------------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------------+
```

### Kubernetes Architecture

```
+-----------------------------------------------------------------------------------+
|                              EKS Cluster                                          |
|                                                                                   |
|  +----------------------------------+  +--------------------------------------+   |
|  |         System Namespace         |  |        Application Namespaces        |   |
|  |                                  |  |                                      |   |
|  |  kube-system:                    |  |  development / staging / production: |   |
|  |  - CoreDNS                       |  |  +--------------+ +--------------+   |   |
|  |  - kube-proxy                    |  |  | api-gateway  | | order-svc    |   |   |
|  |  - aws-node (VPC CNI)            |  |  |  Deployment  | |  Deployment  |   |   |
|  |  - metrics-server                |  |  |  Service     | |  Service     |   |   |
|  |                                  |  |  |  HPA         | |  HPA         |   |   |
|  |  ingress-nginx:                  |  |  +--------------+ +--------------+   |   |
|  |  - Ingress Controller            |  |                                      |   |
|  |  - LoadBalancer Service          |  |  +--------------+ +--------------+   |   |
|  |                                  |  |  | notif-svc    | | ai-agent     |   |   |
|  |  argocd:                         |  |  |  Deployment  | |  Deployment  |   |   |
|  |  - ArgoCD Server                 |  |  |  Service     | |  Service     |   |   |
|  |  - Application Controller        |  |  |  HPA         | |  RBAC        |   |   |
|  |  - Repo Server                   |  |  +--------------+ +--------------+   |   |
|  |                                  |  |                                      |   |
|  |  monitoring:                     |  |  +------------------------------+    |   |
|  |  - Prometheus                    |  |  | incident-dashboard           |    |   |
|  |  - Alertmanager                  |  |  |  Deployment                  |    |   |
|  |  - Grafana                       |  |  |  Service                     |    |   |
|  |  - Loki                          |  |  |  Ingress                     |    |   |
|  |  - Promtail                      |  |  +------------------------------+    |   |
|  +----------------------------------+  +--------------------------------------+   |
+-----------------------------------------------------------------------------------+
```

## Service Descriptions

### API Gateway

The API Gateway is the single entry point for all external traffic, implementing cross-cutting concerns.

```
+------------------------------------------------------------------+
|                         API Gateway                               |
|                                                                   |
|  +------------------+  +------------------+  +------------------+ |
|  |   Rate Limiter   |  | Circuit Breaker  |  |  JWT Auth        | |
|  |  (Token Bucket)  |  |   (per service)  |  |  Middleware      | |
|  +--------+---------+  +--------+---------+  +--------+---------+ |
|           |                     |                     |           |
|           +---------------------+---------------------+           |
|                                 |                                 |
|                    +------------v------------+                    |
|                    |     Request Router      |                    |
|                    +------------+------------+                    |
|                                 |                                 |
|           +---------------------+---------------------+           |
|           |                     |                     |           |
|  +--------v---------+  +--------v---------+  +--------v---------+ |
|  |  /api/v1/orders  |  | /api/v1/notif    |  |     /health      | |
|  |  Order Service   |  | Notif Service    |  |   Health Check   | |
|  +------------------+  +------------------+  +------------------+ |
+------------------------------------------------------------------+
```

**Key Features:**
- JWT-based authentication with configurable exempt paths
- Token bucket rate limiting (per-client and global)
- Circuit breaker with configurable thresholds
- Request/response logging with correlation IDs
- OpenTelemetry instrumentation

**Technology Stack:**
- FastAPI (Python 3.11+)
- HTTPX for async HTTP client
- Redis for distributed rate limiting
- Prometheus metrics exposure

### Order Service

Manages the complete order lifecycle with event-driven architecture.

```
+------------------------------------------------------------------+
|                        Order Service                              |
|                                                                   |
|  +------------------+     +------------------+                    |
|  |   REST Router    |     |  Event Publisher |                    |
|  |  /orders/*       |     |  (SNS/SQS)       |                    |
|  +--------+---------+     +--------+---------+                    |
|           |                        ^                              |
|           v                        |                              |
|  +------------------+     +--------+---------+                    |
|  |  Order Service   |---->|  Domain Events   |                    |
|  |  (Business Logic)|     |  - OrderCreated  |                    |
|  +--------+---------+     |  - OrderUpdated  |                    |
|           |               |  - OrderCancelled|                    |
|           v               +------------------+                    |
|  +------------------+                                             |
|  | Order Repository |                                             |
|  |  (Data Access)   |                                             |
|  +--------+---------+                                             |
|           |                                                       |
|           v                                                       |
|  +------------------+                                             |
|  |   PostgreSQL     |                                             |
|  |   (via SQLAlchemy)|                                            |
|  +------------------+                                             |
+------------------------------------------------------------------+
```

**Data Model:**

| Table | Description |
|-------|-------------|
| `orders` | Main order records |
| `order_items` | Line items for each order |
| `order_status_history` | Audit trail of status changes |

**Technology Stack:**
- FastAPI with SQLAlchemy ORM
- Alembic for database migrations
- PostgreSQL (RDS in production)
- Pydantic for data validation

### Notification Service

Multi-channel notification delivery with provider abstraction.

```
+------------------------------------------------------------------+
|                     Notification Service                          |
|                                                                   |
|  +------------------+     +------------------+                    |
|  | Event Consumer   |     |   REST Router    |                    |
|  | (Order Events)   |     |  /notifications  |                    |
|  +--------+---------+     +--------+---------+                    |
|           |                        |                              |
|           +----------+-------------+                              |
|                      |                                            |
|           +----------v----------+                                 |
|           | Notification Service|                                 |
|           | (Business Logic)    |                                 |
|           +----------+----------+                                 |
|                      |                                            |
|    +-----------------+-----------------+                          |
|    |                 |                 |                          |
|  +-v------+     +----v----+     +------v----+                     |
|  | Email  |     |   SMS   |     |  Webhook  |                     |
|  |Provider|     | Provider|     |  Provider |                     |
|  | (SES)  |     | (SNS)   |     |  (HTTP)   |                     |
|  +--------+     +---------+     +-----------+                     |
+------------------------------------------------------------------+
```

**Notification Types:**
- Email via AWS SES
- SMS via AWS SNS
- Webhook via HTTP POST

### AI Incident Agent

Automated incident detection, correlation, and response powered by multiple AI engines.

```
+------------------------------------------------------------------+
|                      AI Incident Agent                            |
|                                                                   |
|  +------------------+                                             |
|  | Webhook Receiver |<---- AlertManager / Prometheus              |
|  | /webhook/*       |                                             |
|  +--------+---------+                                             |
|           |                                                       |
|           v                                                       |
|  +------------------+     +------------------+                    |
|  | Alert Ingester   |---->| Incident Store   |                    |
|  | (Deduplication)  |     | (PostgreSQL)     |                    |
|  +--------+---------+     +------------------+                    |
|           |                        ^                              |
|           v                        |                              |
|  +------------------+     +--------+---------+                    |
|  | Log Correlator   |---->| Incident Model   |                    |
|  | (Loki Query)     |     | (Correlation)    |                    |
|  +--------+---------+     +------------------+                    |
|           |                                                       |
|           v                                                       |
|  +------------------------------------------------------------------+
|  |                    AI ENGINE LAYER                               |
|  |  +------------+ +------------+ +------------+ +------------+     |
|  |  |   Claude   | |   OpenAI   | |   Ollama   | |  Bedrock   |     |
|  |  | (Anthropic)| | (GPT-4)    | | (Local)    | |  (AWS)     |     |
|  |  +------------+ +------------+ +------------+ +------------+     |
|  |                         |                                        |
|  |                         v                                        |
|  |              +---------------------+                             |
|  |              | Root Cause Engine   |                             |
|  |              | - Analysis prompts  |                             |
|  |              | - Context building  |                             |
|  |              | - Confidence scoring|                             |
|  |              +---------------------+                             |
|  +------------------------------------------------------------------+
|           |                                                       |
|  +--------+--------+--------+--------+--------+                   |
|  |        |        |        |        |        |                   |
|  v        v        v        v        v        v                   |
| +------+ +------+ +------+ +------+ +------+ +------+             |
| |Remed.| |ChatOps| |Ticket| |Escal.| |Learn | |Priv. |             |
| |Exec  | |Slack  | |Jira  | |PD    | |ML    | |PII   |             |
| |K8s   | |Discord| |GitHub| |Opsg. | |Feedbk| |Redact|             |
| +------+ +------+ +------+ +------+ +------+ +------+             |
+------------------------------------------------------------------+
```

**Agent Capabilities:**
- Multi-engine AI support (Claude, OpenAI, Ollama, Bedrock, Mock)
- AlertManager webhook integration
- Log correlation from Loki
- AI-powered root cause analysis with confidence scoring
- Automated remediation actions (with safety validation)
- Remediation cooldown to prevent runaway automation

**ChatOps Integrations:**
- Slack (interactive commands, buttons, threads)
- Discord (webhooks, bot commands)
- Microsoft Teams (adaptive cards)

**External Integrations:**
- PagerDuty/Opsgenie (escalation, on-call routing)
- Jira/GitHub (automatic ticket creation)
- Datadog (metrics forwarding)

**Machine Learning:**
- Learns from resolved incidents
- Pattern recognition for recurring issues
- Similarity matching with past incidents
- Feedback loop for continuous improvement

**Security:**
- RBAC (Admin, Operator, Viewer, Service roles)
- OIDC/SSO authentication
- API key authentication
- PII redaction for compliance
- Audit logging

### Incident Dashboard

SvelteKit-based real-time incident management interface.

```
+------------------------------------------------------------------+
|                     Incident Dashboard                            |
|                                                                   |
|  +------------------------------------------------------------------+
|  |  Header (Navigation, User Menu)                                  |
|  +------------------------------------------------------------------+
|  |          |                                                       |
|  | Sidebar  |  Main Content Area                                    |
|  |          |  +--------------------------------------------------+ |
|  | - Home   |  |  Dashboard View                                  | |
|  | - Incid. |  |  +------------+ +------------+ +------------+    | |
|  | - Analyt.|  |  | Open Count | | MTTR Avg   | | Error Budget|    | |
|  | - Settings|  |  +------------+ +------------+ +------------+    | |
|  |          |  |                                                  | |
|  |          |  |  +------------------------------------------+    | |
|  |          |  |  |  Incident List / Detail View             |    | |
|  |          |  |  |  - Status badges                         |    | |
|  |          |  |  |  - Timeline                              |    | |
|  |          |  |  |  - Remediation actions                   |    | |
|  |          |  |  +------------------------------------------+    | |
|  |          |  +--------------------------------------------------+ |
|  +----------+-------------------------------------------------------+
+------------------------------------------------------------------+
```

**Features:**
- Real-time incident updates via polling/SSE
- Incident timeline with remediation steps
- Analytics dashboards (MTTR, severity trends)
- Notification configuration
- Integration settings (Slack, PagerDuty)

## Infrastructure Components

### EKS Cluster

```
+------------------------------------------------------------------+
|                        EKS Cluster                                |
|                                                                   |
|  Control Plane (AWS Managed):                                     |
|  - API Server (HA across 3 AZs)                                   |
|  - etcd (encrypted, backed up)                                    |
|  - Controller Manager                                             |
|  - Scheduler                                                      |
|                                                                   |
|  Node Groups:                                                     |
|  +------------------+  +------------------+  +------------------+ |
|  | General Workload |  | Memory Optimized |  |  Spot Instances  | |
|  | t3.large (3-10)  |  | r5.xlarge (2-5)  |  | m5.large (0-10)  | |
|  | On-Demand        |  | On-Demand        |  | Interruptible    | |
|  +------------------+  +------------------+  +------------------+ |
|                                                                   |
|  Add-ons:                                                         |
|  - VPC CNI (aws-node)                                             |
|  - CoreDNS                                                        |
|  - kube-proxy                                                     |
|  - EBS CSI Driver                                                 |
|  - AWS Load Balancer Controller                                   |
+------------------------------------------------------------------+
```

**Configuration:**
- Kubernetes version: 1.28+
- Cluster encryption: KMS-encrypted secrets
- Logging: Control plane logs to CloudWatch
- Authentication: OIDC with IAM roles for service accounts (IRSA)

### RDS PostgreSQL

```
+------------------------------------------------------------------+
|                      RDS PostgreSQL                               |
|                                                                   |
|  Instance Configuration:                                          |
|  - Engine: PostgreSQL 15                                          |
|  - Class: db.r5.large (production)                                |
|  - Storage: 100GB gp3, auto-scaling to 500GB                      |
|  - Multi-AZ: Yes (production)                                     |
|                                                                   |
|  Security:                                                        |
|  - Encryption at rest (KMS)                                       |
|  - SSL/TLS connections enforced                                   |
|  - IAM database authentication                                    |
|  - Security group: EKS nodes only                                 |
|                                                                   |
|  Monitoring:                                                      |
|  - Enhanced monitoring (60s interval)                             |
|  - Performance Insights (7 days retention)                        |
|  - CloudWatch alarms (CPU, connections, storage)                  |
|                                                                   |
|  Backup:                                                          |
|  - Automated backups: 7 days (dev), 30 days (prod)                |
|  - Point-in-time recovery enabled                                 |
+------------------------------------------------------------------+
```

### Observability Stack

```
+------------------------------------------------------------------+
|                     Observability Stack                           |
|                                                                   |
|  +--------------+     +--------------+     +--------------+       |
|  |  Prometheus  |     |    Loki      |     |   Grafana    |       |
|  |  (Metrics)   |     |   (Logs)     |     |  (Visualize) |       |
|  +------+-------+     +------+-------+     +------+-------+       |
|         |                    |                    |               |
|         v                    v                    v               |
|  +------+-------+     +------+-------+     +------+-------+       |
|  | ServiceMonitor|    |   Promtail   |     |  Dashboards  |       |
|  | PodMonitor   |     |  (DaemonSet) |     | - Cluster    |       |
|  +--------------+     +--------------+     | - Application|       |
|                                            | - SLO        |       |
|  +--------------+     +--------------+     +--------------+       |
|  | AlertManager |     | OpenTelemetry|                            |
|  | (Alerting)   |     |  Collector   |                            |
|  +------+-------+     +------+-------+                            |
|         |                    |                                    |
|         v                    v                                    |
|  +------+-------+     +------+-------+                            |
|  | Alert Rules  |     |   Traces     |                            |
|  | - Pod alerts |     | (Jaeger/Tempo)|                           |
|  | - Node alerts|     +--------------+                            |
|  | - App alerts |                                                 |
|  | - SLO alerts |                                                 |
|  +--------------+                                                 |
+------------------------------------------------------------------+
```

## Data Flow Diagrams

### Request Flow

```
User Request
     |
     v
+----+----+
| AWS ALB |  (TLS termination)
+---------+
     |
     v
+----+----+
| Ingress |  (NGINX, routing rules)
| NGINX   |
+---------+
     |
     v
+----+----+
|   API   |  (Auth, Rate Limit, Circuit Breaker)
| Gateway |
+---------+
     |
     +------------------+
     |                  |
     v                  v
+----+----+      +------+------+
|  Order  |      | Notification|
| Service |      |   Service   |
+---------+      +-------------+
     |                  |
     v                  v
+----+----+      +------+------+
|PostgreSQL|     |   Redis     |
| (RDS)   |      | (ElastiCache)|
+---------+      +-------------+
```

### Event Flow

```
Order Created
     |
     v
+----+------+
|   Order   |
|  Service  |
+-----+-----+
      |
      | Publish Event
      v
+-----+-----+
|  AWS SNS  |
|   Topic   |
+-----+-----+
      |
      +------------------+
      |                  |
      v                  v
+-----+-----+     +------+------+
| SQS Queue |     |  SQS Queue  |
| (Notif)   |     | (Analytics) |
+-----+-----+     +-------------+
      |
      v
+-----+-----+
|Notification|
|  Service  |
+-----------+
      |
      +------------------+------------------+
      |                  |                  |
      v                  v                  v
+-----+-----+     +------+------+    +------+------+
|   Email   |     |     SMS     |    |   Webhook   |
|   (SES)   |     |    (SNS)    |    |   (HTTP)    |
+-----------+     +-------------+    +-------------+
```

### Incident Response Flow

```
Alert Fired (Prometheus/AlertManager)
     |
     v
+----+----+
|  AI     |
| Agent   |<--- Webhook
+---------+
     |
     +------------------+
     |                  |
     v                  v
+----+----+      +------+------+
|Dedup &  |      |    Query    |
|Correlate|      |    Loki     |
+---------+      +------+------+
     |                  |
     +--------+---------+
              |
              v
     +--------+--------+
     |  Create/Update  |
     |    Incident     |
     +---------+-------+
               |
               v
     +---------+-------+
     |   AI Analysis   |
     |    (Claude)     |
     +---------+-------+
               |
     +---------+---------+
     |                   |
     v                   v
+----+----+       +------+------+
|Remediate|       |   Notify    |
|(K8s API)|       |(Slack/PD)  |
+---------+       +-------------+
```

## Security Architecture

### Defense in Depth

```
+------------------------------------------------------------------+
|                     Security Layers                               |
|                                                                   |
|  Layer 1: Network                                                 |
|  +--------------------------------------------------------------+ |
|  | - VPC with private subnets                                   | |
|  | - Security Groups (least privilege)                          | |
|  | - Network Policies (Kubernetes)                              | |
|  | - WAF (optional, at ALB)                                     | |
|  +--------------------------------------------------------------+ |
|                                                                   |
|  Layer 2: Authentication & Authorization                          |
|  +--------------------------------------------------------------+ |
|  | - AWS IAM for infrastructure                                 | |
|  | - IRSA for pod-level AWS access                              | |
|  | - Kubernetes RBAC                                            | |
|  | - JWT tokens for API authentication                          | |
|  +--------------------------------------------------------------+ |
|                                                                   |
|  Layer 3: Secrets Management                                      |
|  +--------------------------------------------------------------+ |
|  | - AWS Secrets Manager for credentials                        | |
|  | - Kubernetes Secrets (encrypted at rest)                     | |
|  | - External Secrets Operator                                  | |
|  +--------------------------------------------------------------+ |
|                                                                   |
|  Layer 4: Application Security                                    |
|  +--------------------------------------------------------------+ |
|  | - Input validation (Pydantic)                                | |
|  | - SQL injection prevention (ORM)                             | |
|  | - Rate limiting                                              | |
|  | - Security headers                                           | |
|  +--------------------------------------------------------------+ |
|                                                                   |
|  Layer 5: Container Security                                      |
|  +--------------------------------------------------------------+ |
|  | - Non-root containers                                        | |
|  | - Read-only root filesystem                                  | |
|  | - No privilege escalation                                    | |
|  | - Resource limits                                            | |
|  | - Gatekeeper policies                                        | |
|  +--------------------------------------------------------------+ |
|                                                                   |
|  Layer 6: Data Security                                           |
|  +--------------------------------------------------------------+ |
|  | - Encryption at rest (RDS, EBS, S3)                          | |
|  | - Encryption in transit (TLS everywhere)                     | |
|  | - Database SSL enforcement                                   | |
|  +--------------------------------------------------------------+ |
+------------------------------------------------------------------+
```

### Network Policies

```yaml
# Default deny all ingress
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-ingress
spec:
  podSelector: {}
  policyTypes:
    - Ingress

# Allow specific service communication
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-api-to-order
spec:
  podSelector:
    matchLabels:
      app: order-service
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: api-gateway
      ports:
        - port: 8000
```

## Deployment Architecture

### Multi-Environment Strategy

```
+------------------------------------------------------------------+
|                    Environment Progression                        |
|                                                                   |
|  +----------+     +----------+     +----------+     +----------+ |
|  |   Local  | --> |   Dev    | --> | Staging  | --> |   Prod   | |
|  |  (Kind)  |     |  (EKS)   |     |  (EKS)   |     |  (EKS)   | |
|  +----------+     +----------+     +----------+     +----------+ |
|                                                                   |
|  Characteristics:                                                 |
|  Local:    - Single node Kind cluster                             |
|            - Docker Compose dependencies                          |
|            - Minimal resources                                    |
|                                                                   |
|  Dev:      - Small EKS cluster (2 nodes)                          |
|            - Shared RDS instance                                  |
|            - Auto-deploy on merge                                 |
|                                                                   |
|  Staging:  - Production-like EKS (3 nodes)                        |
|            - Dedicated RDS (smaller instance)                     |
|            - Manual promotion                                     |
|            - Integration testing                                  |
|                                                                   |
|  Prod:     - HA EKS cluster (multi-AZ)                            |
|            - Multi-AZ RDS                                         |
|            - Approval required                                    |
|            - Canary deployments                                   |
+------------------------------------------------------------------+
```

### GitOps Deployment Flow

```
+------------------------------------------------------------------+
|                      GitOps Workflow                              |
|                                                                   |
|  Developer                                                        |
|      |                                                            |
|      | 1. Push code                                               |
|      v                                                            |
|  +--------+                                                       |
|  | GitHub |                                                       |
|  +---+----+                                                       |
|      |                                                            |
|      | 2. Trigger CI                                              |
|      v                                                            |
|  +--------+     +--------+                                        |
|  |  CI    |---->| Tests  |                                        |
|  | Actions|     | Lint   |                                        |
|  +---+----+     | Scan   |                                        |
|      |          +--------+                                        |
|      | 3. Build & Push Image                                      |
|      v                                                            |
|  +--------+                                                       |
|  |  ECR   |                                                       |
|  +---+----+                                                       |
|      |                                                            |
|      | 4. Update manifest (image tag)                             |
|      v                                                            |
|  +--------+                                                       |
|  | GitHub |  (config repo / same repo)                            |
|  +---+----+                                                       |
|      |                                                            |
|      | 5. Detect change                                           |
|      v                                                            |
|  +--------+                                                       |
|  | ArgoCD |                                                       |
|  +---+----+                                                       |
|      |                                                            |
|      | 6. Sync to cluster                                         |
|      v                                                            |
|  +--------+                                                       |
|  |  EKS   |                                                       |
|  +--------+                                                       |
+------------------------------------------------------------------+
```

### ArgoCD ApplicationSet Strategy

```yaml
# Environment-based ApplicationSet
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: services
spec:
  generators:
    - matrix:
        generators:
          - list:
              elements:
                - service: api-gateway
                - service: order-service
                - service: notification-service
          - list:
              elements:
                - env: dev
                  cluster: https://dev-cluster
                - env: staging
                  cluster: https://staging-cluster
                - env: prod
                  cluster: https://prod-cluster
  template:
    metadata:
      name: '{{service}}-{{env}}'
    spec:
      project: applications
      source:
        repoURL: https://github.com/sharankumarreddyk/kubeai-ops
        path: kubernetes/overlays/{{env}}
        targetRevision: HEAD
      destination:
        server: '{{cluster}}'
        namespace: '{{env}}'
      syncPolicy:
        automated:
          prune: true
          selfHeal: true
```

---

## Related Documentation

### Core Guides
- [Getting Started Guide](getting-started.md)
- [Local Development Guide](local-development.md)
- [Main README](../README.md)

### Configuration Guides
- [AI Engines Guide](ai-engines.md) - Configure Claude, OpenAI, Ollama, Bedrock
- [Integrations Guide](integrations.md) - ChatOps, PagerDuty, Jira, and more
- [Security Guide](security.md) - RBAC, OIDC, authentication

### Architecture Decisions
- [ADR-003: AI Agent Design](adr/003-ai-agent-design.md)
- [ADR-007: Multi-AI Engine Support](adr/007-multi-ai-engine-support.md)
- [All ADRs](adr/README.md)
