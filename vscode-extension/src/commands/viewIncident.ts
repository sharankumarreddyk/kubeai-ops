import * as vscode from 'vscode';
import { KubeAIOpsClient, Incident } from '../api/client';
import { DiagnosticsPanel } from '../views/diagnosticsPanel';
import { IncidentsViewManager } from '../views/incidentsView';

/**
 * Register incident-related commands
 */
export function registerIncidentCommands(
    context: vscode.ExtensionContext,
    client: KubeAIOpsClient,
    incidentsView: IncidentsViewManager
): void {
    // View incident details
    const viewCommand = vscode.commands.registerCommand(
        'kubeai-ops.viewIncident',
        async (incidentId?: string) => {
            try {
                await executeViewIncidentCommand(context, client, incidentsView, incidentId);
            } catch (error) {
                const errorMessage = error instanceof Error ? error.message : 'Unknown error';
                vscode.window.showErrorMessage(`Failed to view incident: ${errorMessage}`);
            }
        }
    );

    // Acknowledge incident
    const acknowledgeCommand = vscode.commands.registerCommand(
        'kubeai-ops.acknowledgeIncident',
        async (incidentId?: string) => {
            try {
                await executeAcknowledgeCommand(client, incidentsView, incidentId);
            } catch (error) {
                const errorMessage = error instanceof Error ? error.message : 'Unknown error';
                vscode.window.showErrorMessage(`Failed to acknowledge incident: ${errorMessage}`);
            }
        }
    );

    // Resolve incident
    const resolveCommand = vscode.commands.registerCommand(
        'kubeai-ops.resolveIncident',
        async (incidentId?: string) => {
            try {
                await executeResolveCommand(client, incidentsView, incidentId);
            } catch (error) {
                const errorMessage = error instanceof Error ? error.message : 'Unknown error';
                vscode.window.showErrorMessage(`Failed to resolve incident: ${errorMessage}`);
            }
        }
    );

    // Open dashboard
    const dashboardCommand = vscode.commands.registerCommand(
        'kubeai-ops.openDashboard',
        async (incidentId?: string) => {
            try {
                await executeOpenDashboardCommand(incidentId);
            } catch (error) {
                const errorMessage = error instanceof Error ? error.message : 'Unknown error';
                vscode.window.showErrorMessage(`Failed to open dashboard: ${errorMessage}`);
            }
        }
    );

    // Configure settings
    const configureCommand = vscode.commands.registerCommand(
        'kubeai-ops.configureSettings',
        async () => {
            vscode.commands.executeCommand(
                'workbench.action.openSettings',
                '@ext:kubeai-ops.kubeai-ops'
            );
        }
    );

    // Focus incidents view
    const focusCommand = vscode.commands.registerCommand(
        'kubeai-ops.incidents.focus',
        async () => {
            // Focus the KubeAI-Ops activity bar
            await vscode.commands.executeCommand('workbench.view.extension.kubeai-ops');
        }
    );

    context.subscriptions.push(
        viewCommand,
        acknowledgeCommand,
        resolveCommand,
        dashboardCommand,
        configureCommand,
        focusCommand
    );
}

/**
 * Execute the view incident command
 */
async function executeViewIncidentCommand(
    context: vscode.ExtensionContext,
    client: KubeAIOpsClient,
    incidentsView: IncidentsViewManager,
    incidentId?: string
): Promise<void> {
    // Get incident ID
    const id = incidentId || await promptForIncident(incidentsView);

    if (!id) {
        return; // User cancelled
    }

    // Fetch full incident details and show diagnostics
    await vscode.window.withProgress(
        {
            location: vscode.ProgressLocation.Notification,
            title: 'Loading incident details...',
            cancellable: false
        },
        async () => {
            // Get incident details
            const incident = await client.getIncident(id);

            // Create or show diagnostics panel
            const panel = DiagnosticsPanel.createOrShow(client, context.extensionUri);

            // Load diagnostics for this incident
            await panel.loadIncidentDiagnostics(incident);
        }
    );
}

/**
 * Execute the acknowledge command
 */
async function executeAcknowledgeCommand(
    client: KubeAIOpsClient,
    incidentsView: IncidentsViewManager,
    incidentId?: string
): Promise<void> {
    // Get incident ID
    const id = incidentId || await promptForIncident(incidentsView, 'firing');

    if (!id) {
        return; // User cancelled
    }

    // Get incident details for confirmation
    const incident = incidentsView.getIncident(id) || await client.getIncident(id);

    // Confirm acknowledgement
    const confirm = await vscode.window.showWarningMessage(
        `Acknowledge incident: ${incident.title}?`,
        { modal: false },
        'Acknowledge'
    );

    if (confirm !== 'Acknowledge') {
        return;
    }

    // Acknowledge the incident
    await vscode.window.withProgress(
        {
            location: vscode.ProgressLocation.Notification,
            title: 'Acknowledging incident...',
            cancellable: false
        },
        async () => {
            await client.acknowledgeIncident(id);
        }
    );

    vscode.window.showInformationMessage(`Incident acknowledged: ${incident.title}`);

    // Refresh incidents view
    await incidentsView.refresh();
}

