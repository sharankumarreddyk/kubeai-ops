import * as vscode from 'vscode';
import { KubeAIOpsClient, DiagnosticResult, Incident, Recommendation, CodeLocation } from '../api/client';

/**
 * Webview panel for displaying AI diagnostic analysis
 */
export class DiagnosticsPanel implements vscode.Disposable {
    public static currentPanel: DiagnosticsPanel | undefined;

    private readonly _panel: vscode.WebviewPanel;
    private _disposables: vscode.Disposable[] = [];
    private _currentDiagnostics: DiagnosticResult | null = null;
    private _currentIncident: Incident | null = null;

    private constructor(
        panel: vscode.WebviewPanel,
        private readonly client: KubeAIOpsClient,
        private readonly extensionUri: vscode.Uri
    ) {
        this._panel = panel;

        // Set initial content
        this._panel.webview.html = this._getLoadingHtml();

        // Handle messages from the webview
        this._panel.webview.onDidReceiveMessage(
            message => this._handleMessage(message),
            null,
            this._disposables
        );

        // Handle panel disposal
        this._panel.onDidDispose(
            () => this.dispose(),
            null,
            this._disposables
        );
    }

    /**
     * Create or show the diagnostics panel
     */
    public static createOrShow(
        client: KubeAIOpsClient,
        extensionUri: vscode.Uri
    ): DiagnosticsPanel {
        const column = vscode.window.activeTextEditor
            ? vscode.window.activeTextEditor.viewColumn
            : undefined;

        // If panel already exists, show it
        if (DiagnosticsPanel.currentPanel) {
            DiagnosticsPanel.currentPanel._panel.reveal(column);
            return DiagnosticsPanel.currentPanel;
        }

        // Create new panel
        const panel = vscode.window.createWebviewPanel(
            'kubeai-ops.diagnostics',
            'KubeAI-Ops Diagnostics',
            column || vscode.ViewColumn.One,
            {
                enableScripts: true,
                retainContextWhenHidden: true,
                localResourceRoots: [
                    vscode.Uri.joinPath(extensionUri, 'media')
                ]
            }
        );

        DiagnosticsPanel.currentPanel = new DiagnosticsPanel(panel, client, extensionUri);
        return DiagnosticsPanel.currentPanel;
    }

    /**
     * Load diagnostics for an incident
     */
    public async loadIncidentDiagnostics(incident: Incident): Promise<void> {
        this._currentIncident = incident;
        this._panel.title = `Diagnostics: ${incident.title}`;
        this._panel.webview.html = this._getLoadingHtml();

        try {
            const diagnostics = await this.client.getDiagnostics(incident.id);
            this._currentDiagnostics = diagnostics;
            this._panel.webview.html = this._getDiagnosticsHtml(incident, diagnostics);
        } catch (error) {
            const errorMessage = error instanceof Error ? error.message : 'Unknown error';
            this._panel.webview.html = this._getErrorHtml(errorMessage);
        }
    }

    /**
     * Load diagnostics for a service
     */
    public async loadServiceDiagnostics(serviceName: string, namespace?: string): Promise<void> {
        this._currentIncident = null;
        this._panel.title = `Diagnostics: ${serviceName}`;
        this._panel.webview.html = this._getLoadingHtml();

        try {
            const diagnostics = await this.client.diagnoseService(serviceName, namespace);
            this._currentDiagnostics = diagnostics;
            this._panel.webview.html = this._getServiceDiagnosticsHtml(serviceName, diagnostics);
        } catch (error) {
            const errorMessage = error instanceof Error ? error.message : 'Unknown error';
            this._panel.webview.html = this._getErrorHtml(errorMessage);
        }
    }

    private async _handleMessage(message: { command: string; recommendationId?: string; location?: CodeLocation }): Promise<void> {
        switch (message.command) {
            case 'applyFix':
                if (message.recommendationId && this._currentDiagnostics) {
                    await this._applyFix(message.recommendationId);
                }
                break;

            case 'viewLogs':
                vscode.commands.executeCommand('kubeai-ops.openDashboard');
                break;

            case 'ignore':
                this._panel.dispose();
                break;

            case 'openFile':
                if (message.location) {
                    await this._openCodeLocation(message.location);
                }
                break;

            case 'refresh':
                if (this._currentIncident) {
                    await this.loadIncidentDiagnostics(this._currentIncident);
                }
                break;

            case 'acknowledge':
                if (this._currentIncident) {
                    await this._acknowledgeIncident();
                }
                break;

            case 'resolve':
                if (this._currentIncident) {
                    await this._resolveIncident();
                }
                break;
        }
    }

