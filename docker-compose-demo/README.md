# KubeAI-Ops Docker Compose Demo

Try the complete KubeAI-Ops observability and AI incident response stack **without Kubernetes**.

This demo showcases all features from Sprints 1-6:

| Feature | Sprint | Description |
|---------|--------|-------------|
| **ChatOps Integration** | Sprint 1 | Slack, Discord, Teams notifications |
| **Privacy & Anonymization** | Sprint 2 | PII detection and data anonymization |
| **External Integrations** | Sprint 3 | PagerDuty, OpsGenie, Jira, GitHub |
| **AI Analysis** | Sprint 4-5 | Multi-backend AI (Claude, OpenAI, Ollama) |
| **Learning System** | Sprint 6 | Pattern learning and feedback collection |
| **Authentication** | Sprint 6 | API authentication (disabled for demo) |

## Components

| Component | Description | Port |
|-----------|-------------|------|
| **Prometheus** | Metrics collection and alerting | 9090 |
| **AlertManager** | Alert routing to AI agent and integrations | 9093 |
| **Grafana** | Visualization dashboards | 3002 |
| **Loki + Promtail** | Log aggregation | 3100 |
| **AI Incident Agent** | Automated incident detection and response | 8085 |
| **Incident Dashboard** | Web UI for viewing incidents | 3001 |
| **Sample App** | Demo app with controllable failures | 8000 |
| **PostgreSQL** | Database for incident storage | 5432 |

## Quick Start

```bash
# 1. Clone and enter the directory
cd docker-compose-demo

# 2. Copy environment file (optional - defaults work for demo)
cp .env.example .env

# 3. Start all services
docker-compose up -d

# 4. Wait for services to be healthy (~30 seconds)
docker-compose ps

# 5. Open the dashboards
#    - Incident Dashboard: http://localhost:3001
#    - Grafana: http://localhost:3002 (admin/admin)
#    - Prometheus: http://localhost:9090
```

That's it! No Kubernetes required.

## Service URLs

| Service | URL | Credentials |
|---------|-----|-------------|
| **Incident Dashboard** | http://localhost:3001 | - |
| **Grafana** | http://localhost:3002 | admin / admin |
| **Prometheus** | http://localhost:9090 | - |
| **AlertManager** | http://localhost:9093 | - |
| **AI Agent API** | http://localhost:8085 | - |
| **Sample App** | http://localhost:8000 | - |
| **Loki** | http://localhost:3100 | - |
| **PostgreSQL** | localhost:5432 | kubeai / kubeai_password |

## Demo Scenarios

Use the interactive demo script to trigger various incident scenarios:

```bash
# Interactive menu
./demo-scenarios.sh

# Or run specific scenarios directly
./demo-scenarios.sh memory-leak    # Memory leak detection
./demo-scenarios.sh high-errors    # High error rate (500 errors)
./demo-scenarios.sh latency-spike  # Slow response times
./demo-scenarios.sh service-down   # Service unavailability
./demo-scenarios.sh all            # Run all scenarios
./demo-scenarios.sh cleanup        # Reset all failure modes
```

### Manual Incident Triggers

#### 1. High Error Rate

```bash
# Enable error mode (50% failure rate)
curl http://localhost:8000/crash

# Custom failure rate (e.g., 80%)
curl "http://localhost:8000/crash?rate=0.8"

# Generate traffic to trigger errors
for i in {1..50}; do curl -s http://localhost:8000/ > /dev/null; done

# Disable error mode
curl -X DELETE http://localhost:8000/crash
```

**Expected alerts:** `HighErrorRate` (when >10% errors)

#### 2. Memory Leak

```bash
# Start memory leak (1 MB/second)
curl http://localhost:8000/leak

# Custom leak rate (5 MB/second)
curl "http://localhost:8000/leak?rate=5"

# Check status
curl http://localhost:8000/status

# Stop memory leak
curl -X DELETE http://localhost:8000/leak
```

**Expected alerts:** `HighMemoryUsage`, `MemoryLeakDetected`

#### 3. Latency Spike

```bash
# Slow response (5 seconds)
curl http://localhost:8000/slow

# Custom delay (10 seconds)
curl "http://localhost:8000/slow?delay=10"
```

**Expected alerts:** `HighLatency` (when P95 > 1 second)

#### 4. Service Down

```bash
# Stop the sample app
docker-compose stop sample-app

# Restart it
docker-compose start sample-app
```

**Expected alerts:** `ServiceDown`

## Configuration

### Environment Variables

Copy `.env.example` to `.env` and configure as needed:

```bash
cp .env.example .env
```

Key configuration categories:

| Category | Variables | Description |
|----------|-----------|-------------|
| **AI Engine** | `AI_ENGINE_BACKEND`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | AI backend configuration |
| **ChatOps** | `SLACK_*`, `DISCORD_*`, `TEAMS_*` | Chat platform integration |
| **Integrations** | `PAGERDUTY_*`, `OPSGENIE_*`, `JIRA_*`, `GITHUB_*` | External service integration |
| **Privacy** | `ANONYMIZATION_ENABLED`, `PII_DETECTION_ENABLED` | Data privacy settings |
| **Learning** | `LEARNING_ENABLED`, `FEEDBACK_COLLECTION_ENABLED` | AI learning system |
| **Auth** | `INCIDENT_AGENT_AUTH_ENABLED`, `JWT_SECRET_KEY` | API authentication |