/**
 * Execute the resolve command
 */
async function executeResolveCommand(
    client: KubeAIOpsClient,
    incidentsView: IncidentsViewManager,
    incidentId?: string
): Promise<void> {
    // Get incident ID
    const id = incidentId || await promptForIncident(incidentsView);

    if (!id) {
        return; // User cancelled
    }

    // Get incident details for confirmation
    const incident = incidentsView.getIncident(id) || await client.getIncident(id);

    // Prompt for resolution notes
    const resolution = await vscode.window.showInputBox({
        prompt: 'Enter resolution notes (optional)',
        placeHolder: 'How was this incident resolved?',
        ignoreFocusOut: true
    });

    // If user pressed Escape, resolution will be undefined
    // If user pressed Enter with empty input, resolution will be empty string
    // We allow empty resolution but not cancellation
    if (resolution === undefined) {
        return;
    }

    // Resolve the incident
    await vscode.window.withProgress(
        {
            location: vscode.ProgressLocation.Notification,
            title: 'Resolving incident...',
            cancellable: false
        },
        async () => {
            await client.resolveIncident(id, resolution || undefined);
        }
    );

    vscode.window.showInformationMessage(`Incident resolved: ${incident.title}`);

    // Refresh incidents view
    await incidentsView.refresh();
}

/**
 * Execute the open dashboard command
 */
async function executeOpenDashboardCommand(incidentId?: string): Promise<void> {
    const config = vscode.workspace.getConfiguration('kubeai-ops');
    const dashboardUrl = config.get<string>('dashboardUrl', 'http://localhost:3000');

    let url = dashboardUrl;

    // If incident ID provided, link directly to incident
    if (incidentId) {
        url = `${dashboardUrl}/incidents/${incidentId}`;
    }

    // Open in external browser
    await vscode.env.openExternal(vscode.Uri.parse(url));
}

/**
 * Prompt user to select an incident
 */
async function promptForIncident(
    incidentsView: IncidentsViewManager,
    statusFilter?: 'firing' | 'acknowledged'
): Promise<string | undefined> {
    let incidents = incidentsView.getIncidents();

    // Filter by status if specified
    if (statusFilter) {
        incidents = incidents.filter(i => i.status === statusFilter);
    }

    if (incidents.length === 0) {
        const statusText = statusFilter ? ` ${statusFilter}` : '';
        vscode.window.showInformationMessage(`No${statusText} incidents found`);
        return undefined;
    }

    // Create quick pick items
    const items: (vscode.QuickPickItem & { incidentId: string })[] = incidents.map(incident => ({
        label: `$(${getIncidentIcon(incident)}) ${incident.title}`,
        description: `${incident.severity.toUpperCase()} - ${incident.service}`,
        detail: incident.description,
        incidentId: incident.id
    }));

    const selected = await vscode.window.showQuickPick(items, {
        placeHolder: 'Select an incident',
        title: 'KubeAI-Ops: Select Incident',
        matchOnDescription: true,
        matchOnDetail: true
    });

    return selected?.incidentId;
}

/**
 * Get icon for incident based on status and severity
 */
function getIncidentIcon(incident: Incident): string {
    if (incident.status === 'resolved') {
        return 'pass';
    }
    if (incident.status === 'acknowledged') {
        return 'eye';
    }

    switch (incident.severity) {
        case 'critical':
            return 'error';
        case 'high':
            return 'warning';
        case 'medium':
            return 'info';
        default:
            return 'bell';
    }
}

/**
 * View incident from tree item (called from context menu)
 */
export function registerTreeItemCommands(
    context: vscode.ExtensionContext,
    client: KubeAIOpsClient
): void {
    // Handle tree item click - extract incident ID from tree item
    const treeItemViewCommand = vscode.commands.registerCommand(
        'kubeai-ops.treeItem.viewIncident',
        async (treeItem: { incident?: Incident }) => {
            if (treeItem.incident) {
                await vscode.commands.executeCommand(
                    'kubeai-ops.viewIncident',
                    treeItem.incident.id
                );
            }
        }
    );

    const treeItemAcknowledgeCommand = vscode.commands.registerCommand(
        'kubeai-ops.treeItem.acknowledgeIncident',
        async (treeItem: { incident?: Incident }) => {
            if (treeItem.incident) {
                await vscode.commands.executeCommand(
                    'kubeai-ops.acknowledgeIncident',
                    treeItem.incident.id
                );
            }
        }
    );

    const treeItemResolveCommand = vscode.commands.registerCommand(
        'kubeai-ops.treeItem.resolveIncident',
        async (treeItem: { incident?: Incident }) => {
            if (treeItem.incident) {
                await vscode.commands.executeCommand(
                    'kubeai-ops.resolveIncident',
                    treeItem.incident.id
                );
            }
        }
    );

    context.subscriptions.push(
        treeItemViewCommand,
        treeItemAcknowledgeCommand,
        treeItemResolveCommand
    );
}