    private async _applyFix(recommendationId: string): Promise<void> {
        if (!this._currentDiagnostics) {return;}

        const recommendation = this._currentDiagnostics.recommendations.find(
            r => r.id === recommendationId
        );

        if (!recommendation) {
            vscode.window.showErrorMessage('Recommendation not found');
            return;
        }

        const confirm = await vscode.window.showWarningMessage(
            `Apply fix: ${recommendation.title}?`,
            { modal: true },
            'Apply'
        );

        if (confirm !== 'Apply') {return;}

        try {
            const result = await this.client.applyFix(
                this._currentDiagnostics.incidentId,
                recommendationId
            );

            if (result.success) {
                vscode.window.showInformationMessage(`Fix applied: ${result.message}`);
                // Refresh diagnostics
                if (this._currentIncident) {
                    await this.loadIncidentDiagnostics(this._currentIncident);
                }
            } else {
                vscode.window.showErrorMessage(`Failed to apply fix: ${result.message}`);
            }
        } catch (error) {
            const errorMessage = error instanceof Error ? error.message : 'Unknown error';
            vscode.window.showErrorMessage(`Error applying fix: ${errorMessage}`);
        }
    }

    private async _openCodeLocation(location: CodeLocation): Promise<void> {
        try {
            // Try to find the file in the workspace
            const files = await vscode.workspace.findFiles(`**/${location.file}`, null, 1);

            if (files.length > 0) {
                const document = await vscode.workspace.openTextDocument(files[0]);
                const editor = await vscode.window.showTextDocument(document);

                // Navigate to the line
                const line = Math.max(0, location.line - 1);
                const position = new vscode.Position(line, location.column || 0);
                editor.selection = new vscode.Selection(position, position);
                editor.revealRange(
                    new vscode.Range(position, position),
                    vscode.TextEditorRevealType.InCenter
                );
            } else {
                vscode.window.showWarningMessage(`File not found: ${location.file}`);
            }
        } catch (error) {
            const errorMessage = error instanceof Error ? error.message : 'Unknown error';
            vscode.window.showErrorMessage(`Error opening file: ${errorMessage}`);
        }
    }

    private async _acknowledgeIncident(): Promise<void> {
        if (!this._currentIncident) {return;}

        try {
            await this.client.acknowledgeIncident(this._currentIncident.id);
            vscode.window.showInformationMessage('Incident acknowledged');
            vscode.commands.executeCommand('kubeai-ops.refreshIncidents');
        } catch (error) {
            const errorMessage = error instanceof Error ? error.message : 'Unknown error';
            vscode.window.showErrorMessage(`Error acknowledging incident: ${errorMessage}`);
        }
    }

    private async _resolveIncident(): Promise<void> {
        if (!this._currentIncident) {return;}

        const resolution = await vscode.window.showInputBox({
            prompt: 'Enter resolution notes (optional)',
            placeHolder: 'How was this incident resolved?'
        });

        try {
            await this.client.resolveIncident(this._currentIncident.id, resolution);
            vscode.window.showInformationMessage('Incident resolved');
            vscode.commands.executeCommand('kubeai-ops.refreshIncidents');
            this._panel.dispose();
        } catch (error) {
            const errorMessage = error instanceof Error ? error.message : 'Unknown error';
            vscode.window.showErrorMessage(`Error resolving incident: ${errorMessage}`);
        }
    }

    private _getLoadingHtml(): string {
        return `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Loading...</title>
    <style>
        ${this._getBaseStyles()}
        .loading {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            height: 100vh;
        }
        .spinner {
            width: 50px;
            height: 50px;
            border: 3px solid var(--vscode-editor-background);
            border-top: 3px solid var(--vscode-progressBar-background);
            border-radius: 50%;
            animation: spin 1s linear infinite;
        }
        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
    </style>
</head>
<body>
    <div class="loading">
        <div class="spinner"></div>
        <p>Analyzing incident...</p>
    </div>
</body>
</html>`;
    }

