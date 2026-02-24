import * as vscode from 'vscode';
import { KubeAIOpsClient, Incident, IncidentSeverity } from '../api/client';

/**
 * Status bar item showing incident count with color-coded severity
 */
export class StatusBarManager implements vscode.Disposable {
    private statusBarItem: vscode.StatusBarItem;
    private refreshInterval: NodeJS.Timeout | null = null;
    private incidents: Incident[] = [];
    private isConnected = false;

    constructor(
        private readonly client: KubeAIOpsClient,
        private readonly context: vscode.ExtensionContext
    ) {
        // Create status bar item with high priority (appears on the left)
        this.statusBarItem = vscode.window.createStatusBarItem(
            vscode.StatusBarAlignment.Left,
            100
        );

        this.statusBarItem.command = 'kubeai-ops.incidents.focus';
        this.statusBarItem.tooltip = 'Click to view incidents';

        // Check if status bar is enabled
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        if (config.get<boolean>('enableStatusBar', true)) {
            this.statusBarItem.show();
        }

        // Listen for configuration changes
        context.subscriptions.push(
            vscode.workspace.onDidChangeConfiguration((e) => {
                if (e.affectsConfiguration('kubeai-ops.enableStatusBar')) {
                    const enabled = vscode.workspace.getConfiguration('kubeai-ops')
                        .get<boolean>('enableStatusBar', true);
                    if (enabled) {
                        this.statusBarItem.show();
                    } else {
                        this.statusBarItem.hide();
                    }
                }
                if (e.affectsConfiguration('kubeai-ops.autoRefreshInterval')) {
                    this.startAutoRefresh();
                }
            })
        );

        // Subscribe to real-time updates
        context.subscriptions.push(
            client.onWebSocketMessage('incident_created', () => this.refresh()),
            client.onWebSocketMessage('incident_updated', () => this.refresh()),
            client.onWebSocketMessage('incident_resolved', () => this.refresh())
        );

        // Initial update
        this.updateStatusBar([], false);
    }

    /**
     * Start auto-refresh timer
     */
    startAutoRefresh(): void {
        this.stopAutoRefresh();

        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const intervalSeconds = config.get<number>('autoRefreshInterval', 30);

        this.refreshInterval = setInterval(
            () => this.refresh(),
            intervalSeconds * 1000
        );
    }

    /**
     * Stop auto-refresh timer
     */
    stopAutoRefresh(): void {
        if (this.refreshInterval) {
            clearInterval(this.refreshInterval);
            this.refreshInterval = null;
        }
    }

    /**
     * Refresh incident data
     */
    async refresh(): Promise<void> {
        try {
            const response = await this.client.getIncidents({ status: 'firing' });
            this.incidents = response.data;
            this.isConnected = true;
            this.updateStatusBar(this.incidents, true);
        } catch (error) {
            this.isConnected = false;
            this.updateStatusBar([], false);
        }
    }

    /**
     * Get current incidents
     */
    getIncidents(): Incident[] {
        return this.incidents;
    }

    /**
     * Check if connected to API
     */
    getIsConnected(): boolean {
        return this.isConnected;
    }

    private updateStatusBar(incidents: Incident[], connected: boolean): void {
        if (!connected) {
            this.statusBarItem.text = '$(cloud-offline) KubeAI-Ops';
            this.statusBarItem.backgroundColor = undefined;
            this.statusBarItem.tooltip = 'KubeAI-Ops: Not connected. Click to configure.';
            this.statusBarItem.command = 'kubeai-ops.configureSettings';
            return;
        }

        const firingIncidents = incidents.filter(i => i.status === 'firing');
        const count = firingIncidents.length;

        if (count === 0) {
            this.statusBarItem.text = '$(pass) No incidents';
            this.statusBarItem.backgroundColor = undefined;
            this.statusBarItem.tooltip = 'KubeAI-Ops: All systems operational';
            this.statusBarItem.command = 'kubeai-ops.incidents.focus';
            return;
        }

        // Determine highest severity
        const highestSeverity = this.getHighestSeverity(firingIncidents);

        // Set icon and text
        const icon = this.getSeverityIcon(highestSeverity);
        const incidentWord = count === 1 ? 'incident' : 'incidents';
        this.statusBarItem.text = `${icon} ${count} ${incidentWord}`;

        // Set background color based on severity
        this.statusBarItem.backgroundColor = this.getSeverityBackgroundColor(highestSeverity);

        // Build tooltip with incident summary
        const tooltip = this.buildTooltip(firingIncidents);
        this.statusBarItem.tooltip = tooltip;
        this.statusBarItem.command = 'kubeai-ops.incidents.focus';
    }

