import { json } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import type {
  Incident,
  IncidentSummary,
  IncidentStats,
  PaginatedResponse,
  Severity,
  IncidentStatus,
  Event,
  Alert,
  Remediation,
  RootCauseAnalysis
} from '$lib/types';

// Mock data for development - in production, this would connect to a real API
const mockIncidents: Incident[] = [
  {
    id: 'INC-001',
    title: 'High latency on payment service',
    description: 'Payment service experiencing elevated response times affecting checkout flow',
    severity: 'critical',
    status: 'investigating',
    source: 'prometheus',
    service: 'payment-service',
    environment: 'production',
    alerts: [
      {
        id: 'ALR-001',
        name: 'HighLatencyAlert',
        type: 'metric',
        severity: 'critical',
        source: 'prometheus',
        message: 'Payment service p99 latency > 2s for 5 minutes',
        labels: { service: 'payment-service', endpoint: '/api/checkout' },
        annotations: { runbook: 'https://runbooks.example.com/payment-latency' },
        startsAt: new Date(Date.now() - 30 * 60 * 1000).toISOString(),
        fingerprint: 'abc123'
      }
    ],
    events: [
      {
        id: 'EVT-001',
        timestamp: new Date(Date.now() - 30 * 60 * 1000).toISOString(),
        type: 'alert_fired',
        actor: 'prometheus',
        description: 'High latency alert triggered for payment-service'
      },
      {
        id: 'EVT-002',
        timestamp: new Date(Date.now() - 25 * 60 * 1000).toISOString(),
        type: 'status_change',
        actor: 'system',
        description: 'Incident created and status set to Open'
      },
      {
        id: 'EVT-003',
        timestamp: new Date(Date.now() - 20 * 60 * 1000).toISOString(),
        type: 'ai_analysis',
        actor: 'AI Agent',
        description: 'Root cause analysis completed. Identified potential database connection pool exhaustion.'
      },
      {
        id: 'EVT-004',
        timestamp: new Date(Date.now() - 15 * 60 * 1000).toISOString(),
        type: 'status_change',
        actor: 'john.doe',
        description: 'Status changed to Investigating'
      }
    ],
    rootCauseAnalysis: {
      summary: 'Database connection pool exhaustion causing increased latency in payment service. High traffic volume combined with slow queries led to pool saturation.',
      confidence: 0.87,
      possibleCauses: [
        'Database connection pool exhaustion',
        'Slow database queries under high load',
        'Missing database indexes on frequently accessed tables'
      ],
      affectedComponents: ['payment-service', 'postgres-primary', 'checkout-api'],
      relatedIncidents: ['INC-098', 'INC-095'],
      suggestedActions: [
        'Increase connection pool size from 20 to 50',
        'Add index on orders.created_at column',
        'Enable query timeout of 5 seconds',
        'Scale payment-service replicas from 3 to 5'
      ]
    },
    remediations: [
      {
        id: 'REM-001',
        action: 'Scale payment-service replicas to 5',
        status: 'completed',
        executedAt: new Date(Date.now() - 10 * 60 * 1000).toISOString(),
        executedBy: 'AI Agent',
        result: 'Successfully scaled deployment',
        automated: true
      },
      {
        id: 'REM-002',
        action: 'Increase database connection pool size',
        status: 'in_progress',
        automated: false
      }
    ],
    logs: [
      '2024-01-15T10:30:00Z [ERROR] payment-service - Connection pool exhausted, waiting for available connection',
      '2024-01-15T10:30:01Z [WARN] payment-service - Request timeout after 30s for /api/checkout',
      '2024-01-15T10:30:02Z [ERROR] payment-service - Failed to acquire database connection within 5s',
      '2024-01-15T10:30:05Z [INFO] payment-service - Connection acquired after 4.8s wait'
    ],
    createdAt: new Date(Date.now() - 30 * 60 * 1000).toISOString(),
    updatedAt: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
    tags: ['database', 'latency', 'checkout']
  },
  {
    id: 'INC-002',
    title: 'Memory leak in order-service',
    description: 'Order service pods are experiencing memory growth over time',
    severity: 'high',
    status: 'acknowledged',
    source: 'kubernetes',
    service: 'order-service',
    environment: 'production',
    alerts: [
      {
        id: 'ALR-002',
        name: 'HighMemoryUsage',
        type: 'metric',
        severity: 'high',
        source: 'prometheus',
        message: 'Order service memory usage > 85% for 15 minutes',
        labels: { pod: 'order-service-abc123', namespace: 'production' },
        annotations: {},
        startsAt: new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString(),
        fingerprint: 'def456'
      }
    ],
    events: [
      {
        id: 'EVT-005',
        timestamp: new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString(),
        type: 'alert_fired',
        actor: 'prometheus',
        description: 'High memory usage alert triggered'
      },
      {
        id: 'EVT-006',
        timestamp: new Date(Date.now() - 1.5 * 60 * 60 * 1000).toISOString(),
        type: 'status_change',
        actor: 'jane.smith',
        description: 'Incident acknowledged'
      }
    ],
    remediations: [],
    createdAt: new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString(),
    updatedAt: new Date(Date.now() - 1.5 * 60 * 60 * 1000).toISOString(),
    tags: ['memory', 'kubernetes'],
    assignee: 'jane.smith',
    acknowledgedAt: new Date(Date.now() - 1.5 * 60 * 60 * 1000).toISOString(),
    acknowledgedBy: 'jane.smith'
  },
  {
    id: 'INC-003',
    title: 'API Gateway 5xx errors spike',
    description: 'Sudden increase in 5xx errors from the API gateway',
    severity: 'critical',
    status: 'open',
    source: 'datadog',
    service: 'api-gateway',
    environment: 'production',
    alerts: [
      {
        id: 'ALR-003',
        name: 'High5xxRate',
        type: 'metric',
        severity: 'critical',
        source: 'datadog',
        message: 'API Gateway 5xx error rate > 5% for 3 minutes',
        labels: { service: 'api-gateway' },
        annotations: {},
        startsAt: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
        fingerprint: 'ghi789'
      }
    ],
    events: [
      {
        id: 'EVT-007',
        timestamp: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
        type: 'alert_fired',
        actor: 'datadog',
        description: '5xx error rate exceeded threshold'
      }
    ],
    remediations: [],
    createdAt: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
    updatedAt: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
    tags: ['api', 'errors', 'gateway']
  },
  {
    id: 'INC-004',
    title: 'SSL certificate expiring soon',
    description: 'SSL certificate for api.example.com expires in 7 days',
    severity: 'medium',
    status: 'open',
    source: 'cert-manager',
    service: 'ingress-controller',
    environment: 'production',
    alerts: [
      {
        id: 'ALR-004',
        name: 'CertificateExpiring',
        type: 'synthetic',
        severity: 'medium',
        source: 'cert-manager',
        message: 'Certificate expires in 7 days',
        labels: { domain: 'api.example.com' },
        annotations: {},
        startsAt: new Date(Date.now() - 1 * 24 * 60 * 60 * 1000).toISOString(),
        fingerprint: 'jkl012'
      }
    ],
    events: [],
    remediations: [],
    createdAt: new Date(Date.now() - 1 * 24 * 60 * 60 * 1000).toISOString(),
    updatedAt: new Date(Date.now() - 1 * 24 * 60 * 60 * 1000).toISOString(),
    tags: ['ssl', 'certificate']
  },
  {
    id: 'INC-005',
    title: 'Disk usage warning on logs volume',
    description: 'Log storage volume reaching 80% capacity',
    severity: 'low',
    status: 'resolved',
    source: 'prometheus',
    service: 'elasticsearch',
    environment: 'production',
    alerts: [
      {
        id: 'ALR-005',
        name: 'HighDiskUsage',
        type: 'metric',
        severity: 'low',
        source: 'prometheus',
        message: 'Disk usage > 80% on logs volume',
        labels: { volume: 'logs-pvc' },
        annotations: {},
        startsAt: new Date(Date.now() - 3 * 24 * 60 * 60 * 1000).toISOString(),
        endsAt: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString(),
        fingerprint: 'mno345'
      }
    ],
    events: [
      {
        id: 'EVT-008',
        timestamp: new Date(Date.now() - 3 * 24 * 60 * 60 * 1000).toISOString(),
        type: 'alert_fired',
        actor: 'prometheus',
        description: 'High disk usage alert triggered'
      },
      {
        id: 'EVT-009',
        timestamp: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString(),
        type: 'action',
        actor: 'ops-team',
        description: 'Expanded PVC from 100Gi to 200Gi'
      },
      {
        id: 'EVT-010',
        timestamp: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString(),
        type: 'alert_resolved',
        actor: 'prometheus',
        description: 'Disk usage alert resolved'
      }
    ],
    remediations: [
      {
        id: 'REM-003',
        action: 'Expand PVC from 100Gi to 200Gi',
        status: 'completed',
        executedAt: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString(),
        executedBy: 'ops-team',
        result: 'Volume expanded successfully',
        automated: false
      }
    ],
    createdAt: new Date(Date.now() - 3 * 24 * 60 * 60 * 1000).toISOString(),
    updatedAt: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString(),
    resolvedAt: new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString(),
    resolvedBy: 'ops-team',
    tags: ['storage', 'logs']
  }
];