    private _getErrorHtml(error: string): string {
        return `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Error</title>
    <style>
        ${this._getBaseStyles()}
        .error-container {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            height: 100vh;
            text-align: center;
        }
        .error-icon {
            font-size: 48px;
            color: var(--vscode-errorForeground);
        }
        .error-message {
            margin-top: 16px;
            color: var(--vscode-errorForeground);
        }
    </style>
</head>
<body>
    <div class="error-container">
        <div class="error-icon">&#x26A0;</div>
        <h2>Failed to load diagnostics</h2>
        <p class="error-message">${this._escapeHtml(error)}</p>
        <button onclick="vscode.postMessage({ command: 'refresh' })">Retry</button>
    </div>
    <script>
        const vscode = acquireVsCodeApi();
    </script>
</body>
</html>`;
    }

    private _getDiagnosticsHtml(incident: Incident, diagnostics: DiagnosticResult): string {
        return `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Diagnostics: ${this._escapeHtml(incident.title)}</title>
    <style>
        ${this._getBaseStyles()}
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <header class="header">
            <div class="incident-badge severity-${incident.severity}">${incident.severity.toUpperCase()}</div>
            <h1>${this._escapeHtml(incident.title)}</h1>
            <div class="incident-meta">
                <span class="meta-item">
                    <span class="meta-label">Service:</span> ${this._escapeHtml(incident.service)}
                </span>
                <span class="meta-item">
                    <span class="meta-label">Namespace:</span> ${this._escapeHtml(incident.namespace)}
                </span>
                <span class="meta-item">
                    <span class="meta-label">Status:</span> ${this._escapeHtml(incident.status)}
                </span>
            </div>
            <div class="actions">
                ${incident.status === 'firing' ? `
                    <button onclick="vscode.postMessage({ command: 'acknowledge' })">Acknowledge</button>
                ` : ''}
                <button onclick="vscode.postMessage({ command: 'resolve' })">Resolve</button>
                <button class="secondary" onclick="vscode.postMessage({ command: 'refresh' })">Refresh</button>
            </div>
        </header>

        <!-- Root Cause Analysis -->
        <section class="section">
            <h2>Root Cause Analysis</h2>
            <div class="root-cause">
                <div class="confidence-bar">
                    <div class="confidence-fill" style="width: ${diagnostics.rootCause.confidence}%"></div>
                    <span class="confidence-label">${diagnostics.rootCause.confidence}% confidence</span>
                </div>
                <div class="root-cause-category">${this._escapeHtml(diagnostics.rootCause.category)}</div>
                <p class="root-cause-summary">${this._escapeHtml(diagnostics.rootCause.summary)}</p>
                <div class="root-cause-details">${this._escapeHtml(diagnostics.rootCause.details)}</div>

                ${diagnostics.rootCause.evidence.length > 0 ? `
                    <div class="evidence-section">
                        <h3>Evidence</h3>
                        ${diagnostics.rootCause.evidence.map(e => `
                            <div class="evidence-item">
                                <span class="evidence-type">${e.type}</span>
                                <span class="evidence-source">${this._escapeHtml(e.source)}</span>
                                <pre class="evidence-content">${this._escapeHtml(e.content)}</pre>
                            </div>
                        `).join('')}
                    </div>
                ` : ''}
            </div>
        </section>

        <!-- Recommendations -->
        <section class="section">
            <h2>Recommendations</h2>
            <div class="recommendations">
                ${this._getRecommendationsHtml(diagnostics.recommendations)}
            </div>
        </section>

        <!-- Affected Components -->
        ${diagnostics.affectedComponents.length > 0 ? `
            <section class="section">
                <h2>Affected Components</h2>
                <div class="components">
                    ${diagnostics.affectedComponents.map(c => `
                        <div class="component-item">
                            <span class="component-type">${c.type}</span>
                            <span class="component-name">${this._escapeHtml(c.name)}</span>
                            <span class="component-status status-${c.status.toLowerCase()}">${c.status}</span>
                        </div>
                    `).join('')}
                </div>
            </section>
        ` : ''}

        <!-- Recent Logs -->
        ${diagnostics.logs.length > 0 ? `
            <section class="section">
                <h2>Recent Logs</h2>
                <div class="logs">
                    ${diagnostics.logs.slice(0, 20).map(log => `
                        <div class="log-entry log-${log.level}">
                            <span class="log-time">${new Date(log.timestamp).toLocaleTimeString()}</span>
                            <span class="log-level">${log.level}</span>
                            <span class="log-source">${this._escapeHtml(log.source)}</span>
                            <span class="log-message">${this._escapeHtml(log.message)}</span>
                        </div>
                    `).join('')}
                </div>
                <button class="secondary" onclick="vscode.postMessage({ command: 'viewLogs' })">View All Logs</button>
            </section>
        ` : ''}
    </div>

    <script>
        const vscode = acquireVsCodeApi();
    </script>
</body>
</html>`;
    }

