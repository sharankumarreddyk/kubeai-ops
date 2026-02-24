# KubeAI-Ops Helm Chart

AI-powered Kubernetes incident response platform that leverages large language models to analyze, diagnose, and suggest remediation for Kubernetes incidents.

## Features

- **AI-Powered Analysis**: Uses OpenAI, Anthropic, or other LLM providers to analyze incidents
- **Real-time Dashboard**: Web-based dashboard for incident visualization and management
- **Prometheus Integration**: Automatic alert ingestion and correlation
- **Slack & PagerDuty**: Native notification integrations
- **Kubernetes Native**: Deep integration with Kubernetes API for comprehensive diagnostics

## Prerequisites

- Kubernetes 1.23+
- Helm 3.8+
- PV provisioner support (for PostgreSQL persistence)
- An API key from OpenAI or Anthropic

## Installation

### Quick Start

```bash
# Add the Helm repository
helm repo add kubeai-ops https://charts.kubeai-ops.io
helm repo update

# Install with default configuration
helm install kubeai-ops sharankumarreddyk/kubeai-ops \
  --namespace kubeai-ops \
  --create-namespace \
  --set aiAgent.apiKeys.openaiApiKey=<your-api-key>
```

### Production Installation

```bash
# Create namespace
kubectl create namespace kubeai-ops

# Create secrets
kubectl create secret generic kubeai-ops-api-keys \
  --namespace kubeai-ops \
  --from-literal=openai-api-key=<your-openai-key>

kubectl create secret generic kubeai-ops-slack \
  --namespace kubeai-ops \
  --from-literal=slack-webhook-url=<your-webhook-url>

# Install with production values
helm install kubeai-ops sharankumarreddyk/kubeai-ops \
  --namespace kubeai-ops \
  --values production-values.yaml
```

### Using External PostgreSQL

```yaml
# values.yaml
postgresql:
  enabled: false
  external:
    host: your-postgres-host.example.com
    port: 5432
    database: kubeai_ops
    username: kubeai_ops
    existingSecret: your-postgres-secret
    passwordKey: password
    sslMode: require
```

### Using Existing Prometheus

```yaml
# values.yaml
prometheus:
  enabled: true
  existing:
    enabled: true
    url: http://prometheus-server.monitoring.svc.cluster.local:80
```

## Configuration

### Global Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `global.imagePullSecrets` | Image pull secrets for private registries | `[]` |
| `global.nameOverride` | Override the release name | `""` |
| `global.fullnameOverride` | Override the full release name | `""` |

### AI Agent Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `aiAgent.enabled` | Enable the AI agent component | `true` |
| `aiAgent.image.repository` | AI agent image repository | `ghcr.io/kubeai-ops/ai-agent` |
| `aiAgent.image.tag` | AI agent image tag | `""` (uses appVersion) |
| `aiAgent.image.pullPolicy` | Image pull policy | `IfNotPresent` |
| `aiAgent.replicaCount` | Number of AI agent replicas | `1` |
| `aiAgent.resources.limits.cpu` | CPU limit | `2` |
| `aiAgent.resources.limits.memory` | Memory limit | `4Gi` |
| `aiAgent.resources.requests.cpu` | CPU request | `500m` |
| `aiAgent.resources.requests.memory` | Memory request | `1Gi` |
| `aiAgent.config.provider` | AI provider (openai, anthropic) | `openai` |
| `aiAgent.config.model` | Model to use | `gpt-4-turbo-preview` |
| `aiAgent.config.maxTokens` | Max tokens for responses | `4096` |
| `aiAgent.config.temperature` | Temperature (0.0-1.0) | `0.1` |
| `aiAgent.config.timeout` | API timeout in seconds | `120` |
| `aiAgent.config.cacheEnabled` | Enable response caching | `true` |
| `aiAgent.apiKeys.existingSecret` | Existing secret for API keys | `""` |
| `aiAgent.apiKeys.openaiApiKey` | OpenAI API key (use secret in prod) | `""` |
| `aiAgent.kubernetes.enabled` | Enable K8s API access | `true` |
| `aiAgent.kubernetes.namespaces` | Namespaces to monitor | `[]` (all) |
| `aiAgent.kubernetes.secretsAccess` | Enable secrets access | `false` |
| `aiAgent.kubernetes.execEnabled` | Enable pod exec | `false` |
| `aiAgent.autoscaling.enabled` | Enable HPA | `false` |
| `aiAgent.autoscaling.minReplicas` | Minimum replicas | `1` |
| `aiAgent.autoscaling.maxReplicas` | Maximum replicas | `5` |

