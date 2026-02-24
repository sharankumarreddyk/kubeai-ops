# KubeAI-Ops CLI

Command-line interface for KubeAI-Ops AI incident agent. Provides powerful tools for monitoring Kubernetes services, AI-powered diagnosis, incident management, and runbook automation.

## Features

- **Service Status**: Real-time monitoring of Kubernetes services
- **AI Diagnosis**: AI-powered root cause analysis using Claude, OpenAI, or Ollama
- **Incident Management**: List, view, acknowledge, and resolve incidents
- **Runbook Automation**: Execute and manage operational runbooks
- **Interactive Shell**: REPL-style interface with command history
- **Multiple Profiles**: Manage connections to multiple environments
- **JSON Output**: Machine-readable output for scripting

## Installation

### From PyPI (recommended)

```bash
pip install kubeai-ops-cli
```

### From source

```bash
git clone https://github.com/sharankumarreddyk/kubeai-ops-cli.git
cd kubeai-ops-cli
pip install -e .
```

### Shell Completion

Enable shell completion for better experience:

```bash
# Bash
kubeai completion bash >> ~/.bashrc

# Zsh
kubeai completion zsh >> ~/.zshrc

# Fish
kubeai completion fish > ~/.config/fish/completions/kubeai.fish
```

## Quick Start

```bash
# Initialize configuration
kubeai config init

# Set API URL
kubeai config set api-url http://kubeai-api:8080

# Check API health
kubeai health

# View service status
kubeai status

# Start interactive shell
kubeai shell
```

## Commands

### Status

View cluster and service health status.

```bash
# Show all services
kubeai status

# Filter by namespace
kubeai status -n production

# Watch mode (refresh every 5s)
kubeai status -w

# Specific service
kubeai status -s order-service

# JSON output
kubeai status -o json

# Quick summary
kubeai status summary
```

### Diagnose

AI-powered service diagnosis to identify issues, root causes, and recommendations.

```bash
# Quick diagnosis
kubeai diagnose order-service

# Deep analysis (includes logs, metrics, traces)
kubeai diagnose order-service --deep

# With namespace
kubeai diagnose order-service -n production

# Custom timeout for deep analysis
kubeai diagnose order-service --deep -t 120
```

### Incidents

Incident management and tracking.

```bash
# List all incidents
kubeai incidents list

# Filter by status
kubeai incidents list --status open
kubeai incidents list --status investigating

# Filter by priority
kubeai incidents list -P P1

# Filter by service
kubeai incidents list --service order-service

# Get incident details
kubeai incidents get INC-042

# Get incident with timeline
kubeai incidents get INC-042 --timeline

# Resolve an incident
kubeai incidents resolve INC-042 --note "Fixed by scaling replicas"

# Add a note to an incident
kubeai incidents note INC-042 "Investigating database connection issues"

# Watch incidents in real-time
kubeai incidents watch
kubeai incidents watch INC-042
```

### Runbooks

Manage and execute automated runbooks.

```bash
# List available runbooks
kubeai runbooks list

# Filter by service
kubeai runbooks list --service order-service

# Get runbook details
kubeai runbooks get memory-leak-playbook

# Execute a runbook
kubeai runbooks run memory-leak-playbook --service order-service

# Dry run (simulation)
kubeai runbooks run pod-restart-playbook -s api-gateway --dry-run

# Skip confirmation
kubeai runbooks run scale-up-playbook -s order-service -f

# Check execution status
kubeai runbooks status exec-abc123
```

### Config

Manage CLI configuration and profiles.

```bash
# Show current configuration
kubeai config show

# Show all profiles
kubeai config show --all

# Set a configuration value
kubeai config set api-url http://kubeai-api:8080
kubeai config set api-key your-api-key
kubeai config set timeout 60

# Set value for a specific profile
kubeai config set api-url https://kubeai.prod.internal --profile production

# Unset a value
kubeai config unset api-key

# List profiles
kubeai config profiles

# Create a new profile
kubeai config create-profile production --api-url https://kubeai.prod.internal
kubeai config create-profile staging --copy-from production

# Delete a profile
kubeai config delete-profile staging

# Show config file path
kubeai config path

# Initialize configuration
kubeai config init
```