    private _getServiceDiagnosticsHtml(serviceName: string, diagnostics: DiagnosticResult): string {
        return `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Service Diagnostics: ${this._escapeHtml(serviceName)}</title>
    <style>
        ${this._getBaseStyles()}
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <h1>Service Diagnostics: ${this._escapeHtml(serviceName)}</h1>
            <p class="subtitle">AI-powered analysis of service health</p>
        </header>

        <!-- Root Cause / Analysis -->
        <section class="section">
            <h2>Analysis</h2>
            <div class="root-cause">
                <div class="confidence-bar">
                    <div class="confidence-fill" style="width: ${diagnostics.rootCause.confidence}%"></div>
                    <span class="confidence-label">${diagnostics.rootCause.confidence}% confidence</span>
                </div>
                <p class="root-cause-summary">${this._escapeHtml(diagnostics.rootCause.summary)}</p>
                <div class="root-cause-details">${this._escapeHtml(diagnostics.rootCause.details)}</div>
            </div>
        </section>

        <!-- Recommendations -->
        <section class="section">
            <h2>Recommendations</h2>
            <div class="recommendations">
                ${this._getRecommendationsHtml(diagnostics.recommendations)}
            </div>
        </section>

        <!-- Affected Components -->
        ${diagnostics.affectedComponents.length > 0 ? `
            <section class="section">
                <h2>Components</h2>
                <div class="components">
                    ${diagnostics.affectedComponents.map(c => `
                        <div class="component-item">
                            <span class="component-type">${c.type}</span>
                            <span class="component-name">${this._escapeHtml(c.name)}</span>
                            <span class="component-status status-${c.status.toLowerCase()}">${c.status}</span>
                        </div>
                    `).join('')}
                </div>
            </section>
        ` : ''}
    </div>

    <script>
        const vscode = acquireVsCodeApi();
    </script>
</body>
</html>`;
    }

    private _getRecommendationsHtml(recommendations: Recommendation[]): string {
        if (recommendations.length === 0) {
            return '<p class="no-data">No recommendations available</p>';
        }

        return recommendations.map(rec => `
            <div class="recommendation priority-${rec.priority}">
                <div class="recommendation-header">
                    <span class="recommendation-type type-${rec.type}">${rec.type}</span>
                    <span class="recommendation-priority">${rec.priority}</span>
                    ${rec.automated ? '<span class="badge automated">Automated</span>' : ''}
                </div>
                <h3 class="recommendation-title">${this._escapeHtml(rec.title)}</h3>
                <p class="recommendation-description">${this._escapeHtml(rec.description)}</p>
                ${rec.command ? `<pre class="recommendation-command">${this._escapeHtml(rec.command)}</pre>` : ''}
                ${rec.codeLocation ? `
                    <a href="#" class="code-link" onclick="vscode.postMessage({ command: 'openFile', location: ${JSON.stringify(rec.codeLocation)} }); return false;">
                        ${this._escapeHtml(rec.codeLocation.file)}:${rec.codeLocation.line}
                    </a>
                ` : ''}
                <div class="recommendation-actions">
                    ${rec.automated ? `
                        <button onclick="vscode.postMessage({ command: 'applyFix', recommendationId: '${rec.id}' })">
                            Apply Fix
                        </button>
                    ` : ''}
                    <button class="secondary" onclick="vscode.postMessage({ command: 'viewLogs' })">View Logs</button>
                    <button class="tertiary" onclick="vscode.postMessage({ command: 'ignore' })">Ignore</button>
                </div>
            </div>
        `).join('');
    }

