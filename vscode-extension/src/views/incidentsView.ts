import * as vscode from 'vscode';
import { KubeAIOpsClient, Incident, IncidentSeverity, IncidentStatus } from '../api/client';

/**
 * Tree item types for the incidents view
 */
type TreeItemType = 'severity-group' | 'incident' | 'loading' | 'error' | 'no-incidents';

/**
 * Tree item representing a node in the incidents tree view
 */
class IncidentTreeItem extends vscode.TreeItem {
    constructor(
        public readonly itemType: TreeItemType,
        public readonly label: string,
        public readonly collapsibleState: vscode.TreeItemCollapsibleState,
        public readonly incident?: Incident,
        public readonly severity?: IncidentSeverity
    ) {
        super(label, collapsibleState);
        this.contextValue = itemType;
        this.setupItem();
    }

    private setupItem(): void {
        switch (this.itemType) {
            case 'severity-group':
                this.setupSeverityGroup();
                break;
            case 'incident':
                this.setupIncident();
                break;
            case 'loading':
                this.iconPath = new vscode.ThemeIcon('sync~spin');
                this.description = 'Loading...';
                break;
            case 'error':
                this.iconPath = new vscode.ThemeIcon('error');
                break;
            case 'no-incidents':
                this.iconPath = new vscode.ThemeIcon('check');
                this.description = 'All systems operational';
                break;
        }
    }

    private setupSeverityGroup(): void {
        if (!this.severity) {return;}

        this.iconPath = this.getSeverityIcon(this.severity);
        this.tooltip = `${this.severity.toUpperCase()} severity incidents`;
    }

    private setupIncident(): void {
        if (!this.incident) {return;}

        // Icon based on status
        this.iconPath = this.getStatusIcon(this.incident.status);

        // Description with service and age
        const age = this.formatAge(this.incident.createdAt);
        this.description = `${this.incident.service} - ${age}`;

        // Tooltip with more details
        this.tooltip = new vscode.MarkdownString();
        this.tooltip.appendMarkdown(`### ${this.incident.title}\n\n`);
        this.tooltip.appendMarkdown(`**Service:** ${this.incident.service}\n\n`);
        this.tooltip.appendMarkdown(`**Namespace:** ${this.incident.namespace}\n\n`);
        this.tooltip.appendMarkdown(`**Severity:** ${this.incident.severity}\n\n`);
        this.tooltip.appendMarkdown(`**Status:** ${this.incident.status}\n\n`);
        this.tooltip.appendMarkdown(`**Created:** ${new Date(this.incident.createdAt).toLocaleString()}\n\n`);

        if (this.incident.description) {
            this.tooltip.appendMarkdown(`---\n\n${this.incident.description}`);
        }

        // Command to view incident details
        this.command = {
            command: 'kubeai-ops.viewIncident',
            title: 'View Incident',
            arguments: [this.incident.id]
        };

        // Context value for menu contributions
        this.contextValue = 'incident';
    }

    private getSeverityIcon(severity: IncidentSeverity): vscode.ThemeIcon {
        switch (severity) {
            case 'critical':
                return new vscode.ThemeIcon('error', new vscode.ThemeColor('errorForeground'));
            case 'high':
                return new vscode.ThemeIcon('warning', new vscode.ThemeColor('list.warningForeground'));
            case 'medium':
                return new vscode.ThemeIcon('info', new vscode.ThemeColor('notificationsInfoIcon.foreground'));
            case 'low':
            default:
                return new vscode.ThemeIcon('circle-outline');
        }
    }