### Shell

Interactive shell with command history and auto-completion.

```bash
# Start interactive shell
kubeai shell

# With specific profile
kubeai shell --profile production
```

In the interactive shell:

```
kubeai> status
kubeai> diagnose order-service --deep
kubeai> incidents list --status open
kubeai> runbooks list
kubeai> health
kubeai> clear
kubeai> help
kubeai> exit
```

### Health

Check KubeAI API health.

```bash
kubeai health
```

## Configuration

Configuration is stored in `~/.config/kubeai/config.toml` (or `$XDG_CONFIG_HOME/kubeai/config.toml`).

### Configuration Options

| Option | Description | Default |
|--------|-------------|---------|
| `api-url` | KubeAI API server URL | `http://localhost:8080` |
| `api-key` | API authentication key | - |
| `timeout` | Request timeout in seconds | `30.0` |
| `output-format` | Default output format (`table`/`json`) | `table` |
| `namespace` | Default Kubernetes namespace | - |

### Environment Variables

| Variable | Description |
|----------|-------------|
| `KUBEAI_PROFILE` | Active configuration profile |
| `KUBEAI_CONFIG_DIR` | Configuration directory path |
| `KUBEAI_API_URL` | Override API URL |
| `KUBEAI_API_KEY` | Override API key |

### Configuration Profiles

Use profiles for different environments:

```bash
# Create profiles
kubeai config create-profile dev --api-url http://localhost:8080
kubeai config create-profile staging --api-url https://kubeai.staging.internal
kubeai config create-profile production --api-url https://kubeai.prod.internal

# Use a profile
export KUBEAI_PROFILE=production
kubeai status

# Or use --profile flag
kubeai status --profile production
```

## Output Formats

All commands support multiple output formats:

```bash
# Table format (default) - human-readable
kubeai incidents list

# JSON format - for scripting
kubeai incidents list -o json

# Pipe to jq for processing
kubeai incidents list -o json | jq '.[] | select(.priority == "P1")'
```

## Examples

### Incident Response Workflow

```bash
# 1. Check service status
kubeai status -n production

# 2. List open incidents
kubeai incidents list --status open

# 3. Get incident details
kubeai incidents get INC-042 --timeline

# 4. Run AI diagnosis
kubeai diagnose order-service --deep

# 5. Execute a runbook if needed
kubeai runbooks run memory-leak-playbook --service order-service

# 6. Add a note about the investigation
kubeai incidents note INC-042 "Root cause identified: memory leak in cache layer"

# 7. Resolve the incident
kubeai incidents resolve INC-042 --note "Fixed by restarting pods and increasing memory limit"
```

### Monitoring with Watch Mode

```bash
# Watch all services
kubeai status -w

# Watch specific incident
kubeai incidents watch INC-042

# Watch all open incidents
kubeai incidents watch --status open
```

### Scripting with JSON Output

```bash
# Get critical services
kubeai status -o json | jq '.services[] | select(.status == "critical")'

# Get P1 incidents count
kubeai incidents list -P P1 -o json | jq 'length'

# Export incidents to file
kubeai incidents list -o json > incidents.json
```

## Development

### Setup Development Environment

```bash
# Clone the repository
git clone https://github.com/sharankumarreddyk/kubeai-ops-cli.git
cd kubeai-ops-cli

# Create virtual environment
python -m venv .venv
source .venv/bin/activate

# Install with development dependencies
pip install -e ".[dev]"
```

### Running Tests

```bash
pytest
pytest --cov=kubeai
```

### Code Quality

```bash
# Linting
ruff check .

# Type checking
mypy kubeai

# Formatting
ruff format .
```

## License

MIT License - see LICENSE file for details.
