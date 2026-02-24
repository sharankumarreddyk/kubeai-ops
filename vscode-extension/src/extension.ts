import * as vscode from 'vscode';
import { KubeAIOpsClient } from './api/client';
import { StatusBarManager } from './views/statusBar';
import { IncidentsViewManager } from './views/incidentsView';
import { DiagnosticsPanel } from './views/diagnosticsPanel';
import { registerDiagnoseCommand } from './commands/diagnose';
import { registerIncidentCommands, registerTreeItemCommands } from './commands/viewIncident';
import { IncidentNotifier } from './notifications/incidentNotifier';

/**
 * KubeAI-Ops VS Code Extension
 *
 * Provides IDE integration for incident management and AI-powered diagnostics.
 *
 * Features:
 * - Status bar showing incident count with severity coloring
 * - Tree view of active incidents grouped by severity
 * - Webview panel for AI diagnostic analysis
 * - Commands for diagnosing services and managing incidents
 * - Desktop notifications for new incidents
 * - Real-time updates via WebSocket
 */

let client: KubeAIOpsClient;
let statusBar: StatusBarManager;
let incidentsView: IncidentsViewManager;
let notifier: IncidentNotifier;
let outputChannel: vscode.OutputChannel;

/**
 * Extension activation
 */
export async function activate(context: vscode.ExtensionContext): Promise<void> {
    console.log('KubeAI-Ops extension is now active');

    // Create output channel for logging
    outputChannel = vscode.window.createOutputChannel('KubeAI-Ops');
    context.subscriptions.push(outputChannel);

    outputChannel.appendLine(`[${new Date().toISOString()}] KubeAI-Ops extension activated`);

    try {
        // Initialize API client
        client = new KubeAIOpsClient(context, outputChannel);
        context.subscriptions.push(client);

        // Initialize status bar
        statusBar = new StatusBarManager(client, context);
        context.subscriptions.push(statusBar);

        // Initialize incidents tree view
        incidentsView = new IncidentsViewManager(client, context);
        context.subscriptions.push(incidentsView);

        // Initialize notifications
        notifier = new IncidentNotifier(client, context);
        context.subscriptions.push(notifier);

        // Register commands
        registerDiagnoseCommand(context, client);
        registerIncidentCommands(context, client, incidentsView);
        registerTreeItemCommands(context, client);

        // Register additional utility commands
        registerUtilityCommands(context);

        // Connect WebSocket for real-time updates
        await connectWithRetry(context);

        // Initial data load
        await refreshAll();

        // Start auto-refresh
        statusBar.startAutoRefresh();

        outputChannel.appendLine(`[${new Date().toISOString()}] KubeAI-Ops extension initialization complete`);

        // Show welcome message on first install
        showWelcomeMessage(context);

    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        outputChannel.appendLine(`[${new Date().toISOString()}] ERROR: Initialization failed - ${errorMessage}`);
        vscode.window.showErrorMessage(`KubeAI-Ops: Failed to initialize - ${errorMessage}`);
    }
}

/**
 * Connect to WebSocket with retry logic
 */
async function connectWithRetry(context: vscode.ExtensionContext): Promise<void> {
    const config = vscode.workspace.getConfiguration('kubeai-ops');

    // Only connect if WebSocket is enabled
    if (!config.get<boolean>('enableWebSocket', true)) {
        outputChannel.appendLine(`[${new Date().toISOString()}] WebSocket disabled in configuration`);
        return;
    }

    try {
        await client.connectWebSocket();
    } catch (error) {
        outputChannel.appendLine(`[${new Date().toISOString()}] WebSocket connection failed, will retry`);
    }
}

/**
 * Refresh all views
 */
async function refreshAll(): Promise<void> {
    try {
        await Promise.all([
            statusBar.refresh(),
            incidentsView.refresh()
        ]);
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        outputChannel.appendLine(`[${new Date().toISOString()}] Refresh failed: ${errorMessage}`);
    }
}

/**
 * Register utility commands
 */
function registerUtilityCommands(context: vscode.ExtensionContext): void {
    // Show output channel
    context.subscriptions.push(
        vscode.commands.registerCommand('kubeai-ops.showOutput', () => {
            outputChannel.show();
        })
    );

    // Test connection
    context.subscriptions.push(
        vscode.commands.registerCommand('kubeai-ops.testConnection', async () => {
            await testConnection();
        })
    );

    // Refresh all
    context.subscriptions.push(
        vscode.commands.registerCommand('kubeai-ops.refreshAll', async () => {
            await vscode.window.withProgress(
                {
                    location: vscode.ProgressLocation.Notification,
                    title: 'Refreshing KubeAI-Ops...',
                    cancellable: false
                },
                async () => {
                    await refreshAll();
                }
            );
        })
    );

    // Show quick summary
    context.subscriptions.push(
        vscode.commands.registerCommand('kubeai-ops.showSummary', async () => {
            await statusBar.showQuickSummary();
        })
    );
}

/**
 * Test API connection
 */
async function testConnection(): Promise<void> {
    await vscode.window.withProgress(
        {
            location: vscode.ProgressLocation.Notification,
            title: 'Testing KubeAI-Ops connection...',
            cancellable: false
        },
        async () => {
            const isHealthy = await client.healthCheck();

            if (isHealthy) {
                vscode.window.showInformationMessage('KubeAI-Ops: Connection successful!');
                outputChannel.appendLine(`[${new Date().toISOString()}] Connection test: SUCCESS`);
            } else {
                vscode.window.showErrorMessage(
                    'KubeAI-Ops: Connection failed. Please check your settings.',
                    'Open Settings'
                ).then((action) => {
                    if (action === 'Open Settings') {
                        vscode.commands.executeCommand('kubeai-ops.configureSettings');
                    }
                });
                outputChannel.appendLine(`[${new Date().toISOString()}] Connection test: FAILED`);
            }
        }
    );
}

/**
 * Show welcome message on first install
 */
function showWelcomeMessage(context: vscode.ExtensionContext): void {
    const hasShownWelcome = context.globalState.get<boolean>('kubeai-ops.welcomeShown', false);

    if (!hasShownWelcome) {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const apiKey = config.get<string>('apiKey', '');

        if (!apiKey) {
            vscode.window.showInformationMessage(
                'Welcome to KubeAI-Ops! Configure your API settings to get started.',
                'Configure Now',
                'Later'
            ).then((action) => {
                if (action === 'Configure Now') {
                    vscode.commands.executeCommand('kubeai-ops.configureSettings');
                }
            });
        } else {
            vscode.window.showInformationMessage(
                'KubeAI-Ops is now active. View incidents in the sidebar or use the command palette.'
            );
        }

        context.globalState.update('kubeai-ops.welcomeShown', true);
    }
}

/**
 * Extension deactivation
 */
export function deactivate(): void {
    console.log('KubeAI-Ops extension deactivated');

    // Clean up diagnostics panel
    if (DiagnosticsPanel.currentPanel) {
        DiagnosticsPanel.currentPanel.dispose();
    }

    // Stop auto-refresh
    if (statusBar) {
        statusBar.stopAutoRefresh();
    }

    // Disconnect WebSocket
    if (client) {
        client.disconnectWebSocket();
    }

    if (outputChannel) {
        outputChannel.appendLine(`[${new Date().toISOString()}] KubeAI-Ops extension deactivated`);
    }
}
