import * as vscode from 'vscode';
import axios, { AxiosInstance, AxiosError } from 'axios';
import WebSocket from 'ws';

// Type definitions for KubeAI-Ops API
export type IncidentSeverity = 'critical' | 'high' | 'medium' | 'low';
export type IncidentStatus = 'firing' | 'acknowledged' | 'resolved';

export interface Incident {
    id: string;
    title: string;
    description: string;
    severity: IncidentSeverity;
    status: IncidentStatus;
    service: string;
    namespace: string;
    createdAt: string;
    updatedAt: string;
    acknowledgedAt?: string;
    resolvedAt?: string;
    acknowledgedBy?: string;
    resolvedBy?: string;
    labels: Record<string, string>;
    annotations: Record<string, string>;
    alertCount: number;
}

export interface DiagnosticResult {
    incidentId: string;
    timestamp: string;
    rootCause: RootCause;
    affectedComponents: AffectedComponent[];
    recommendations: Recommendation[];
    logs: LogEntry[];
    metrics: MetricSnapshot[];
    relatedIncidents: string[];
}

export interface RootCause {
    summary: string;
    confidence: number;
    category: string;
    details: string;
    evidence: Evidence[];
}

export interface Evidence {
    type: 'log' | 'metric' | 'event' | 'trace';
    source: string;
    timestamp: string;
    content: string;
    relevance: number;
}

export interface AffectedComponent {
    name: string;
    type: 'pod' | 'service' | 'deployment' | 'node' | 'container';
    namespace: string;
    status: string;
    metrics: Record<string, number>;
}

export interface Recommendation {
    id: string;
    title: string;
    description: string;
    priority: 'immediate' | 'high' | 'medium' | 'low';
    type: 'fix' | 'investigate' | 'monitor' | 'scale';
    automated: boolean;
    command?: string;
    codeLocation?: CodeLocation;
}

export interface CodeLocation {
    file: string;
    line: number;
    column?: number;
    repository?: string;
    branch?: string;
}

export interface LogEntry {
    timestamp: string;
    level: 'error' | 'warn' | 'info' | 'debug';
    message: string;
    source: string;
    metadata: Record<string, string>;
}

export interface MetricSnapshot {
    name: string;
    value: number;
    unit: string;
    timestamp: string;
    labels: Record<string, string>;
}

export interface Service {
    name: string;
    namespace: string;
    type: string;
    status: 'healthy' | 'degraded' | 'unhealthy';
    replicas: {
        desired: number;
        ready: number;
        available: number;
    };
    lastDeployment?: string;
    incidentCount: number;
}

export interface ApiResponse<T> {
    data: T;
    meta: {
        timestamp: string;
        requestId: string;
    };
}

export interface PaginatedResponse<T> extends ApiResponse<T[]> {
    pagination: {
        page: number;
        pageSize: number;
        totalItems: number;
        totalPages: number;
    };
}

export interface WebSocketMessage {
    type: 'incident_created' | 'incident_updated' | 'incident_resolved' | 'diagnostic_complete';
    payload: unknown;
    timestamp: string;
}

// Event emitter for WebSocket events
type WebSocketEventHandler = (message: WebSocketMessage) => void;

/**
 * KubeAI-Ops API Client
 * Provides async TypeScript client for interacting with the KubeAI-Ops incident management API
 */
export class KubeAIOpsClient {
    private httpClient: AxiosInstance;
    private wsClient: WebSocket | null = null;
    private wsEventHandlers: Map<string, WebSocketEventHandler[]> = new Map();
    private reconnectAttempts = 0;
    private maxReconnectAttempts = 5;
    private reconnectDelay = 1000;
    private disposed = false;

    constructor(
        private readonly context: vscode.ExtensionContext,
        private readonly outputChannel: vscode.OutputChannel
    ) {
        this.httpClient = this.createHttpClient();

        // Listen for configuration changes
        vscode.workspace.onDidChangeConfiguration((e) => {
            if (e.affectsConfiguration('kubeai-ops.apiUrl') || e.affectsConfiguration('kubeai-ops.apiKey')) {
                this.httpClient = this.createHttpClient();
                this.reconnectWebSocket();
            }
        });
    }

    private createHttpClient(): AxiosInstance {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const apiUrl = config.get<string>('apiUrl', 'http://localhost:8080');
        const apiKey = config.get<string>('apiKey', '');

        const client = axios.create({
            baseURL: apiUrl,
            timeout: 30000,
            headers: {
                'Content-Type': 'application/json',
                ...(apiKey && { 'Authorization': `Bearer ${apiKey}` })
            }
        });

        // Request interceptor for logging
        client.interceptors.request.use(
            (request) => {
                this.log(`API Request: ${request.method?.toUpperCase()} ${request.url}`);
                return request;
            },
            (error) => {
                this.logError('Request error', error);
                return Promise.reject(error);
            }
        );

        // Response interceptor for error handling
        client.interceptors.response.use(
            (response) => {
                this.log(`API Response: ${response.status} ${response.config.url}`);
                return response;
            },
            (error: AxiosError) => {
                this.handleApiError(error);
                return Promise.reject(error);
            }
        );

        return client;
    }

