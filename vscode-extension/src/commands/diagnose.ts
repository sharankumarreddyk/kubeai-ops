import * as vscode from 'vscode';
import * as path from 'path';
import { KubeAIOpsClient } from '../api/client';
import { DiagnosticsPanel } from '../views/diagnosticsPanel';

/**
 * Service detection patterns for different project types
 */
interface ServicePattern {
    files: string[];
    nameExtractor: (content: string, filename: string) => string | null;
}

const servicePatterns: Record<string, ServicePattern> = {
    kubernetes: {
        files: ['deployment.yaml', 'deployment.yml', 'service.yaml', 'service.yml'],
        nameExtractor: (content) => {
            const match = content.match(/name:\s*["']?([a-zA-Z0-9-]+)["']?/);
            return match ? match[1] : null;
        }
    },
    docker: {
        files: ['docker-compose.yaml', 'docker-compose.yml', 'Dockerfile'],
        nameExtractor: (content, filename) => {
            if (filename.includes('Dockerfile')) {
                // Try to get service name from parent directory
                return null;
            }
            const match = content.match(/services:\s*\n\s+([a-zA-Z0-9-]+):/);
            return match ? match[1] : null;
        }
    },
    package: {
        files: ['package.json', 'pom.xml', 'build.gradle', 'go.mod', 'Cargo.toml'],
        nameExtractor: (content, filename) => {
            if (filename === 'package.json') {
                const match = content.match(/"name":\s*"([^"]+)"/);
                return match ? match[1] : null;
            }
            if (filename === 'pom.xml') {
                const match = content.match(/<artifactId>([^<]+)<\/artifactId>/);
                return match ? match[1] : null;
            }
            if (filename === 'go.mod') {
                const match = content.match(/module\s+([^\s]+)/);
                if (match) {
                    const parts = match[1].split('/');
                    return parts[parts.length - 1];
                }
            }
            return null;
        }
    }
};

/**
 * Register the diagnose command
 */
export function registerDiagnoseCommand(
    context: vscode.ExtensionContext,
    client: KubeAIOpsClient
): void {
    const command = vscode.commands.registerCommand(
        'kubeai-ops.diagnose',
        async () => {
            try {
                await executeDiagnoseCommand(context, client);
            } catch (error) {
                const errorMessage = error instanceof Error ? error.message : 'Unknown error';
                vscode.window.showErrorMessage(`Failed to diagnose service: ${errorMessage}`);
            }
        }
    );

    context.subscriptions.push(command);
}

/**
 * Execute the diagnose command
 */
async function executeDiagnoseCommand(
    context: vscode.ExtensionContext,
    client: KubeAIOpsClient
): Promise<void> {
    // First, try to detect the service from the currently open file
    const activeEditor = vscode.window.activeTextEditor;
    let detectedService: string | null = null;
    let detectedFromFile = false;

    if (activeEditor) {
        detectedService = await detectServiceFromFile(activeEditor.document);
        if (detectedService) {
            detectedFromFile = true;
        }
    }

    // If no service detected, try to detect from workspace
    if (!detectedService) {
        detectedService = await detectServiceFromWorkspace();
    }

    // Prompt user to confirm or enter service name
    const serviceName = await promptForServiceName(detectedService, detectedFromFile);

    if (!serviceName) {
        return; // User cancelled
    }

    // Get namespace
    const config = vscode.workspace.getConfiguration('kubeai-ops');
    const defaultNamespace = config.get<string>('namespace', 'default');

    const namespace = await vscode.window.showInputBox({
        prompt: 'Enter Kubernetes namespace',
        value: defaultNamespace,
        placeHolder: 'default'
    });

    if (!namespace) {
        return; // User cancelled
    }

    // Show progress while diagnosing
    await vscode.window.withProgress(
        {
            location: vscode.ProgressLocation.Notification,
            title: `Diagnosing ${serviceName}...`,
            cancellable: false
        },
        async (progress) => {
            progress.report({ message: 'Connecting to KubeAI-Ops API...' });

            // Create or show diagnostics panel
            const panel = DiagnosticsPanel.createOrShow(client, context.extensionUri);

            progress.report({ message: 'Running AI analysis...' });

            // Load diagnostics
            await panel.loadServiceDiagnostics(serviceName, namespace);
        }
    );
}

/**
 * Detect service name from the current file
 */
async function detectServiceFromFile(document: vscode.TextDocument): Promise<string | null> {
    const filename = path.basename(document.fileName);
    const content = document.getText();

    // Check each pattern type
    for (const [, pattern] of Object.entries(servicePatterns)) {
        if (pattern.files.some(f => filename.toLowerCase().includes(f.toLowerCase()) || f.includes(filename))) {
            const name = pattern.nameExtractor(content, filename);
            if (name) {
                return name;
            }
        }
    }

    // Try to detect from file path (common patterns like /services/my-service/)
    const filePath = document.fileName;
    const servicesMatch = filePath.match(/[/\\]services[/\\]([a-zA-Z0-9-]+)[/\\]/);
    if (servicesMatch) {
        return servicesMatch[1];
    }

    // Try parent directory name as service name
    const parentDir = path.basename(path.dirname(document.fileName));
    if (parentDir && !['src', 'lib', 'app', 'dist', 'build'].includes(parentDir)) {
        // Check if this looks like a service directory
        const workspaceFolder = vscode.workspace.getWorkspaceFolder(document.uri);
        if (workspaceFolder) {
            const relPath = path.relative(workspaceFolder.uri.fsPath, document.fileName);
            // If we're not too deep in the directory tree, use parent as service name
            if (relPath.split(path.sep).length <= 4) {
                return parentDir;
            }
        }
    }

    return null;
}

/**
 * Detect service name from workspace files
 */
async function detectServiceFromWorkspace(): Promise<string | null> {
    const workspaceFolders = vscode.workspace.workspaceFolders;
    if (!workspaceFolders || workspaceFolders.length === 0) {
        return null;
    }

    const workspaceRoot = workspaceFolders[0].uri;

    // Check for package.json first (most common)
    try {
        const packageJsonUri = vscode.Uri.joinPath(workspaceRoot, 'package.json');
        const packageJson = await vscode.workspace.fs.readFile(packageJsonUri);
        const content = Buffer.from(packageJson).toString('utf8');
        const match = content.match(/"name":\s*"([^"]+)"/);
        if (match) {
            return match[1];
        }
    } catch {
        // File doesn't exist, continue
    }

    // Check for kubernetes files
    const kubeFiles = ['k8s', 'kubernetes', 'deploy', 'manifests'];
    for (const dir of kubeFiles) {
        try {
            const deploymentUri = vscode.Uri.joinPath(workspaceRoot, dir, 'deployment.yaml');
            const deployment = await vscode.workspace.fs.readFile(deploymentUri);
            const content = Buffer.from(deployment).toString('utf8');
            const match = content.match(/name:\s*["']?([a-zA-Z0-9-]+)["']?/);
            if (match) {
                return match[1];
            }
        } catch {
            // File doesn't exist, continue
        }
    }

    // Use workspace folder name as fallback
    return workspaceFolders[0].name;
}

/**
 * Prompt user to confirm or enter service name
 */
async function promptForServiceName(
    detectedService: string | null,
    detectedFromFile: boolean
): Promise<string | undefined> {
    if (detectedService) {
        const source = detectedFromFile ? 'current file' : 'workspace';
        const items: vscode.QuickPickItem[] = [
            {
                label: detectedService,
                description: `Detected from ${source}`,
                picked: true
            },
            {
                label: '$(edit) Enter different service name',
                description: 'Manually specify the service to diagnose'
            }
        ];

        const selected = await vscode.window.showQuickPick(items, {
            placeHolder: 'Select service to diagnose',
            title: 'KubeAI-Ops: Diagnose Service'
        });

        if (!selected) {
            return undefined;
        }

        if (selected.label === detectedService) {
            return detectedService;
        }
    }

    // Manual entry
    return await vscode.window.showInputBox({
        prompt: 'Enter the service name to diagnose',
        placeHolder: 'my-service',
        validateInput: (value) => {
            if (!value || value.trim().length === 0) {
                return 'Service name is required';
            }
            if (!/^[a-zA-Z0-9-]+$/.test(value)) {
                return 'Service name must contain only letters, numbers, and hyphens';
            }
            return null;
        }
    });
}

/**
 * Quick diagnose command for a specific service (used from other parts of the extension)
 */
export async function quickDiagnose(
    context: vscode.ExtensionContext,
    client: KubeAIOpsClient,
    serviceName: string,
    namespace?: string
): Promise<void> {
    const config = vscode.workspace.getConfiguration('kubeai-ops');
    const ns = namespace || config.get<string>('namespace', 'default');

    await vscode.window.withProgress(
        {
            location: vscode.ProgressLocation.Notification,
            title: `Diagnosing ${serviceName}...`,
            cancellable: false
        },
        async () => {
            const panel = DiagnosticsPanel.createOrShow(client, context.extensionUri);
            await panel.loadServiceDiagnostics(serviceName, ns);
        }
    );
}
