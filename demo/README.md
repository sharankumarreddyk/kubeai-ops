# GitOps Platform Demo

Interactive demonstration of the AI Incident Agent's end-to-end incident response capabilities.

## Quick Start

```bash
# 1. Start the platform (if not already running)
cd ../ai-incident-agent
docker compose up -d

# 2. Run the interactive demo
cd ../demo
./run-demo.sh
```

## Demo Scripts

### run-demo.sh

The main demo script that walks through a complete incident lifecycle:

1. **Platform Check** - Verifies all services are running
2. **Scenario Introduction** - Explains what will happen
3. **Alert Injection** - Sends a simulated alert to the AI agent
4. **Alert Processing** - Shows the agent receiving and deduplicating alerts
5. **AI Analysis** - Demonstrates root cause analysis and log correlation
6. **Remediation** - Shows automated fix execution
7. **Notification** - Displays the Slack notification

**Usage:**

```bash
# Interactive mode (default) - pauses between steps
./run-demo.sh

# Fast mode for CI/CD or recordings
./run-demo.sh --fast

# Choose a specific scenario
./run-demo.sh --scenario memory-leak

# Custom agent URL
./run-demo.sh --url http://agent.example.com:8000

# With Kubernetes backend
./run-demo.sh --kubernetes --namespace production
```

### simulate-alert.sh

Standalone script to send fake AlertManager webhooks:

```bash
# Send default high-error-rate alert
./simulate-alert.sh

# Specific scenario
./simulate-alert.sh --scenario crash-loop

# Preview without sending
./simulate-alert.sh --dry-run --verbose

# Custom JSON payload
./simulate-alert.sh --custom my-alert.json
```

## Available Scenarios

### 1. High Error Rate (`high-error-rate`)

Simulates a sudden spike in HTTP 5xx errors on the order-service.

**What happens:**
- AlertManager sends `HighErrorRate` alert (45% error rate)
- AI correlates with database connection pool exhaustion
- Suggests deployment rollback
- Auto-executes rollback (or requests approval)

**Root cause:** Database connection pool exhausted after v2.3.1 deployment

### 2. Memory Leak (`memory-leak`)

Simulates memory pressure and OOMKills on the api-gateway.

**What happens:**
- AlertManager sends `ContainerMemoryPressure` alert (95% usage)
- Multiple `PodOOMKilled` alerts for correlation
- AI identifies buffer leak pattern
- Restarts deployment and suggests rollback

**Root cause:** Request handler not releasing buffers after v1.5.2

### 3. Crash Loop (`crash-loop`)

Simulates CrashLoopBackOff on the notification-service.

**What happens:**
- AlertManager sends `KubePodCrashLooping` alert
- AI analyzes pod events and container logs
- Identifies missing environment variable
- Rolls back ConfigMap to previous version

**Root cause:** SMTP_HOST removed from ConfigMap

### 4. High Latency (`high-latency`)

Simulates slow response times due to database issues.

**What happens:**
- AlertManager sends `HighRequestLatency` alert (P99: 4.2s)
- Correlated with `DatabaseSlowQueries` alert
- AI traces request and identifies missing index
- Requests DBA approval for index creation

**Root cause:** Missing index on order_items.order_id

## Demo Modes

### Interactive Mode (Default)

Best for live presentations:
- Pauses between each step
- Colorful output with ASCII art
- Step-by-step explanations
- Press Enter to continue

### Fast Mode

Best for CI/CD pipelines or recordings:
- No pauses or user interaction
- Quick execution through all steps
- Still shows all output
- Good for automated testing

```bash
./run-demo.sh --fast
```

## Platform Requirements

### Docker Compose Mode (Default)

The demo works with the Docker Compose development environment:

```bash
cd ../ai-incident-agent
docker compose up -d

# Verify services
docker compose ps
```

Required services:
- `ai-incident-agent` - The main agent (port 8000)
- `postgres` - Database for incidents
- `redis` - Caching
- `prometheus` - Metrics (optional for demo)

### Kubernetes Mode