### Enabling AI Backends

#### Claude (Anthropic)

```bash
# In .env file
AI_ENGINE_BACKEND=claude
ANTHROPIC_API_KEY=sk-ant-...
```

#### OpenAI

```bash
# In .env file
AI_ENGINE_BACKEND=openai
OPENAI_API_KEY=sk-...
```

#### Ollama (Local LLM)

1. Enable Ollama in `docker-compose.override.yml`:
   ```yaml
   # Uncomment the ollama service section
   ```

2. Configure environment:
   ```bash
   AI_ENGINE_BACKEND=ollama
   OLLAMA_URL=http://ollama:11434
   ```

3. Start with override:
   ```bash
   docker-compose -f docker-compose.yml -f docker-compose.override.yml up -d
   ```

### Enabling Integrations

#### Slack (Sprint 1 - ChatOps)

1. Create a Slack app at https://api.slack.com/apps
2. Enable Incoming Webhooks
3. Install to workspace and get webhook URL
4. Configure in `.env`:
   ```bash
   SLACK_BOT_TOKEN=xoxb-your-bot-token
   SLACK_SIGNING_SECRET=your-signing-secret
   SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...
   ```

5. Optionally enable in AlertManager (`alertmanager/alertmanager.yml`):
   - Uncomment the `slack-critical` receiver
   - Update the route to use it

#### PagerDuty (Sprint 3 - Integrations)

1. Create a PagerDuty service
2. Add Events API v2 integration
3. Configure in `.env`:
   ```bash
   PAGERDUTY_API_KEY=your-api-key
   PAGERDUTY_ROUTING_KEY=your-routing-key
   ```

4. Enable in AlertManager for critical alerts (see `alertmanager/alertmanager.yml`)

#### Jira (Sprint 3 - Integrations)

1. Create API token at https://id.atlassian.com/manage-profile/security/api-tokens
2. Configure in `.env`:
   ```bash
   JIRA_URL=https://your-company.atlassian.net
   JIRA_EMAIL=your-email@company.com
   JIRA_API_TOKEN=your-api-token
   JIRA_PROJECT_KEY=OPS
   ```

The AI agent will automatically create Jira tickets for incidents.

### Optional Services

Enable optional services using `docker-compose.override.yml`:

```bash
# Start with optional services
docker-compose -f docker-compose.yml -f docker-compose.override.yml up -d
```

Available optional services:

| Service | Purpose | Configuration |
|---------|---------|---------------|
| **Ollama** | Local LLM for AI analysis | `AI_ENGINE_BACKEND=ollama` |
| **Redis** | Caching for improved performance | `REDIS_URL=redis://redis:6379` |
| **Jaeger** | Distributed tracing | `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4317` |

## Grafana Dashboards

Two dashboards are pre-configured:

### Sample App Dashboard
- **URL:** http://localhost:3002/d/sample-app
- **Metrics:** Request rate, error rate, latency, memory usage
- **Logs:** Live application logs from Loki

### AI Agent Metrics Dashboard
- **URL:** http://localhost:3002/d/ai-agent-metrics
- **Metrics:**
  - AI analysis duration and confidence scores
  - Incident counts and MTTR
  - Auto-resolution rate
  - Cost savings estimation
  - Learning system metrics (patterns, feedback)

## Architecture

```
                                    +----------------+
                                    |   Grafana      |
                                    |  (Dashboards)  |
                                    +-------+--------+
                                            |
                +---------------------------+---------------------------+
                |                           |                           |
        +-------v--------+         +--------v-------+          +--------v-------+
        |   Prometheus   |         |     Loki       |          |  AlertManager  |
        |   (Metrics)    |         |    (Logs)      |          |   (Routing)    |
        +-------+--------+         +--------+-------+          +--------+-------+
                |                           ^                           |
                | scrape                    | push                      | webhook
                |                           |                           |
        +-------v--------+         +--------+-------+          +--------v-------+
        |   Sample App   +-------->+   Promtail     |          |   AI Agent     |
        |   (Demo App)   |  logs   | (Log Shipper)  |          | (Analysis)     |
        +----------------+         +----------------+          +--------+-------+
                                                                        |
                                                               +--------v-------+
                                                               |   Dashboard    |
                                                               |   (SvelteKit)  |
                                                               +--------+-------+
                                                                        |
                                   +-----------------+         +--------v-------+
                                   | External        |<------->|   PostgreSQL   |
                                   | Integrations    |         |   (Storage)    |
                                   | (Slack, PD, ..) |         +----------------+
                                   +-----------------+

Sprint Features:
  [1] ChatOps: Slack, Discord, Teams notifications
  [2] Privacy: PII anonymization in logs/alerts
  [3] Integrations: PagerDuty, OpsGenie, Jira, GitHub
  [4-5] AI: Multi-backend analysis (Claude, OpenAI, Ollama)
  [6] Learning: Pattern learning, feedback collection
```