    private handleApiError(error: AxiosError): void {
        if (error.response) {
            const status = error.response.status;
            const message = (error.response.data as { message?: string })?.message || error.message;

            switch (status) {
                case 401:
                    vscode.window.showErrorMessage('KubeAI-Ops: Authentication failed. Please check your API key.');
                    break;
                case 403:
                    vscode.window.showErrorMessage('KubeAI-Ops: Access denied. Insufficient permissions.');
                    break;
                case 404:
                    this.logError(`Resource not found: ${error.config?.url}`, error);
                    break;
                case 429:
                    vscode.window.showWarningMessage('KubeAI-Ops: Rate limit exceeded. Please try again later.');
                    break;
                case 500:
                case 502:
                case 503:
                    vscode.window.showErrorMessage(`KubeAI-Ops: Server error (${status}). ${message}`);
                    break;
                default:
                    this.logError(`API error: ${status} - ${message}`, error);
            }
        } else if (error.code === 'ECONNREFUSED') {
            vscode.window.showErrorMessage('KubeAI-Ops: Unable to connect to API. Is the server running?');
        } else {
            this.logError('Network error', error);
        }
    }

    // ============ Incident API Methods ============

    /**
     * Fetch all incidents for the configured namespace
     */
    async getIncidents(options?: {
        namespace?: string;
        status?: IncidentStatus;
        severity?: IncidentSeverity;
        page?: number;
        pageSize?: number;
    }): Promise<PaginatedResponse<Incident>> {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const namespace = options?.namespace || config.get<string>('namespace', 'default');

        const params = new URLSearchParams();
        params.set('namespace', namespace);
        if (options?.status) {params.set('status', options.status);}
        if (options?.severity) {params.set('severity', options.severity);}
        if (options?.page) {params.set('page', options.page.toString());}
        if (options?.pageSize) {params.set('pageSize', options.pageSize.toString());}

        const response = await this.httpClient.get<PaginatedResponse<Incident>>(
            `/api/v1/incidents?${params.toString()}`
        );
        return response.data;
    }

    /**
     * Get a specific incident by ID
     */
    async getIncident(incidentId: string): Promise<Incident> {
        const response = await this.httpClient.get<ApiResponse<Incident>>(
            `/api/v1/incidents/${incidentId}`
        );
        return response.data.data;
    }

    /**
     * Acknowledge an incident
     */
    async acknowledgeIncident(incidentId: string): Promise<Incident> {
        const response = await this.httpClient.post<ApiResponse<Incident>>(
            `/api/v1/incidents/${incidentId}/acknowledge`
        );
        return response.data.data;
    }

    /**
     * Resolve an incident
     */
    async resolveIncident(incidentId: string, resolution?: string): Promise<Incident> {
        const response = await this.httpClient.post<ApiResponse<Incident>>(
            `/api/v1/incidents/${incidentId}/resolve`,
            { resolution }
        );
        return response.data.data;
    }

    // ============ Diagnostics API Methods ============

    /**
     * Get AI diagnostic analysis for an incident
     */
    async getDiagnostics(incidentId: string): Promise<DiagnosticResult> {
        const response = await this.httpClient.get<ApiResponse<DiagnosticResult>>(
            `/api/v1/incidents/${incidentId}/diagnostics`
        );
        return response.data.data;
    }

    /**
     * Trigger a new diagnostic analysis for a service
     */
    async diagnoseService(serviceName: string, namespace?: string): Promise<DiagnosticResult> {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const ns = namespace || config.get<string>('namespace', 'default');

        const response = await this.httpClient.post<ApiResponse<DiagnosticResult>>(
            '/api/v1/diagnostics/analyze',
            { service: serviceName, namespace: ns }
        );
        return response.data.data;
    }

    /**
     * Apply an automated fix recommendation
     */
    async applyFix(incidentId: string, recommendationId: string): Promise<{ success: boolean; message: string }> {
        const response = await this.httpClient.post<ApiResponse<{ success: boolean; message: string }>>(
            `/api/v1/incidents/${incidentId}/recommendations/${recommendationId}/apply`
        );
        return response.data.data;
    }

    // ============ Services API Methods ============

    /**
     * Get all monitored services
     */
    async getServices(namespace?: string): Promise<Service[]> {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const ns = namespace || config.get<string>('namespace', 'default');

        const response = await this.httpClient.get<ApiResponse<Service[]>>(
            `/api/v1/services?namespace=${ns}`
        );
        return response.data.data;
    }