For running against a real Kubernetes cluster:

```bash
./run-demo.sh --kubernetes --namespace production
```

Requirements:
- kubectl configured with cluster access
- AI agent deployed in the cluster
- Optional: chaos-mesh for actual fault injection

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `AGENT_URL` | `http://localhost:8000` | AI agent endpoint |
| `SLACK_MOCK` | `true` | Use mock Slack notifications |
| `SLACK_WEBHOOK_URL` | (none) | Real Slack webhook for notifications |
| `KUBERNETES_MODE` | `false` | Enable Kubernetes backend |
| `NAMESPACE` | `default` | Target Kubernetes namespace |

## Customizing Scenarios

### Adding New Scenarios

1. Create a new file in `scenarios/`:

```bash
cat > scenarios/my-scenario.sh << 'EOF'
#!/bin/bash
SCENARIO_NAME="my-scenario"
SCENARIO_DESCRIPTION="My custom scenario"
SCENARIO_SEVERITY="warning"
SCENARIO_SERVICE="my-service"
SCENARIO_NAMESPACE="production"

# Functions used by the demo
generate_mock_logs() { ... }
generate_mock_metrics() { ... }
EOF
```

2. Add the payload generator to `simulate-alert.sh`:

```bash
generate_my_scenario_payload() {
    # Return JSON AlertManager payload
}
```

3. Add analysis output to `run-demo.sh` in `show_ai_analysis()`:

```bash
my-scenario)
    simulate_output "..."
    ;;
```

### Custom Alert Payloads

You can send any AlertManager-compatible JSON:

```bash
./simulate-alert.sh --custom my-custom-alert.json
```

Example custom payload:

```json
{
  "receiver": "ai-incident-agent",
  "status": "firing",
  "alerts": [
    {
      "status": "firing",
      "labels": {
        "alertname": "CustomAlert",
        "severity": "warning",
        "service": "my-service"
      },
      "annotations": {
        "summary": "Custom alert description"
      },
      "startsAt": "2024-01-15T14:30:00.000Z",
      "fingerprint": "abc123"
    }
  ],
  "groupLabels": {"alertname": "CustomAlert"},
  "commonLabels": {"alertname": "CustomAlert"},
  "externalURL": "http://alertmanager.local"
}
```

## API Endpoints Demonstrated

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/webhook/alertmanager` | POST | Receive AlertManager alerts |
| `/health` | GET | Health check with component status |
| `/ready` | GET | Readiness probe |
| `/stats` | GET | Agent statistics |
| `/incidents` | GET | List all incidents |
| `/incidents/{id}` | GET | Get incident details |

## Troubleshooting

### Agent not responding

```bash
# Check if agent is running
curl http://localhost:8000/health

# View agent logs
docker logs ai-incident-agent

# Restart the agent
docker compose restart ai-agent
```

### Alert not creating incident

```bash
# Check agent stats
curl http://localhost:8000/stats | jq

# View verbose output
./simulate-alert.sh --verbose

# Check for deduplication (alerts within 5 min are deduplicated)
```

### Demo shows "not healthy"

```bash
# Start all services
cd ../ai-incident-agent
docker compose up -d

# Wait for services to be ready
docker compose ps
```

## Recording the Demo

For recording a video demonstration:

```bash
# Use fast mode with timing
time ./run-demo.sh --fast 2>&1 | tee demo-output.txt

# Or use asciinema
asciinema rec demo.cast
./run-demo.sh
# Ctrl+D to stop

# Play back
asciinema play demo.cast
```

## Integration with CI/CD

Example GitHub Actions workflow:

```yaml
demo-test:
  runs-on: ubuntu-latest
  steps:
    - uses: actions/checkout@v4

    - name: Start platform
      run: |
        cd ai-incident-agent
        docker compose up -d
        sleep 30

    - name: Run demo
      run: |
        cd demo
        ./run-demo.sh --fast

    - name: Cleanup
      if: always()
      run: docker compose down
```

## License

Part of the GitOps Platform project. See the main [LICENSE](../LICENSE) for details.