### Dashboard Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `dashboard.enabled` | Enable the dashboard | `true` |
| `dashboard.image.repository` | Dashboard image repository | `ghcr.io/kubeai-ops/dashboard` |
| `dashboard.image.tag` | Dashboard image tag | `""` (uses appVersion) |
| `dashboard.replicaCount` | Number of dashboard replicas | `2` |
| `dashboard.resources.limits.cpu` | CPU limit | `500m` |
| `dashboard.resources.limits.memory` | Memory limit | `512Mi` |
| `dashboard.config.refreshInterval` | Refresh interval in seconds | `30` |
| `dashboard.config.darkMode` | Enable dark mode by default | `true` |
| `dashboard.service.type` | Service type | `ClusterIP` |
| `dashboard.service.port` | Service port | `3000` |

### PostgreSQL Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `postgresql.enabled` | Enable bundled PostgreSQL | `true` |
| `postgresql.auth.database` | Database name | `kubeai_ops` |
| `postgresql.auth.username` | Database username | `kubeai_ops` |
| `postgresql.auth.existingSecret` | Existing secret for password | `""` |
| `postgresql.primary.persistence.enabled` | Enable persistence | `true` |
| `postgresql.primary.persistence.size` | PVC size | `10Gi` |
| `postgresql.external.host` | External PostgreSQL host | `""` |
| `postgresql.external.port` | External PostgreSQL port | `5432` |
| `postgresql.external.sslMode` | SSL mode for external DB | `require` |

### Prometheus Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `prometheus.enabled` | Enable Prometheus integration | `true` |
| `prometheus.existing.enabled` | Use existing Prometheus | `false` |
| `prometheus.existing.url` | URL of existing Prometheus | `""` |
| `prometheus.alerts.enabled` | Enable alert processing | `true` |
| `prometheus.alerts.severities` | Severities to process | `[critical, warning]` |
| `prometheus.serviceMonitor.enabled` | Create ServiceMonitor | `true` |

### Slack Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `slack.enabled` | Enable Slack notifications | `false` |
| `slack.webhook.url` | Slack webhook URL | `""` |
| `slack.webhook.existingSecret` | Existing secret for webhook | `""` |
| `slack.config.channel` | Default Slack channel | `#incidents` |
| `slack.config.notifySeverities` | Severities to notify | `[critical, warning]` |
| `slack.config.includeAnalysis` | Include AI analysis | `true` |

### PagerDuty Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `pagerduty.enabled` | Enable PagerDuty integration | `false` |
| `pagerduty.config.routingKey` | PagerDuty routing key | `""` |
| `pagerduty.config.existingSecret` | Existing secret for key | `""` |

### Ingress Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `ingress.enabled` | Enable ingress | `false` |
| `ingress.className` | Ingress class name | `nginx` |
| `ingress.annotations` | Ingress annotations | `{}` |
| `ingress.hosts` | Ingress hosts configuration | See values.yaml |
| `ingress.tls` | TLS configuration | `[]` |

### Security Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `serviceAccount.create` | Create service account | `true` |
| `serviceAccount.name` | Service account name | `""` |
| `rbac.create` | Create RBAC resources | `true` |
| `rbac.clusterWide` | Create cluster-wide RBAC | `true` |
| `networkPolicy.enabled` | Enable network policies | `false` |
| `podDisruptionBudget.enabled` | Enable PDB | `true` |
| `podDisruptionBudget.minAvailable` | Minimum available pods | `1` |