function toSummary(incident: Incident): IncidentSummary {
  return {
    id: incident.id,
    title: incident.title,
    severity: incident.severity,
    status: incident.status,
    service: incident.service,
    environment: incident.environment,
    alertCount: incident.alerts.length,
    createdAt: incident.createdAt,
    updatedAt: incident.updatedAt
  };
}

export const GET: RequestHandler = async ({ url }) => {
  const page = parseInt(url.searchParams.get('page') || '1');
  const pageSize = parseInt(url.searchParams.get('pageSize') || '20');
  const severityFilter = url.searchParams.get('severity')?.split(',') as Severity[] | undefined;
  const statusFilter = url.searchParams.get('status')?.split(',') as IncidentStatus[] | undefined;
  const serviceFilter = url.searchParams.get('service')?.split(',');
  const environmentFilter = url.searchParams.get('environment')?.split(',');
  const search = url.searchParams.get('search')?.toLowerCase();

  let filtered = [...mockIncidents];

  // Apply filters
  if (severityFilter && severityFilter.length > 0) {
    filtered = filtered.filter((i) => severityFilter.includes(i.severity));
  }
  if (statusFilter && statusFilter.length > 0) {
    filtered = filtered.filter((i) => statusFilter.includes(i.status));
  }
  if (serviceFilter && serviceFilter.length > 0) {
    filtered = filtered.filter((i) => serviceFilter.includes(i.service));
  }
  if (environmentFilter && environmentFilter.length > 0) {
    filtered = filtered.filter((i) => environmentFilter.includes(i.environment));
  }
  if (search) {
    filtered = filtered.filter(
      (i) =>
        i.title.toLowerCase().includes(search) ||
        i.description.toLowerCase().includes(search) ||
        i.service.toLowerCase().includes(search)
    );
  }

  // Sort by createdAt desc
  filtered.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime());

  // Paginate
  const total = filtered.length;
  const totalPages = Math.ceil(total / pageSize);
  const startIndex = (page - 1) * pageSize;
  const items = filtered.slice(startIndex, startIndex + pageSize).map(toSummary);

  const response: PaginatedResponse<IncidentSummary> = {
    items,
    total,
    page,
    pageSize,
    totalPages
  };

  return json(response);
};

export const POST: RequestHandler = async ({ request }) => {
  const body = await request.json();

  // Create new incident
  const newIncident: Incident = {
    id: `INC-${String(mockIncidents.length + 1).padStart(3, '0')}`,
    title: body.title,
    description: body.description || '',
    severity: body.severity || 'medium',
    status: 'open',
    source: body.source || 'manual',
    service: body.service,
    environment: body.environment || 'production',
    alerts: [],
    events: [
      {
        id: `EVT-${Date.now()}`,
        timestamp: new Date().toISOString(),
        type: 'status_change',
        actor: 'system',
        description: 'Incident created'
      }
    ],
    remediations: [],
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    tags: body.tags || []
  };

  mockIncidents.push(newIncident);

  return json({ success: true, data: newIncident }, { status: 201 });
};