    private _getBaseStyles(): string {
        return `
            * {
                box-sizing: border-box;
            }
            body {
                font-family: var(--vscode-font-family);
                font-size: var(--vscode-font-size);
                color: var(--vscode-foreground);
                background-color: var(--vscode-editor-background);
                margin: 0;
                padding: 16px;
            }
            .container {
                max-width: 900px;
                margin: 0 auto;
            }
            .header {
                margin-bottom: 24px;
                padding-bottom: 16px;
                border-bottom: 1px solid var(--vscode-panel-border);
            }
            h1 {
                margin: 8px 0;
                font-size: 24px;
                font-weight: 600;
            }
            h2 {
                font-size: 18px;
                font-weight: 600;
                margin: 0 0 16px 0;
            }
            h3 {
                font-size: 14px;
                font-weight: 600;
                margin: 8px 0;
            }
            .subtitle {
                color: var(--vscode-descriptionForeground);
                margin: 0;
            }
            .section {
                margin-bottom: 32px;
            }
            button {
                background-color: var(--vscode-button-background);
                color: var(--vscode-button-foreground);
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                cursor: pointer;
                font-size: 13px;
                margin-right: 8px;
            }
            button:hover {
                background-color: var(--vscode-button-hoverBackground);
            }
            button.secondary {
                background-color: var(--vscode-button-secondaryBackground);
                color: var(--vscode-button-secondaryForeground);
            }
            button.secondary:hover {
                background-color: var(--vscode-button-secondaryHoverBackground);
            }
            button.tertiary {
                background-color: transparent;
                color: var(--vscode-foreground);
                border: 1px solid var(--vscode-panel-border);
            }
            .incident-badge {
                display: inline-block;
                padding: 4px 12px;
                border-radius: 4px;
                font-size: 12px;
                font-weight: 600;
                text-transform: uppercase;
            }
            .severity-critical { background-color: #dc3545; color: white; }
            .severity-high { background-color: #fd7e14; color: white; }
            .severity-medium { background-color: #ffc107; color: black; }
            .severity-low { background-color: #6c757d; color: white; }
            .incident-meta {
                margin-top: 12px;
                display: flex;
                gap: 24px;
                color: var(--vscode-descriptionForeground);
            }
            .meta-label {
                font-weight: 600;
            }
            .actions {
                margin-top: 16px;
            }
            .confidence-bar {
                height: 24px;
                background-color: var(--vscode-input-background);
                border-radius: 4px;
                position: relative;
                overflow: hidden;
                margin-bottom: 12px;
            }
            .confidence-fill {
                height: 100%;
                background: linear-gradient(90deg, #28a745, #20c997);
                transition: width 0.3s ease;
            }
            .confidence-label {
                position: absolute;
                right: 8px;
                top: 50%;
                transform: translateY(-50%);
                font-size: 12px;
                font-weight: 600;
            }
            .root-cause-category {
                display: inline-block;
                padding: 2px 8px;
                background-color: var(--vscode-badge-background);
                color: var(--vscode-badge-foreground);
                border-radius: 4px;
                font-size: 12px;
                margin-bottom: 8px;
            }
            .root-cause-summary {
                font-size: 16px;
                font-weight: 500;
                margin: 8px 0;
            }
            .root-cause-details {
                color: var(--vscode-descriptionForeground);
                line-height: 1.6;
            }
            .evidence-section {
                margin-top: 16px;
                padding-top: 16px;
                border-top: 1px solid var(--vscode-panel-border);
            }
            .evidence-item {
                margin-bottom: 12px;
                padding: 8px;
                background-color: var(--vscode-input-background);
                border-radius: 4px;
            }
            .evidence-type {
                display: inline-block;
                padding: 2px 6px;
                background-color: var(--vscode-badge-background);
                color: var(--vscode-badge-foreground);
                border-radius: 3px;
                font-size: 11px;
                margin-right: 8px;
            }
            .evidence-source {
                color: var(--vscode-descriptionForeground);
                font-size: 12px;
            }
            .evidence-content {
                margin: 8px 0 0 0;
                padding: 8px;
                background-color: var(--vscode-editor-background);
                border-radius: 4px;
                font-family: var(--vscode-editor-font-family);
                font-size: 12px;
                overflow-x: auto;
            }
            .recommendation {
                padding: 16px;
                margin-bottom: 12px;
                background-color: var(--vscode-input-background);
                border-radius: 8px;
                border-left: 4px solid var(--vscode-panel-border);
            }
            .recommendation.priority-immediate { border-left-color: #dc3545; }
            .recommendation.priority-high { border-left-color: #fd7e14; }
            .recommendation.priority-medium { border-left-color: #ffc107; }
            .recommendation.priority-low { border-left-color: #6c757d; }
            .recommendation-header {
                display: flex;
                align-items: center;
                gap: 8px;
                margin-bottom: 8px;
            }
            .recommendation-type {
                padding: 2px 8px;
                border-radius: 4px;
                font-size: 11px;
                font-weight: 600;
                text-transform: uppercase;
            }
            .type-fix { background-color: #28a745; color: white; }
            .type-investigate { background-color: #17a2b8; color: white; }
            .type-monitor { background-color: #6f42c1; color: white; }
            .type-scale { background-color: #fd7e14; color: white; }
            .recommendation-priority {
                color: var(--vscode-descriptionForeground);
                font-size: 11px;
                text-transform: uppercase;
            }
            .badge {
                padding: 2px 6px;
                border-radius: 3px;
                font-size: 10px;
                text-transform: uppercase;
            }
            .badge.automated {
                background-color: #28a745;
                color: white;
            }
            .recommendation-title {
                margin: 0 0 8px 0;
            }
            .recommendation-description {
                color: var(--vscode-descriptionForeground);
                margin: 0 0 12px 0;
                line-height: 1.5;
            }
            .recommendation-command {
                padding: 8px 12px;
                background-color: var(--vscode-editor-background);
                border-radius: 4px;
                font-family: var(--vscode-editor-font-family);
                font-size: 12px;
                margin: 8px 0;
                overflow-x: auto;
            }
            .code-link {
                color: var(--vscode-textLink-foreground);
                font-family: var(--vscode-editor-font-family);
                font-size: 12px;
                text-decoration: none;
            }
            .code-link:hover {
                text-decoration: underline;
            }
            .recommendation-actions {
                margin-top: 12px;
            }
            .component-item {
                display: flex;
                align-items: center;
                padding: 8px 12px;
                background-color: var(--vscode-input-background);
                border-radius: 4px;
                margin-bottom: 8px;
            }
            .component-type {
                padding: 2px 8px;
                background-color: var(--vscode-badge-background);
                color: var(--vscode-badge-foreground);
                border-radius: 3px;
                font-size: 11px;
                margin-right: 12px;
            }
            .component-name {
                flex: 1;
                font-weight: 500;
            }
            .component-status {
                padding: 2px 8px;
                border-radius: 3px;
                font-size: 11px;
                text-transform: uppercase;
            }
            .status-healthy { background-color: #28a745; color: white; }
            .status-degraded { background-color: #ffc107; color: black; }
            .status-unhealthy { background-color: #dc3545; color: white; }
            .logs {
                max-height: 400px;
                overflow-y: auto;
                font-family: var(--vscode-editor-font-family);
                font-size: 12px;
            }
            .log-entry {
                display: grid;
                grid-template-columns: 100px 60px 150px 1fr;
                gap: 8px;
                padding: 4px 8px;
                border-bottom: 1px solid var(--vscode-panel-border);
            }
            .log-entry:hover {
                background-color: var(--vscode-list-hoverBackground);
            }
            .log-time {
                color: var(--vscode-descriptionForeground);
            }
            .log-level {
                font-weight: 600;
                text-transform: uppercase;
            }
            .log-error .log-level { color: #dc3545; }
            .log-warn .log-level { color: #ffc107; }
            .log-info .log-level { color: #17a2b8; }
            .log-debug .log-level { color: #6c757d; }
            .log-source {
                color: var(--vscode-descriptionForeground);
            }
            .log-message {
                word-break: break-word;
            }
            .no-data {
                color: var(--vscode-descriptionForeground);
                font-style: italic;
            }
        `;
    }

    private _escapeHtml(text: string): string {
        const div = {
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#039;'
        };
        return text.replace(/[&<>"']/g, char => div[char as keyof typeof div]);
    }

    public dispose(): void {
        DiagnosticsPanel.currentPanel = undefined;

        this._panel.dispose();

        while (this._disposables.length) {
            const disposable = this._disposables.pop();
            if (disposable) {
                disposable.dispose();
            }
        }
    }
}
