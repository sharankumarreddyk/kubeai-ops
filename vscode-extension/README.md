# KubeAI-Ops VS Code Extension

IDE integration for KubeAI-Ops incident management and AI-powered diagnostics.

## Features

### Status Bar

Real-time incident count in the VS Code status bar:

- Shows current incident count with severity-based coloring
- Red background for critical incidents
- Yellow background for high severity
- Click to open the incidents view
- Hover for a summary of active incidents

### Incidents Tree View

Browse active incidents in the Explorer sidebar:

- Incidents grouped by severity (Critical, High, Medium, Low)
- Each incident shows title, service, time, and status
- Click to view full details and AI diagnostics
- Right-click context menu:
  - Acknowledge incident
  - Resolve incident
  - View in dashboard

### AI Diagnostics Panel

Webview panel showing comprehensive AI analysis:

- Root cause analysis with confidence score
- Evidence from logs, metrics, and events
- Actionable recommendations with priority
- Interactive buttons: Apply Fix, View Logs, Ignore
- Direct links to relevant code locations
- Affected components and their status

### Commands

Access from the Command Palette (`Cmd+Shift+P` / `Ctrl+Shift+P`):

| Command | Description |
|---------|-------------|
| `KubeAI-Ops: Diagnose Service` | Run AI diagnostics on the current file's service |
| `KubeAI-Ops: View Incident Details` | View detailed diagnostics for an incident |
| `KubeAI-Ops: Acknowledge Incident` | Acknowledge an active incident |
| `KubeAI-Ops: Resolve Incident` | Resolve and close an incident |
| `KubeAI-Ops: Open Dashboard` | Open the KubeAI-Ops web dashboard |
| `KubeAI-Ops: Refresh Incidents` | Refresh the incidents list |
| `KubeAI-Ops: Configure Settings` | Open extension settings |
| `KubeAI-Ops: Test Connection` | Test API connectivity |

### Desktop Notifications

Get notified about incidents:

- Notifications for new incidents in your namespace
- Configurable notification levels (all, critical-only, none)
- Quick actions: View Details, Acknowledge, Open Dashboard

### Real-time Updates

Stay up to date with WebSocket support:

- Automatic incident updates without manual refresh
- Instant notifications for new incidents
- Status bar updates in real-time

## Installation

### From VSIX

1. Download the latest `.vsix` file from releases
2. Open VS Code
3. Press `Cmd+Shift+P` / `Ctrl+Shift+P`
4. Run "Extensions: Install from VSIX..."
5. Select the downloaded file

### From Source

```bash
# Clone the repository
git clone https://github.com/kubeai-ops/vscode-extension.git
cd vscode-extension

# Install dependencies
npm install

# Build the extension
npm run compile

# Package the extension
npx vsce package
```

## Configuration

Configure the extension in VS Code settings (`Cmd+,` / `Ctrl+,`):

| Setting | Description | Default |
|---------|-------------|---------|
| `kubeai-ops.apiUrl` | KubeAI-Ops API endpoint URL | `http://localhost:8080` |
| `kubeai-ops.apiKey` | API key for authentication | (empty) |
| `kubeai-ops.namespace` | Default Kubernetes namespace to watch | `default` |
| `kubeai-ops.notificationLevel` | Notification preference: `all`, `critical-only`, `none` | `all` |
| `kubeai-ops.autoRefreshInterval` | Auto-refresh interval in seconds (10-300) | `30` |
| `kubeai-ops.enableStatusBar` | Show incident count in status bar | `true` |
| `kubeai-ops.enableWebSocket` | Enable real-time updates via WebSocket | `true` |
| `kubeai-ops.dashboardUrl` | URL for the KubeAI-Ops web dashboard | `http://localhost:3000` |

### Example Configuration

Add to your `settings.json`:

```json
{
  "kubeai-ops.apiUrl": "https://kubeai-ops.example.com",
  "kubeai-ops.apiKey": "your-api-key-here",
  "kubeai-ops.namespace": "production",
  "kubeai-ops.notificationLevel": "critical-only",
  "kubeai-ops.autoRefreshInterval": 60
}
```

## Usage

### Diagnosing a Service

1. Open a file from the service you want to diagnose
2. Right-click and select "Diagnose Service" or use Command Palette
3. Confirm the detected service name or enter a custom one
4. View the AI analysis in the diagnostics panel

The extension automatically detects service names from:
- Kubernetes manifests (deployment.yaml, service.yaml)
- Docker Compose files
- Package files (package.json, pom.xml, go.mod)
- Directory structure (/services/my-service/)

### Managing Incidents

1. Click the KubeAI-Ops icon in the Activity Bar
2. Browse incidents by severity
3. Click an incident to view diagnostics
4. Use context menu to acknowledge or resolve

### Applying Fixes

When viewing diagnostics:

1. Review the root cause analysis and confidence score
2. Check recommended actions
3. For automated fixes, click "Apply Fix"
4. Review changes and confirm

## API Requirements

The extension requires a KubeAI-Ops API server with the following endpoints:

```
GET  /api/v1/incidents                    # List incidents
GET  /api/v1/incidents/:id                # Get incident details
POST /api/v1/incidents/:id/acknowledge    # Acknowledge incident
POST /api/v1/incidents/:id/resolve        # Resolve incident
GET  /api/v1/incidents/:id/diagnostics    # Get AI diagnostics
POST /api/v1/diagnostics/analyze          # Analyze a service
POST /api/v1/incidents/:id/recommendations/:rid/apply  # Apply fix
GET  /api/v1/services                     # List services
GET  /health                              # Health check
WS   /ws                                  # WebSocket for real-time updates
```

## Development

### Prerequisites

- Node.js 18+
- npm 9+
- VS Code 1.85+

### Setup

```bash
# Install dependencies
npm install

# Compile TypeScript
npm run compile

# Watch for changes
npm run watch

# Run tests
npm test

# Lint code
npm run lint
```

### Debugging

1. Open the extension folder in VS Code
2. Press F5 to launch Extension Development Host
3. Test features in the new VS Code window
4. View debug output in the Debug Console

### Building for Production

```bash
# Build production bundle
npm run package

# Create VSIX package
npx vsce package
```

## Troubleshooting

### Connection Failed

1. Verify the API URL is correct and accessible
2. Check that the API key is valid
3. Run "KubeAI-Ops: Test Connection" to diagnose

### No Incidents Showing

1. Verify the configured namespace has incidents
2. Check that the API is returning data
3. Click refresh or restart VS Code

### WebSocket Not Connecting

1. Ensure WebSocket is enabled in settings
2. Check firewall rules for WebSocket connections
3. Verify the server supports WebSocket upgrades

### View Output Logs

1. Open Command Palette
2. Run "KubeAI-Ops: Show Output"
3. Review logs for errors

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linting
5. Submit a pull request

## License

MIT License - see LICENSE file for details.

## Support

- GitHub Issues: https://github.com/sharankumarreddyk/kubeai-ops/issues
- Documentation: https://docs.kubeai-ops.dev
- Community: https://slack.kubeai-ops.dev
