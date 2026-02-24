# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.0.0] - 2024-01-01

### Added
- AI Incident Agent with Claude integration
- Mock AI engine for testing without API costs
- Prometheus, Grafana, Loki observability stack
- AlertManager webhook integration
- Auto-remediation actions (restart, scale, rollback)
- Slack notification integration
- SvelteKit incident dashboard
- Terraform modules for AWS (VPC, EKS, RDS, S3, IAM)
- Kubernetes manifests with Kustomize overlays
- ArgoCD GitOps setup
- GitHub Actions CI/CD pipelines
- OPA/Gatekeeper policy enforcement
- Local development environment with Kind
- Sample microservices (API Gateway, Order Service, Notification Service)
- Integration guides for Node.js, Python, Go, Java, Rust

### Security
- Network policies with default-deny
- RBAC with least-privilege access
- Pod Security Standards enforcement
- Sealed Secrets for GitOps-friendly secret management