## Viewing Incident Responses

### AI Agent API

```bash
# List all incidents
curl http://localhost:8085/incidents | jq

# Get specific incident details
curl http://localhost:8085/incidents/<incident-id> | jq

# Get agent statistics
curl http://localhost:8085/stats | jq

# Get AI analysis for an incident
curl http://localhost:8085/incidents/<incident-id>/analysis | jq
```

### Incident Dashboard

Open http://localhost:3001 to see:
- List of active and resolved incidents
- Incident details with AI analysis
- Root cause analysis and recommendations
- Timeline of events
- Feedback submission (if enabled)

### Prometheus Alerts

Check active alerts: http://localhost:9090/alerts

### AlertManager

View alert groups: http://localhost:9093

## Complete Demo Walkthrough

```bash
# 1. Start everything
docker-compose up -d

# 2. Wait for services to be healthy (~30 seconds)
docker-compose ps

# 3. Open dashboards in your browser
#    - Incident Dashboard: http://localhost:3001
#    - Grafana: http://localhost:3002 (admin/admin)
#    - Prometheus: http://localhost:9090

# 4. Run the interactive demo
./demo-scenarios.sh

# 5. Select "High Error Rate" scenario and follow prompts

# 6. Watch the incident flow:
#    a. Prometheus detects high error rate
#    b. Alert fires and routes to AlertManager
#    c. AlertManager sends webhook to AI Agent
#    d. AI Agent analyzes metrics and logs
#    e. AI Agent creates incident with analysis
#    f. View incident in dashboard

# 7. Try other scenarios from the menu

# 8. Clean up when done
./demo-scenarios.sh cleanup
docker-compose down -v
```

## Troubleshooting

### Services not starting

```bash
# Check container status
docker-compose ps

# View logs for a specific service
docker-compose logs prometheus
docker-compose logs ai-agent
docker-compose logs dashboard

# Check resource usage
docker stats
```

### Alerts not firing

1. Check Prometheus targets: http://localhost:9090/targets
2. Verify sample-app is healthy: `curl http://localhost:8000/health`
3. Check alert rules: http://localhost:9090/alerts
4. Verify AlertManager is receiving alerts: http://localhost:9093

### AI Agent not receiving alerts

```bash
# Check AlertManager webhook config
docker-compose exec alertmanager cat /etc/alertmanager/alertmanager.yml

# Check AI agent health
curl http://localhost:8085/health

# View AI agent logs
docker-compose logs -f ai-agent

# Test webhook manually
curl -X POST http://localhost:8085/webhook/alertmanager \
  -H "Content-Type: application/json" \
  -d '{"alerts": [{"labels": {"alertname": "Test"}}]}'
```

### Grafana not showing data

1. Check datasources: http://localhost:3002/connections/datasources
2. Verify Prometheus: http://localhost:9090
3. Verify Loki: http://localhost:3100/ready
4. Check network connectivity between containers

### Dashboard not loading

```bash
# Check dashboard container
docker-compose logs dashboard

# Verify AI agent API is accessible
curl http://localhost:8085/health

# Check environment variables
docker-compose exec dashboard env | grep PUBLIC_API_URL
```

### Memory issues

```bash
# Check Docker resource limits
docker system df

# Clean up unused resources
docker system prune -f

# Increase Docker memory limit in Docker Desktop settings
```

## Cleanup

```bash
# Stop containers
docker-compose down

# Stop and remove volumes (all data)
docker-compose down -v

# Remove built images
docker-compose down --rmi local

# Complete cleanup including networks
docker-compose down -v --rmi local --remove-orphans
```

## Production Considerations

This demo is for **development and testing only**. For production:

1. **Enable Authentication**
   ```bash
   INCIDENT_AGENT_AUTH_ENABLED=true
   JWT_SECRET_KEY=<strong-random-key>
   ```

2. **Use Strong Passwords**
   - Change Grafana admin password
   - Change PostgreSQL credentials
   - Use secrets management (Vault, etc.)

3. **Configure TLS**
   - Add reverse proxy (nginx, traefik)
   - Enable HTTPS for all services

4. **Set Up Real AI Backend**
   - Configure Claude or OpenAI API keys
   - Or deploy Ollama with GPU support

5. **Enable Integrations**
   - Configure Slack/Teams for notifications
   - Set up PagerDuty for on-call escalation
   - Connect Jira for ticket management

6. **Scale for Production**
   - Use Kubernetes deployment instead
   - Configure horizontal pod autoscaling
   - Set up high availability for databases

## Next Steps

After trying this demo:

1. **Deploy to Kubernetes** - See the main KubeAI-Ops documentation in `/kubernetes`
2. **Enable Real AI** - Add your Anthropic or OpenAI API key
3. **Add Slack Notifications** - Configure ChatOps integration
4. **Create Custom Dashboards** - Import additional Grafana dashboards
5. **Add More Alert Rules** - Customize `prometheus/alert-rules.yml`
6. **Explore the API** - Check `http://localhost:8085/docs` for API documentation
