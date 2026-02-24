# Contributing to KubeAI-Ops

Thank you for your interest in contributing! This document provides guidelines for contributing to the project.

## Getting Started

1. Fork the repository
2. Clone your fork: `git clone https://github.com/sharankumarreddyk/kubeai-ops.git`
3. Set up local environment: `./local-dev/setup.sh`
4. Create a branch: `git checkout -b feature/your-feature`

## Development Workflow

### Running Tests

```bash
# AI Agent tests
cd ai-incident-agent && pytest -v

# API Gateway tests
cd services/api-gateway && pytest -v

# Dashboard tests
cd incident-dashboard && npm test

# Kubernetes manifest validation
kubectl kustomize kubernetes/overlays/local | kubeconform -strict
```

### Code Style

- **Python**: Follow PEP 8, use `black` for formatting, `ruff` for linting
- **TypeScript**: Use Prettier and ESLint
- **Terraform**: Use `terraform fmt`
- **YAML**: 2-space indentation

### Commit Messages

Use conventional commits:
- `feat:` New feature
- `fix:` Bug fix
- `docs:` Documentation
- `refactor:` Code refactoring
- `test:` Adding tests
- `chore:` Maintenance

Example: `feat: add PagerDuty notification integration`

## Pull Request Process

1. Update documentation if needed
2. Add tests for new functionality
3. Ensure all tests pass
4. Update CHANGELOG.md
5. Request review from maintainers

## Areas for Contribution

- **Notification integrations**: Teams, Discord, OpsGenie
- **Remediation actions**: Custom action plugins
- **Language guides**: Integration docs for Ruby, PHP, etc.
- **Dashboards**: Additional Grafana dashboards
- **Documentation**: Tutorials, examples, translations

## Questions?

Open a GitHub Discussion or reach out to maintainers.

## Code of Conduct

Please read and follow our [Code of Conduct](CODE_OF_CONDUCT.md).
