# KubeAI-Ops Documentation

Welcome to the KubeAI-Ops documentation. This guide will help you get started, understand the architecture, and configure the platform for your needs.

## Quick Links

| Document | Description |
|----------|-------------|
| [Getting Started](getting-started.md) | Setup guide for local and AWS deployment |
| [Architecture](architecture.md) | System architecture and component diagrams |
| [Local Development](local-development.md) | Local development workflow |

## Configuration Guides

| Guide | Description |
|-------|-------------|
| [AI Engines](ai-engines.md) | Configure Claude, OpenAI, Ollama, Bedrock, or Mock engines |
| [Integrations](integrations.md) | Set up ChatOps (Slack, Discord, Teams) and external integrations |
| [Security](security.md) | RBAC, OIDC authentication, API keys, and privacy controls |

## Component Documentation

| Component | Location | Description |
|-----------|----------|-------------|
| AI Agent | [ai-incident-agent/](../ai-incident-agent/) | AI-powered incident response agent |
| Dashboard | [incident-dashboard/](../incident-dashboard/) | SvelteKit web interface |
| CLI | [cli/README.md](../cli/README.md) | Command-line interface |
| Demo | [docker-compose-demo/README.md](../docker-compose-demo/README.md) | Local demo environment |

## Architecture Decisions

All significant architectural decisions are documented as ADRs:

| ADR | Title |
|-----|-------|
| [001](adr/001-choose-eks-over-self-managed.md) | Choose EKS Over Self-Managed Kubernetes |
| [002](adr/002-argocd-over-flux.md) | ArgoCD Over Flux for GitOps |
| [003](adr/003-ai-agent-design.md) | AI Agent Design for Incident Response |
| [004](adr/004-observability-stack-selection.md) | Observability Stack Selection |
| [005](adr/005-microservices-architecture.md) | Microservices Architecture |
| [006](adr/006-security-approach.md) | Security Approach |
| [007](adr/007-multi-ai-engine-support.md) | Multi-AI Engine Support |

See [adr/README.md](adr/README.md) for the full index and ADR template.

## Operational Runbooks

| Runbook | Description |
|---------|-------------|
| [Cluster Upgrade](runbooks/cluster-upgrade.md) | EKS cluster upgrade procedures |
| [Incident Response](runbooks/incident-response.md) | Incident handling procedures |
| [Disaster Recovery](runbooks/disaster-recovery.md) | DR and failover procedures |
| [Scaling Procedures](runbooks/scaling-procedures.md) | Application scaling instructions |
| [Troubleshooting Guide](runbooks/troubleshooting-guide.md) | Common issue diagnosis |
| [Post-Mortem Template](runbooks/post-mortem-template.md) | Post-incident analysis template |

## Quick Start

### Local Demo (No Kubernetes Required)

```bash
cd docker-compose-demo
cp .env.example .env
docker-compose up -d

# Access services
open http://localhost:3001  # Incident Dashboard
open http://localhost:3002  # Grafana (admin/admin)
```

### Local Kubernetes

```bash
cd local-dev
./setup.sh
```

### AWS Deployment

```bash
cd terraform/environments/dev
terragrunt apply
```

## Test Coverage

The platform includes comprehensive tests across all components:

| Component | Tests | Coverage |
|-----------|-------|----------|
| AI Agent | 428 | High |
| Dashboard | 287 | High |
| CLI | 261 | High |
| **Total** | **976** | - |

Run tests:

```bash
# AI Agent
cd ai-incident-agent && pytest

# Dashboard
cd incident-dashboard && npm test

# CLI
cd cli && pytest
```

## Contributing

See [CONTRIBUTING.md](../CONTRIBUTING.md) for contribution guidelines.

## Support

- **GitHub Issues**: Bug reports and feature requests
- **Discussions**: Questions and ideas
