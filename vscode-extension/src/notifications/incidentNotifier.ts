import * as vscode from 'vscode';
import { KubeAIOpsClient, Incident, IncidentSeverity, WebSocketMessage } from '../api/client';

/**
 * Notification levels for incidents
 */
type NotificationLevel = 'all' | 'critical-only' | 'none';

/**
 * Manages desktop notifications for incidents
 */
export class IncidentNotifier implements vscode.Disposable {
    private readonly disposables: vscode.Disposable[] = [];
    private readonly notifiedIncidents: Set<string> = new Set();
    private notificationLevel: NotificationLevel = 'all';

    constructor(
        private readonly client: KubeAIOpsClient,
        private readonly context: vscode.ExtensionContext
    ) {
        // Load initial configuration
        this.loadConfiguration();

        // Listen for configuration changes
        this.disposables.push(
            vscode.workspace.onDidChangeConfiguration((e) => {
                if (e.affectsConfiguration('kubeai-ops.notificationLevel')) {
                    this.loadConfiguration();
                }
            })
        );

        // Subscribe to real-time incident events
        this.disposables.push(
            client.onWebSocketMessage('incident_created', (message) => {
                this.handleNewIncident(message);
            })
        );

        this.disposables.push(
            client.onWebSocketMessage('incident_updated', (message) => {
                this.handleIncidentUpdate(message);
            })
        );
    }

    /**
     * Load notification configuration
     */
    private loadConfiguration(): void {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        this.notificationLevel = config.get<NotificationLevel>('notificationLevel', 'all');
    }

    /**
     * Handle new incident notification
     */
    private handleNewIncident(message: WebSocketMessage): void {
        const incident = message.payload as Incident;

        // Check if we should notify for this incident
        if (!this.shouldNotify(incident)) {
            return;
        }

        // Check if we've already notified for this incident
        if (this.notifiedIncidents.has(incident.id)) {
            return;
        }

        // Mark as notified
        this.notifiedIncidents.add(incident.id);

        // Show notification
        this.showIncidentNotification(incident, 'new');
    }

    /**
     * Handle incident update notification
     */
    private handleIncidentUpdate(message: WebSocketMessage): void {
        const incident = message.payload as Incident;

        // Only notify on severity escalation
        // For now, just log the update
        if (incident.severity === 'critical' && !this.notifiedIncidents.has(`${incident.id}-escalated`)) {
            this.notifiedIncidents.add(`${incident.id}-escalated`);
            this.showIncidentNotification(incident, 'escalated');
        }
    }

    /**
     * Check if we should show a notification for this incident
     */
    private shouldNotify(incident: Incident): boolean {
        switch (this.notificationLevel) {
            case 'none':
                return false;
            case 'critical-only':
                return incident.severity === 'critical';
            case 'all':
            default:
                return true;
        }
    }

    /**
     * Show desktop notification for an incident
     */
    private async showIncidentNotification(
        incident: Incident,
        type: 'new' | 'escalated' | 'resolved'
    ): Promise<void> {
        const icon = this.getSeverityIcon(incident.severity);
        const title = type === 'escalated'
            ? `${icon} Incident Escalated: ${incident.severity.toUpperCase()}`
            : `${icon} New ${incident.severity.toUpperCase()} Incident`;

        const message = `${incident.title}\nService: ${incident.service}`;

        // Use different notification types based on severity
        const showFunc = this.getNotificationFunction(incident.severity);

        const action = await showFunc(
            `KubeAI-Ops: ${title}`,
            {
                modal: false,
                detail: message
            } as vscode.MessageOptions,
            'View Details',
            'Acknowledge',
            'Open Dashboard'
        );

        // Handle action
        switch (action) {
            case 'View Details':
                vscode.commands.executeCommand('kubeai-ops.viewIncident', incident.id);
                break;
            case 'Acknowledge':
                vscode.commands.executeCommand('kubeai-ops.acknowledgeIncident', incident.id);
                break;
            case 'Open Dashboard':
                vscode.commands.executeCommand('kubeai-ops.openDashboard', incident.id);
                break;
        }
    }