    private getHighestSeverity(incidents: Incident[]): IncidentSeverity {
        const severityOrder: IncidentSeverity[] = ['critical', 'high', 'medium', 'low'];

        for (const severity of severityOrder) {
            if (incidents.some(i => i.severity === severity)) {
                return severity;
            }
        }

        return 'low';
    }

    private getSeverityIcon(severity: IncidentSeverity): string {
        switch (severity) {
            case 'critical':
                return '$(error)';
            case 'high':
                return '$(warning)';
            case 'medium':
                return '$(info)';
            case 'low':
            default:
                return '$(bell)';
        }
    }

    private getSeverityBackgroundColor(severity: IncidentSeverity): vscode.ThemeColor | undefined {
        switch (severity) {
            case 'critical':
                return new vscode.ThemeColor('statusBarItem.errorBackground');
            case 'high':
                return new vscode.ThemeColor('statusBarItem.warningBackground');
            default:
                return undefined;
        }
    }

    private buildTooltip(incidents: Incident[]): vscode.MarkdownString {
        const md = new vscode.MarkdownString();
        md.isTrusted = true;

        md.appendMarkdown('### KubeAI-Ops Incidents\n\n');

        // Group by severity
        const bySeverity = new Map<IncidentSeverity, Incident[]>();
        for (const incident of incidents) {
            const list = bySeverity.get(incident.severity) || [];
            list.push(incident);
            bySeverity.set(incident.severity, list);
        }

        const severityOrder: IncidentSeverity[] = ['critical', 'high', 'medium', 'low'];

        for (const severity of severityOrder) {
            const severityIncidents = bySeverity.get(severity);
            if (!severityIncidents || severityIncidents.length === 0) {continue;}

            const emoji = this.getSeverityEmoji(severity);
            md.appendMarkdown(`${emoji} **${severity.toUpperCase()}** (${severityIncidents.length})\n\n`);

            // Show up to 3 incidents per severity
            const displayed = severityIncidents.slice(0, 3);
            for (const incident of displayed) {
                const age = this.formatAge(incident.createdAt);
                md.appendMarkdown(`- ${incident.title} (${incident.service}) - ${age}\n`);
            }

            if (severityIncidents.length > 3) {
                md.appendMarkdown(`- _...and ${severityIncidents.length - 3} more_\n`);
            }

            md.appendMarkdown('\n');
        }

        md.appendMarkdown('---\n\n');
        md.appendMarkdown('[View All](command:kubeai-ops.incidents.focus) | ');
        md.appendMarkdown('[Open Dashboard](command:kubeai-ops.openDashboard)');

        return md;
    }

    private getSeverityEmoji(severity: IncidentSeverity): string {
        switch (severity) {
            case 'critical':
                return '🔴';
            case 'high':
                return '🟠';
            case 'medium':
                return '🟡';
            case 'low':
            default:
                return '🔵';
        }
    }

    private formatAge(dateString: string): string {
        const date = new Date(dateString);
        const now = new Date();
        const diffMs = now.getTime() - date.getTime();
        const diffMins = Math.floor(diffMs / 60000);

        if (diffMins < 1) {
            return 'just now';
        }
        if (diffMins < 60) {
            return `${diffMins}m ago`;
        }
        if (diffMins < 1440) {
            const hours = Math.floor(diffMins / 60);
            return `${hours}h ago`;
        }
        const days = Math.floor(diffMins / 1440);
        return `${days}d ago`;
    }

    /**
     * Show a quick summary notification
     */
    async showQuickSummary(): Promise<void> {
        if (this.incidents.length === 0) {
            vscode.window.showInformationMessage('KubeAI-Ops: No active incidents');
            return;
        }

        const critical = this.incidents.filter(i => i.severity === 'critical').length;
        const high = this.incidents.filter(i => i.severity === 'high').length;
        const medium = this.incidents.filter(i => i.severity === 'medium').length;
        const low = this.incidents.filter(i => i.severity === 'low').length;

        const parts: string[] = [];
        if (critical > 0) {parts.push(`${critical} critical`);}
        if (high > 0) {parts.push(`${high} high`);}
        if (medium > 0) {parts.push(`${medium} medium`);}
        if (low > 0) {parts.push(`${low} low`);}

        const message = `KubeAI-Ops: ${this.incidents.length} active incidents (${parts.join(', ')})`;

        const action = await vscode.window.showWarningMessage(
            message,
            'View Incidents',
            'Open Dashboard'
        );

        if (action === 'View Incidents') {
            vscode.commands.executeCommand('kubeai-ops.incidents.focus');
        } else if (action === 'Open Dashboard') {
            vscode.commands.executeCommand('kubeai-ops.openDashboard');
        }
    }

    dispose(): void {
        this.stopAutoRefresh();
        this.statusBarItem.dispose();
    }
}
