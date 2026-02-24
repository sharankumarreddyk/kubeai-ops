# Integrations Guide

KubeAI-Ops integrates with various external services for notifications, ticketing, and escalation. This guide covers setup and configuration for all supported integrations.

## Overview

| Category | Integrations | Purpose |
|----------|--------------|---------|
| **ChatOps** | Slack, Discord, Teams | Real-time notifications, interactive commands |
| **Escalation** | PagerDuty, Opsgenie | On-call routing, incident escalation |
| **Ticketing** | Jira, GitHub Issues | Automatic ticket creation, tracking |
| **Monitoring** | Datadog | Metrics forwarding, enrichment |

## ChatOps Integrations

### Slack

Full-featured Slack integration with interactive buttons and slash commands.

#### Setup

1. **Create Slack App**
   - Go to [api.slack.com/apps](https://api.slack.com/apps)
   - Click "Create New App" > "From scratch"
   - Name: "KubeAI-Ops", Workspace: Your workspace

2. **Configure Permissions**
   - OAuth & Permissions > Scopes > Bot Token Scopes:
     - `chat:write` - Post messages
     - `chat:write.public` - Post to public channels
     - `commands` - Slash commands
     - `incoming-webhook` - Webhooks

3. **Enable Interactivity**
   - Interactivity & Shortcuts > Enable
   - Request URL: `https://your-kubeai-api/api/v1/chatops/slack/interactive`

4. **Add Slash Commands** (optional)
   - `/kubeai-status` - Get service status
   - `/kubeai-incidents` - List open incidents
   - `/kubeai-diagnose [service]` - Run AI diagnosis

5. **Install to Workspace**
   - Install App > Install to Workspace
   - Copy Bot User OAuth Token

#### Configuration

```yaml
chatops:
  slack:
    enabled: true
    bot_token: "${SLACK_BOT_TOKEN}"
    webhook_url: "${SLACK_WEBHOOK_URL}"  # For incoming webhooks
    signing_secret: "${SLACK_SIGNING_SECRET}"  # For verification
    default_channel: "#incidents"

    # Message formatting
    include_metrics: true
    include_logs: true
    include_remediation_buttons: true

    # Channel routing by severity
    channels:
      critical: "#incidents-critical"
      high: "#incidents"
      medium: "#incidents"
      low: "#incidents-low"
```

#### Environment Variables

```bash
export SLACK_BOT_TOKEN="xoxb-..."
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
export SLACK_SIGNING_SECRET="..."
```

#### Message Features

- **Incident Alerts**: Rich formatted messages with severity, service, and timeline
- **Interactive Buttons**: Acknowledge, Investigate, Resolve directly from Slack
- **Thread Updates**: Timeline events posted as thread replies
- **AI Summary**: Root cause analysis included in message

### Discord

Discord integration via webhooks and bot.

#### Setup

1. **Create Discord Bot**
   - Go to [discord.com/developers/applications](https://discord.com/developers/applications)
   - New Application > Name: "KubeAI-Ops"
   - Bot > Add Bot > Copy Token

2. **Create Webhook**
   - Server Settings > Integrations > Webhooks
   - New Webhook > Copy Webhook URL

3. **Invite Bot**
   - OAuth2 > URL Generator
   - Scopes: `bot`, `applications.commands`
   - Permissions: `Send Messages`, `Embed Links`
   - Use generated URL to invite

#### Configuration

```yaml
chatops:
  discord:
    enabled: true
    bot_token: "${DISCORD_BOT_TOKEN}"
    webhook_url: "${DISCORD_WEBHOOK_URL}"
    guild_id: "${DISCORD_GUILD_ID}"

    # Channel routing
    channels:
      incidents: "1234567890"  # Channel ID
      alerts: "1234567891"
```

#### Environment Variables

```bash
export DISCORD_BOT_TOKEN="..."
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."
export DISCORD_GUILD_ID="..."
```

### Microsoft Teams

Teams integration via incoming webhooks and adaptive cards.

#### Setup

1. **Create Incoming Webhook**
   - Teams > Channel > Connectors
   - Incoming Webhook > Configure
   - Name: "KubeAI-Ops" > Create
   - Copy Webhook URL

2. **For Bot (Optional)**
   - Azure Portal > Bot Services > Create
   - Configure messaging endpoint

#### Configuration

```yaml
chatops:
  teams:
    enabled: true
    webhook_url: "${TEAMS_WEBHOOK_URL}"

    # Adaptive card options
    include_facts: true
    include_actions: true
    accent_color:
      critical: "FF0000"
      high: "FF8C00"
      medium: "FFD700"
      low: "00FF00"
```

#### Environment Variables

```bash
export TEAMS_WEBHOOK_URL="https://outlook.office.com/webhook/..."
```

## Escalation Integrations

### PagerDuty

PagerDuty integration for on-call routing and incident escalation.

#### Setup

1. **Create Integration Key**
   - Services > Select Service > Integrations
   - Add Integration > Events API v2
   - Copy Integration Key

2. **Create API Key** (for updates)
   - Configuration > API Access > Create New API Key
   - Copy API Key

#### Configuration

```yaml
integrations:
  pagerduty:
    enabled: true
    api_key: "${PAGERDUTY_API_KEY}"
    integration_key: "${PAGERDUTY_INTEGRATION_KEY}"
    service_id: "${PAGERDUTY_SERVICE_ID}"

    # Severity mapping
    severity_mapping:
      critical: "critical"
      high: "error"
      medium: "warning"
      low: "info"

    # Auto-resolve when incident is resolved
    auto_resolve: true

    # Include AI analysis in incident
    include_analysis: true
```

#### Environment Variables

```bash
export PAGERDUTY_API_KEY="u+..."
export PAGERDUTY_INTEGRATION_KEY="..."
export PAGERDUTY_SERVICE_ID="..."
```

#### Features

- **Incident Creation**: Auto-create PD incidents for critical issues
- **Severity Mapping**: Map KubeAI severity to PD urgency
- **Auto-Resolve**: Resolve PD incident when KubeAI incident resolves
- **Enrichment**: Include AI analysis, metrics, and logs

### Opsgenie

Opsgenie integration for alert management and on-call.

#### Setup

1. **Create API Integration**
   - Settings > Integrations > Add Integration
   - API > Name: "KubeAI-Ops"
   - Copy API Key

2. **Configure Team**
   - Teams > Select Team
   - Note Team ID for routing

#### Configuration

```yaml
integrations:
  opsgenie:
    enabled: true
    api_key: "${OPSGENIE_API_KEY}"
    region: "us"  # or "eu"

    # Routing
    responders:
      - type: "team"
        id: "${OPSGENIE_TEAM_ID}"

    # Tags
    tags:
      - "kubeai-ops"
      - "auto-generated"

    # Priority mapping
    priority_mapping:
      critical: "P1"
      high: "P2"
      medium: "P3"
      low: "P4"
```

#### Environment Variables

```bash
export OPSGENIE_API_KEY="..."
export OPSGENIE_TEAM_ID="..."
```

## Ticketing Integrations

### Jira

Automatic Jira ticket creation for incidents.

#### Setup

1. **Create API Token**
   - Atlassian Account > Security > API Tokens
   - Create API Token > Copy

2. **Get Project Key**
   - Project Settings > Details
   - Note Project Key (e.g., "OPS")

#### Configuration

```yaml
integrations:
  jira:
    enabled: true
    url: "https://your-org.atlassian.net"
    email: "${JIRA_EMAIL}"
    api_token: "${JIRA_API_TOKEN}"

    project_key: "OPS"
    issue_type: "Incident"  # or "Bug", "Task"

    # Field mapping
    fields:
      summary: "{{ incident.title }}"
      description: |
        *Incident Details*
        - Severity: {{ incident.severity }}
        - Service: {{ incident.service }}
        - Environment: {{ incident.environment }}

        *AI Analysis*
        {{ incident.analysis.root_cause }}

        *Timeline*
        {{ incident.timeline }}
      priority:
        critical: "Highest"
        high: "High"
        medium: "Medium"
        low: "Low"
      labels:
        - "kubeai-ops"
        - "{{ incident.service }}"

    # Custom fields (optional)
    custom_fields:
      customfield_10001: "{{ incident.id }}"

    # Link back to KubeAI dashboard
    include_dashboard_link: true
```

#### Environment Variables

```bash
export JIRA_EMAIL="your-email@company.com"
export JIRA_API_TOKEN="..."
```

#### Features

- **Auto-Create**: Create ticket when incident opens
- **Auto-Update**: Update ticket with timeline events
- **Auto-Close**: Transition ticket when incident resolves
- **Bi-directional**: Link KubeAI incident to Jira ticket

### GitHub Issues

Create GitHub issues for incident tracking.

#### Setup

1. **Create Personal Access Token**
   - Settings > Developer Settings > Personal Access Tokens
   - Generate New Token (classic)
   - Scope: `repo` (for private repos) or `public_repo`

2. **Or Create GitHub App**
   - Settings > Developer Settings > GitHub Apps
   - Create App with Issues permissions

#### Configuration

```yaml
integrations:
  github:
    enabled: true
    token: "${GITHUB_TOKEN}"
    owner: "your-org"
    repo: "incidents"

    # Issue template
    title: "[{{ incident.severity | upper }}] {{ incident.title }}"
    body: |
      ## Incident Details

      | Field | Value |
      |-------|-------|
      | ID | {{ incident.id }} |
      | Severity | {{ incident.severity }} |
      | Service | {{ incident.service }} |
      | Status | {{ incident.status }} |

      ## AI Analysis

      {{ incident.analysis.root_cause }}

      ## Recommended Actions

      {{ incident.analysis.recommendations }}

      ---
      *Created by KubeAI-Ops*

    labels:
      - "incident"
      - "{{ incident.severity }}"
      - "service:{{ incident.service }}"

    # Assignees (optional)
    assignees:
      critical: ["oncall-team"]
      high: ["oncall-team"]
```

#### Environment Variables

```bash
export GITHUB_TOKEN="ghp_..."
```

## Monitoring Integrations

### Datadog

Forward metrics and events to Datadog.

#### Setup

1. **Get API Key**
   - Organization Settings > API Keys
   - Create Key or copy existing

2. **Get App Key** (for dashboards)
   - Organization Settings > Application Keys
   - Create Key

#### Configuration

```yaml
integrations:
  datadog:
    enabled: true
    api_key: "${DATADOG_API_KEY}"
    app_key: "${DATADOG_APP_KEY}"  # optional, for dashboards
    site: "datadoghq.com"  # or datadoghq.eu, etc.

    # Metrics to forward
    metrics:
      enabled: true
      prefix: "kubeai"
      tags:
        - "env:production"
        - "service:kubeai-ops"

    # Events
    events:
      enabled: true
      send_on:
        - "incident.created"
        - "incident.resolved"
        - "remediation.executed"

    # Logs
    logs:
      enabled: true
      service: "kubeai-ops"
      source: "kubeai"
```

#### Environment Variables

```bash
export DATADOG_API_KEY="..."
export DATADOG_APP_KEY="..."
```

#### Forwarded Metrics

| Metric | Description |
|--------|-------------|
| `kubeai.incidents.open` | Current open incidents |
| `kubeai.incidents.created` | New incidents (counter) |
| `kubeai.incidents.resolved` | Resolved incidents (counter) |
| `kubeai.incidents.mttr` | Mean time to resolve |
| `kubeai.remediations.executed` | Remediations run |
| `kubeai.ai.latency` | AI analysis latency |

## Integration Routing

Configure which integrations trigger for which incidents:

```yaml
routing:
  # Route by severity
  severity:
    critical:
      - slack: "#incidents-critical"
      - pagerduty: true
      - jira: true
    high:
      - slack: "#incidents"
      - opsgenie: true
      - jira: true
    medium:
      - slack: "#incidents"
      - github: true
    low:
      - slack: "#incidents-low"

  # Route by service
  service:
    payment-service:
      - pagerduty: true
      - slack: "#payments-oncall"
    api-gateway:
      - slack: "#platform-oncall"

  # Route by environment
  environment:
    production:
      - pagerduty: true
    staging:
      - slack: "#staging-alerts"
```

## Testing Integrations

### Test Commands

```bash
# Test Slack
kubeai integrations test slack

# Test all integrations
kubeai integrations test --all

# Send test notification
kubeai integrations test slack --message "Test notification"

# Test with sample incident
kubeai integrations test pagerduty --sample-incident
```

### Health Check

```bash
# Check integration status
kubeai integrations status

# Output:
# Integration      Status    Last Check    Details
# slack            healthy   2m ago        Connected to #incidents
# pagerduty        healthy   2m ago        Service: Production
# jira             healthy   2m ago        Project: OPS
# discord          disabled  -             Not configured
```

## Troubleshooting

### Common Issues

**Slack: Message Not Delivered**
- Verify bot is invited to channel
- Check bot has `chat:write` permission
- Verify webhook URL is correct

**PagerDuty: Incident Not Created**
- Verify integration key is correct
- Check service is not in maintenance
- Verify API key has write permissions

**Jira: Authentication Failed**
- Use API token, not password
- Verify email matches Atlassian account
- Check token hasn't expired

**GitHub: Rate Limited**
- Implement retry with backoff
- Consider using GitHub App for higher limits
- Cache responses where possible

### Debug Logging

Enable debug logging for integrations:

```yaml
logging:
  integrations:
    level: "debug"
    include_payloads: true  # WARNING: May log sensitive data
```

### Webhook Testing

Test incoming webhooks with curl:

```bash
# Test Slack interactive endpoint
curl -X POST https://your-kubeai-api/api/v1/chatops/slack/interactive \
  -H "Content-Type: application/json" \
  -d '{"type": "block_actions", "actions": [{"action_id": "ack_incident"}]}'
```