    /**
     * Get appropriate notification function based on severity
     */
    private getNotificationFunction(
        severity: IncidentSeverity
    ): typeof vscode.window.showErrorMessage {
        switch (severity) {
            case 'critical':
            case 'high':
                return vscode.window.showErrorMessage;
            case 'medium':
                return vscode.window.showWarningMessage;
            case 'low':
            default:
                return vscode.window.showInformationMessage;
        }
    }

    /**
     * Get icon for severity
     */
    private getSeverityIcon(severity: IncidentSeverity): string {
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

    /**
     * Manually show notification for an incident
     */
    async notify(incident: Incident): Promise<void> {
        await this.showIncidentNotification(incident, 'new');
    }

    /**
     * Show a batch summary notification
     */
    async showBatchSummary(incidents: Incident[]): Promise<void> {
        if (incidents.length === 0) {
            return;
        }

        // Count by severity
        const counts = {
            critical: 0,
            high: 0,
            medium: 0,
            low: 0
        };

        for (const incident of incidents) {
            counts[incident.severity]++;
        }

        // Build message
        const parts: string[] = [];
        if (counts.critical > 0) {parts.push(`${counts.critical} critical`);}
        if (counts.high > 0) {parts.push(`${counts.high} high`);}
        if (counts.medium > 0) {parts.push(`${counts.medium} medium`);}
        if (counts.low > 0) {parts.push(`${counts.low} low`);}

        const message = `KubeAI-Ops: ${incidents.length} active incidents (${parts.join(', ')})`;

        // Show as error if any critical, warning if any high, otherwise info
        if (counts.critical > 0) {
            const action = await vscode.window.showErrorMessage(
                message,
                'View Incidents',
                'Open Dashboard'
            );
            this.handleBatchAction(action);
        } else if (counts.high > 0) {
            const action = await vscode.window.showWarningMessage(
                message,
                'View Incidents',
                'Open Dashboard'
            );
            this.handleBatchAction(action);
        } else {
            const action = await vscode.window.showInformationMessage(
                message,
                'View Incidents',
                'Open Dashboard'
            );
            this.handleBatchAction(action);
        }
    }

    /**
     * Handle batch notification action
     */
    private handleBatchAction(action: string | undefined): void {
        switch (action) {
            case 'View Incidents':
                vscode.commands.executeCommand('kubeai-ops.incidents.focus');
                break;
            case 'Open Dashboard':
                vscode.commands.executeCommand('kubeai-ops.openDashboard');
                break;
        }
    }

    /**
     * Clear notification history for an incident
     */
    clearNotification(incidentId: string): void {
        this.notifiedIncidents.delete(incidentId);
        this.notifiedIncidents.delete(`${incidentId}-escalated`);
    }

    /**
     * Clear all notification history
     */
    clearAll(): void {
        this.notifiedIncidents.clear();
    }

    /**
     * Get current notification level
     */
    getNotificationLevel(): NotificationLevel {
        return this.notificationLevel;
    }

    dispose(): void {
        this.disposables.forEach(d => d.dispose());
        this.notifiedIncidents.clear();
    }
}

/**
 * Notification toast for quick inline notifications
 */
export class NotificationToast {
    private static readonly TOAST_DURATION = 5000;

    /**
     * Show a toast notification in the status bar
     */
    static show(
        message: string,
        severity: IncidentSeverity = 'medium'
    ): vscode.Disposable {
        const statusBarItem = vscode.window.createStatusBarItem(
            vscode.StatusBarAlignment.Right,
            1000
        );

        const icon = this.getSeverityIcon(severity);
        statusBarItem.text = `${icon} ${message}`;
        statusBarItem.backgroundColor = this.getSeverityBackground(severity);
        statusBarItem.show();

        // Auto-hide after duration
        const timeout = setTimeout(() => {
            statusBarItem.dispose();
        }, this.TOAST_DURATION);

        return new vscode.Disposable(() => {
            clearTimeout(timeout);
            statusBarItem.dispose();
        });
    }

    private static getSeverityIcon(severity: IncidentSeverity): string {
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

    private static getSeverityBackground(severity: IncidentSeverity): vscode.ThemeColor | undefined {
        switch (severity) {
            case 'critical':
                return new vscode.ThemeColor('statusBarItem.errorBackground');
            case 'high':
                return new vscode.ThemeColor('statusBarItem.warningBackground');
            default:
                return undefined;
        }
    }
}