    /**
     * Get a specific service by name
     */
    async getService(serviceName: string, namespace?: string): Promise<Service> {
        const config = vscode.workspace.getConfiguration('kubeai-ops');
        const ns = namespace || config.get<string>('namespace', 'default');

        const response = await this.httpClient.get<ApiResponse<Service>>(
            `/api/v1/services/${serviceName}?namespace=${ns}`
        );
        return response.data.data;
    }

    // ============ WebSocket Methods ============

    /**
     * Connect to WebSocket for real-time updates
     */
    async connectWebSocket(): Promise<void> {
        const config = vscode.workspace.getConfiguration('kubeai-ops');

        if (!config.get<boolean>('enableWebSocket', true)) {
            this.log('WebSocket disabled in configuration');
            return;
        }

        const apiUrl = config.get<string>('apiUrl', 'http://localhost:8080');
        const apiKey = config.get<string>('apiKey', '');
        const namespace = config.get<string>('namespace', 'default');

        // Convert HTTP URL to WebSocket URL
        const wsUrl = apiUrl.replace(/^http/, 'ws') + `/ws?namespace=${namespace}`;

        try {
            this.wsClient = new WebSocket(wsUrl, {
                headers: apiKey ? { 'Authorization': `Bearer ${apiKey}` } : {}
            });

            this.wsClient.on('open', () => {
                this.log('WebSocket connected');
                this.reconnectAttempts = 0;
            });

            this.wsClient.on('message', (data) => {
                try {
                    const message = JSON.parse(data.toString()) as WebSocketMessage;
                    this.handleWebSocketMessage(message);
                } catch (error) {
                    this.logError('Failed to parse WebSocket message', error);
                }
            });

            this.wsClient.on('close', (code, reason) => {
                this.log(`WebSocket closed: ${code} - ${reason}`);
                if (!this.disposed) {
                    this.scheduleReconnect();
                }
            });

            this.wsClient.on('error', (error) => {
                this.logError('WebSocket error', error);
            });

        } catch (error) {
            this.logError('Failed to connect WebSocket', error);
            this.scheduleReconnect();
        }
    }

    private handleWebSocketMessage(message: WebSocketMessage): void {
        const handlers = this.wsEventHandlers.get(message.type) || [];
        handlers.forEach(handler => {
            try {
                handler(message);
            } catch (error) {
                this.logError(`Error in WebSocket handler for ${message.type}`, error);
            }
        });

        // Also notify 'all' handlers
        const allHandlers = this.wsEventHandlers.get('all') || [];
        allHandlers.forEach(handler => {
            try {
                handler(message);
            } catch (error) {
                this.logError('Error in WebSocket handler', error);
            }
        });
    }

    /**
     * Subscribe to WebSocket events
     */
    onWebSocketMessage(eventType: string, handler: WebSocketEventHandler): vscode.Disposable {
        const handlers = this.wsEventHandlers.get(eventType) || [];
        handlers.push(handler);
        this.wsEventHandlers.set(eventType, handlers);

        return new vscode.Disposable(() => {
            const currentHandlers = this.wsEventHandlers.get(eventType) || [];
            const index = currentHandlers.indexOf(handler);
            if (index > -1) {
                currentHandlers.splice(index, 1);
                this.wsEventHandlers.set(eventType, currentHandlers);
            }
        });
    }

    private scheduleReconnect(): void {
        if (this.reconnectAttempts >= this.maxReconnectAttempts) {
            this.log('Max reconnection attempts reached');
            vscode.window.showWarningMessage(
                'KubeAI-Ops: Unable to maintain real-time connection. Updates may be delayed.'
            );
            return;
        }

        const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts);
        this.reconnectAttempts++;

        this.log(`Scheduling WebSocket reconnection in ${delay}ms (attempt ${this.reconnectAttempts})`);

        setTimeout(() => {
            if (!this.disposed) {
                this.connectWebSocket();
            }
        }, delay);
    }

    private async reconnectWebSocket(): Promise<void> {
        this.disconnectWebSocket();
        this.reconnectAttempts = 0;
        await this.connectWebSocket();
    }

    /**
     * Disconnect WebSocket
     */
    disconnectWebSocket(): void {
        if (this.wsClient) {
            this.wsClient.close();
            this.wsClient = null;
        }
    }

    // ============ Utility Methods ============

    /**
     * Check API connectivity
     */
    async healthCheck(): Promise<boolean> {
        try {
            await this.httpClient.get('/health');
            return true;
        } catch {
            return false;
        }
    }

    private log(message: string): void {
        this.outputChannel.appendLine(`[${new Date().toISOString()}] ${message}`);
    }

    private logError(message: string, error: unknown): void {
        const errorMessage = error instanceof Error ? error.message : String(error);
        this.outputChannel.appendLine(`[${new Date().toISOString()}] ERROR: ${message} - ${errorMessage}`);
    }

    /**
     * Dispose of resources
     */
    dispose(): void {
        this.disposed = true;
        this.disconnectWebSocket();
    }
}