## Examples

### Minimal Installation

```yaml
# minimal-values.yaml
aiAgent:
  apiKeys:
    openaiApiKey: "sk-..."

postgresql:
  enabled: true

ingress:
  enabled: false
```

### Production with External Services

```yaml
# production-values.yaml
aiAgent:
  replicaCount: 2
  apiKeys:
    existingSecret: kubeai-ops-secrets
  autoscaling:
    enabled: true
    minReplicas: 2
    maxReplicas: 5
  resources:
    limits:
      cpu: "4"
      memory: 8Gi
    requests:
      cpu: "1"
      memory: 2Gi

dashboard:
  replicaCount: 3
  autoscaling:
    enabled: true
    minReplicas: 2
    maxReplicas: 10

postgresql:
  enabled: false
  external:
    host: prod-postgres.example.com
    existingSecret: postgres-credentials
    sslMode: verify-full

prometheus:
  existing:
    enabled: true
    url: http://prometheus.monitoring.svc:9090

slack:
  enabled: true
  webhook:
    existingSecret: slack-webhook

pagerduty:
  enabled: true
  config:
    existingSecret: pagerduty-routing-key

ingress:
  enabled: true
  className: nginx
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
    nginx.ingress.kubernetes.io/ssl-redirect: "true"
  hosts:
    - host: kubeai-ops.example.com
      paths:
        - path: /
          pathType: Prefix
          backend: dashboard
        - path: /api
          pathType: Prefix
          backend: api
  tls:
    - secretName: kubeai-ops-tls
      hosts:
        - kubeai-ops.example.com

podDisruptionBudget:
  enabled: true
  minAvailable: 2
```

### Using Anthropic Claude

```yaml
# anthropic-values.yaml
aiAgent:
  config:
    provider: anthropic
    model: claude-3-opus-20240229
  apiKeys:
    anthropicApiKey: "sk-ant-..."
```

## Upgrading

### From 0.x to 1.x

```bash
# Backup your data
kubectl exec -n kubeai-ops kubeai-ops-postgresql-0 -- pg_dump -U kubeai_ops kubeai_ops > backup.sql

# Upgrade
helm upgrade kubeai-ops sharankumarreddyk/kubeai-ops -n kubeai-ops -f values.yaml
```

## Uninstallation

```bash
# Uninstall the release
helm uninstall kubeai-ops -n kubeai-ops

# Delete PVCs (optional - this deletes all data!)
kubectl delete pvc -n kubeai-ops -l app.kubernetes.io/instance=kubeai-ops

# Delete namespace (optional)
kubectl delete namespace kubeai-ops
```

## Troubleshooting

### AI Agent Not Starting

1. Check if API keys are configured:
   ```bash
   kubectl get secret -n kubeai-ops kubeai-ops-api-keys -o yaml
   ```

2. Check pod logs:
   ```bash
   kubectl logs -n kubeai-ops -l app.kubernetes.io/component=ai-agent
   ```

### Database Connection Issues

1. Check PostgreSQL pod status:
   ```bash
   kubectl get pods -n kubeai-ops -l app.kubernetes.io/component=primary
   ```

2. Test connection:
   ```bash
   kubectl exec -it -n kubeai-ops kubeai-ops-ai-agent-xxx -- nc -zv kubeai-ops-postgresql 5432
   ```

### Prometheus Integration Not Working

1. Verify Prometheus URL:
   ```bash
   kubectl exec -it -n kubeai-ops kubeai-ops-ai-agent-xxx -- curl -s http://prometheus-server:80/api/v1/status/config
   ```

## Contributing

Contributions are welcome! Please read our [Contributing Guide](https://github.com/example/kubeai-ops/blob/main/CONTRIBUTING.md) for details.

## License

Apache License 2.0 - see [LICENSE](https://github.com/example/kubeai-ops/blob/main/LICENSE) for details.