    private getStatusIcon(status: IncidentStatus): vscode.ThemeIcon {
        switch (status) {
            case 'firing':
                return new vscode.ThemeIcon('flame', new vscode.ThemeColor('errorForeground'));
            case 'acknowledged':
                return new vscode.ThemeIcon('eye', new vscode.ThemeColor('list.warningForeground'));
            case 'resolved':
                return new vscode.ThemeIcon('pass', new vscode.ThemeColor('testing.iconPassed'));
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
}

/**
 * Tree data provider for the incidents view
 */
export class IncidentsTreeDataProvider implements vscode.TreeDataProvider<IncidentTreeItem>, vscode.Disposable {
    private _onDidChangeTreeData = new vscode.EventEmitter<IncidentTreeItem | undefined | null | void>();
    readonly onDidChangeTreeData = this._onDidChangeTreeData.event;

    private incidents: Incident[] = [];
    private isLoading = false;
    private loadError: string | null = null;
    private refreshInterval: NodeJS.Timeout | null = null;

    constructor(
        private readonly client: KubeAIOpsClient,
        private readonly context: vscode.ExtensionContext
    ) {
        // Subscribe to real-time updates
        context.subscriptions.push(
            client.onWebSocketMessage('incident_created', () => this.refresh()),
            client.onWebSocketMessage('incident_updated', () => this.refresh()),
            client.onWebSocketMessage('incident_resolved', () => this.refresh())
        );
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
     * Refresh incidents from the API
     */
    async refresh(): Promise<void> {
        this.isLoading = true;
        this.loadError = null;
        this._onDidChangeTreeData.fire();

        try {
            // Get active incidents (firing and acknowledged)
            const firingResponse = await this.client.getIncidents({ status: 'firing' });
            const acknowledgedResponse = await this.client.getIncidents({ status: 'acknowledged' });

            this.incidents = [...firingResponse.data, ...acknowledgedResponse.data];

            // Sort by severity then by creation time
            const severityOrder: Record<IncidentSeverity, number> = {
                'critical': 0,
                'high': 1,
                'medium': 2,
                'low': 3
            };

            this.incidents.sort((a, b) => {
                const severityDiff = severityOrder[a.severity] - severityOrder[b.severity];
                if (severityDiff !== 0) {return severityDiff;}
                return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
            });

            this.isLoading = false;
            this._onDidChangeTreeData.fire();
        } catch (error) {
            this.isLoading = false;
            this.loadError = error instanceof Error ? error.message : 'Failed to load incidents';
            this._onDidChangeTreeData.fire();
        }
    }

    /**
     * Get tree item for display
     */
    getTreeItem(element: IncidentTreeItem): vscode.TreeItem {
        return element;
    }

    /**
     * Get children for a tree item
     */
    getChildren(element?: IncidentTreeItem): Thenable<IncidentTreeItem[]> {
        // Root level
        if (!element) {
            return this.getRootChildren();
        }

        // Severity group level - return incidents
        if (element.itemType === 'severity-group' && element.severity) {
            return Promise.resolve(this.getIncidentsBySeverity(element.severity));
        }

        return Promise.resolve([]);
    }

    private async getRootChildren(): Promise<IncidentTreeItem[]> {
        // Show loading state
        if (this.isLoading) {
            return [new IncidentTreeItem(
                'loading',
                'Loading incidents...',
                vscode.TreeItemCollapsibleState.None
            )];
        }

        // Show error state
        if (this.loadError) {
            return [new IncidentTreeItem(
                'error',
                this.loadError,
                vscode.TreeItemCollapsibleState.None
            )];
        }

        // Show empty state
        if (this.incidents.length === 0) {
            return [new IncidentTreeItem(
                'no-incidents',
                'No active incidents',
                vscode.TreeItemCollapsibleState.None
            )];
        }

        // Group by severity
        const severities: IncidentSeverity[] = ['critical', 'high', 'medium', 'low'];
        const items: IncidentTreeItem[] = [];

        for (const severity of severities) {
            const count = this.incidents.filter(i => i.severity === severity).length;
            if (count > 0) {
                items.push(new IncidentTreeItem(
                    'severity-group',
                    `${severity.toUpperCase()} (${count})`,
                    vscode.TreeItemCollapsibleState.Expanded,
                    undefined,
                    severity
                ));
            }
        }

        return items;
    }

    private getIncidentsBySeverity(severity: IncidentSeverity): IncidentTreeItem[] {
        return this.incidents
            .filter(i => i.severity === severity)
            .map(incident => new IncidentTreeItem(
                'incident',
                incident.title,
                vscode.TreeItemCollapsibleState.None,
                incident
            ));
    }

    /**
     * Get all current incidents
     */
    getIncidents(): Incident[] {
        return this.incidents;
    }

    /**
     * Get incident by ID
     */
    getIncident(id: string): Incident | undefined {
        return this.incidents.find(i => i.id === id);
    }

    dispose(): void {
        this.stopAutoRefresh();
        this._onDidChangeTreeData.dispose();
    }
}

/**
 * Incidents view manager
 */
export class IncidentsViewManager implements vscode.Disposable {
    private treeDataProvider: IncidentsTreeDataProvider;
    private treeView: vscode.TreeView<IncidentTreeItem>;

    constructor(
        private readonly client: KubeAIOpsClient,
        private readonly context: vscode.ExtensionContext
    ) {
        // Create tree data provider
        this.treeDataProvider = new IncidentsTreeDataProvider(client, context);

        // Create tree view
        this.treeView = vscode.window.createTreeView('kubeai-ops.incidents', {
            treeDataProvider: this.treeDataProvider,
            showCollapseAll: true
        });

        // Register refresh command
        context.subscriptions.push(
            vscode.commands.registerCommand('kubeai-ops.refreshIncidents', () => {
                this.refresh();
            })
        );

        // Start auto-refresh
        this.treeDataProvider.startAutoRefresh();

        // Initial load
        this.refresh();
    }

    /**
     * Refresh the incidents view
     */
    async refresh(): Promise<void> {
        await this.treeDataProvider.refresh();
    }

    /**
     * Get all current incidents
     */
    getIncidents(): Incident[] {
        return this.treeDataProvider.getIncidents();
    }

    /**
     * Get incident by ID
     */
    getIncident(id: string): Incident | undefined {
        return this.treeDataProvider.getIncident(id);
    }

    /**
     * Focus the incidents view
     */
    focus(): void {
        this.treeView.reveal(undefined as unknown as IncidentTreeItem, { focus: true });
    }

    dispose(): void {
        this.treeView.dispose();
        this.treeDataProvider.dispose();
    }
}
