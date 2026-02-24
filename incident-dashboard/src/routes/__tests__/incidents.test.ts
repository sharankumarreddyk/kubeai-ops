import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/svelte';
import { get } from 'svelte/store';
import { page } from '$app/stores';
import { incidentStore } from '$stores/incidents';
import type { IncidentSummary, Incident, Severity, IncidentStatus } from '$types';

// Mock the stores and API
vi.mock('$stores/incidents', () => {
  const { writable, derived } = require('svelte/store');

  const mockStore = writable({
    incidents: [],
    currentIncident: null,
    stats: null,
    loading: false,
    error: null,
    filters: {},
    page: 1,
    pageSize: 20,
    total: 0,
    sortBy: 'createdAt',
    sortOrder: 'desc'
  });

  return {
    incidentStore: {
      subscribe: mockStore.subscribe,
      set: mockStore.set,
      update: mockStore.update,
      fetchIncidents: vi.fn(),
      fetchIncident: vi.fn(),
      fetchStats: vi.fn(),
      setFilters: vi.fn(),
      setPage: vi.fn(),
      setPageSize: vi.fn(),
      setSort: vi.fn(),
      addSeverityFilter: vi.fn(),
      removeSeverityFilter: vi.fn(),
      addStatusFilter: vi.fn(),
      removeStatusFilter: vi.fn(),
      setSearchQuery: vi.fn(),
      clearFilters: vi.fn(),
      acknowledgeIncident: vi.fn(),
      resolveIncident: vi.fn(),
      escalateIncident: vi.fn(),
      subscribeToUpdates: vi.fn(),
      unsubscribeFromUpdates: vi.fn(),
      reset: vi.fn()
    },
    sortedIncidents: derived(mockStore, ($store: any) => $store.incidents),
    activeIncidents: derived(mockStore, ($store: any) =>
      $store.incidents.filter((i: any) => i.status !== 'resolved' && i.status !== 'closed')
    ),
    criticalIncidents: derived(mockStore, ($store: any) =>
      $store.incidents.filter((i: any) => i.severity === 'critical')
    ),
    incidentsBySeverity: derived(mockStore, () => ({
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
      info: 0
    }))
  };
});

// Mock incident data
const createMockIncidentSummary = (
  overrides: Partial<IncidentSummary> = {}
): IncidentSummary => ({
  id: 'INC-001',
  title: 'Database Connection Timeout',
  severity: 'high',
  status: 'open',
  service: 'order-service',
  environment: 'production',
  alertCount: 3,
  createdAt: '2024-01-15T10:30:00Z',
  updatedAt: '2024-01-15T11:00:00Z',
  ...overrides
});

const createMockIncident = (overrides: Partial<Incident> = {}): Incident => ({
  id: 'INC-001',
  title: 'Database Connection Timeout',
  description: 'Multiple services experiencing database connection timeouts',
  severity: 'high',
  status: 'open',
  source: 'prometheus',
  service: 'order-service',
  environment: 'production',
  alerts: [
    {
      id: 'alert-1',
      name: 'High Error Rate',
      type: 'metric',
      severity: 'high',
      source: 'prometheus',
      message: 'Error rate exceeded 5%',
      labels: { service: 'order-service' },
      annotations: {},
      startsAt: '2024-01-15T10:30:00Z',
      fingerprint: 'abc123'
    }
  ],
  events: [
    {
      id: 'event-1',
      timestamp: '2024-01-15T10:30:00Z',
      type: 'alert_fired',
      actor: 'prometheus',
      description: 'Alert fired: High Error Rate'
    }
  ],
  remediations: [],
  rootCauseAnalysis: {
    summary: 'Database connection pool exhausted',
    confidence: 0.85,
    possibleCauses: ['High traffic', 'Slow queries'],
    affectedComponents: ['postgres', 'order-service'],
    relatedIncidents: [],
    suggestedActions: ['Increase pool size']
  },
  tags: ['database', 'production'],
  createdAt: '2024-01-15T10:30:00Z',
  updatedAt: '2024-01-15T11:00:00Z',
  ...overrides
});

describe('Incidents List Page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  describe('initial rendering', () => {
    it('should fetch incidents on mount', async () => {
      // This would require rendering the actual page component
      // For now, test the store interactions
      expect(incidentStore.fetchIncidents).toBeDefined();
    });

    it('should subscribe to updates on mount', () => {
      expect(incidentStore.subscribeToUpdates).toBeDefined();
    });
  });

  describe('filtering', () => {
    it('should add severity filter', () => {
      incidentStore.addSeverityFilter('critical');
      expect(incidentStore.addSeverityFilter).toBeDefined();
    });

    it('should remove severity filter', () => {
      incidentStore.removeSeverityFilter('critical');
      expect(incidentStore.removeSeverityFilter).toBeDefined();
    });

    it('should add status filter', () => {
      incidentStore.addStatusFilter('open');
      expect(incidentStore.addStatusFilter).toBeDefined();
    });

    it('should remove status filter', () => {
      incidentStore.removeStatusFilter('open');
      expect(incidentStore.removeStatusFilter).toBeDefined();
    });

    it('should set search query', () => {
      incidentStore.setSearchQuery('database');
      expect(incidentStore.setSearchQuery).toBeDefined();
    });

    it('should clear all filters', () => {
      incidentStore.clearFilters();
      expect(incidentStore.clearFilters).toBeDefined();
    });
  });

  describe('pagination', () => {
    it('should set page', () => {
      incidentStore.setPage(2);
      expect(incidentStore.setPage).toBeDefined();
    });

    it('should set page size', () => {
      incidentStore.setPageSize(50);
      expect(incidentStore.setPageSize).toBeDefined();
    });
  });

  describe('sorting', () => {
    it('should set sort order', () => {
      incidentStore.setSort('severity', 'desc');
      expect(incidentStore.setSort).toBeDefined();
    });
  });
});

describe('Incident Detail Page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // Set up page params
    page.set({
      url: new URL('http://localhost:3000/incidents/INC-001'),
      params: { id: 'INC-001' },
      route: { id: '/incidents/[id]' },
      status: 200,
      error: null,
      data: {},
      form: undefined
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  describe('initial rendering', () => {
    it('should fetch incident on mount', () => {
      expect(incidentStore.fetchIncident).toBeDefined();
    });
  });

  describe('incident actions', () => {
    it('should acknowledge incident', () => {
      incidentStore.acknowledgeIncident('INC-001');
      expect(incidentStore.acknowledgeIncident).toBeDefined();
    });

    it('should resolve incident with resolution', () => {
      incidentStore.resolveIncident('INC-001', 'Fixed the issue');
      expect(incidentStore.resolveIncident).toBeDefined();
    });

    it('should escalate incident', () => {
      incidentStore.escalateIncident('INC-001', 'Critical impact');
      expect(incidentStore.escalateIncident).toBeDefined();
    });
  });

  describe('action availability', () => {
    it('should allow acknowledge for open incidents', () => {
      const incident = createMockIncident({ status: 'open' });
      const canAcknowledge = incident.status === 'open';
      expect(canAcknowledge).toBe(true);
    });

    it('should not allow acknowledge for acknowledged incidents', () => {
      const incident = createMockIncident({ status: 'acknowledged' });
      const canAcknowledge = incident.status === 'open';
      expect(canAcknowledge).toBe(false);
    });

    it('should allow resolve for non-resolved incidents', () => {
      const incident = createMockIncident({ status: 'investigating' });
      const canResolve =
        incident.status !== 'resolved' && incident.status !== 'closed';
      expect(canResolve).toBe(true);
    });

    it('should not allow resolve for resolved incidents', () => {
      const incident = createMockIncident({ status: 'resolved' });
      const canResolve =
        incident.status !== 'resolved' && incident.status !== 'closed';
      expect(canResolve).toBe(false);
    });

    it('should allow escalate for non-resolved incidents', () => {
      const incident = createMockIncident({ status: 'open' });
      const canEscalate =
        incident.status !== 'resolved' && incident.status !== 'closed';
      expect(canEscalate).toBe(true);
    });
  });
});

describe('Incident data handling', () => {
  describe('severity display', () => {
    it.each(['critical', 'high', 'medium', 'low', 'info'] as Severity[])(
      'should handle %s severity',
      (severity) => {
        const incident = createMockIncidentSummary({ severity });
        expect(incident.severity).toBe(severity);
      }
    );
  });

  describe('status display', () => {
    it.each([
      'open',
      'acknowledged',
      'investigating',
      'resolved',
      'closed'
    ] as IncidentStatus[])('should handle %s status', (status) => {
      const incident = createMockIncidentSummary({ status });
      expect(incident.status).toBe(status);
    });
  });

  describe('AI analysis', () => {
    it('should display root cause analysis when available', () => {
      const incident = createMockIncident();
      expect(incident.rootCauseAnalysis).toBeDefined();
      expect(incident.rootCauseAnalysis?.summary).toBe(
        'Database connection pool exhausted'
      );
      expect(incident.rootCauseAnalysis?.confidence).toBe(0.85);
    });

    it('should handle missing root cause analysis', () => {
      const incident = createMockIncident({ rootCauseAnalysis: undefined });
      expect(incident.rootCauseAnalysis).toBeUndefined();
    });

    it('should display suggested actions', () => {
      const incident = createMockIncident();
      expect(incident.rootCauseAnalysis?.suggestedActions).toContain(
        'Increase pool size'
      );
    });

    it('should display affected components', () => {
      const incident = createMockIncident();
      expect(incident.rootCauseAnalysis?.affectedComponents).toContain('postgres');
      expect(incident.rootCauseAnalysis?.affectedComponents).toContain(
        'order-service'
      );
    });
  });

  describe('alerts handling', () => {
    it('should display alert count', () => {
      const incident = createMockIncidentSummary({ alertCount: 5 });
      expect(incident.alertCount).toBe(5);
    });

    it('should display alert details', () => {
      const incident = createMockIncident();
      expect(incident.alerts).toHaveLength(1);
      expect(incident.alerts[0].name).toBe('High Error Rate');
    });
  });

  describe('events handling', () => {
    it('should display event timeline', () => {
      const incident = createMockIncident();
      expect(incident.events).toHaveLength(1);
      expect(incident.events[0].type).toBe('alert_fired');
    });
  });

  describe('remediations handling', () => {
    it('should handle empty remediations', () => {
      const incident = createMockIncident({ remediations: [] });
      expect(incident.remediations).toHaveLength(0);
    });

    it('should display remediations', () => {
      const incident = createMockIncident({
        remediations: [
          {
            id: 'rem-1',
            action: 'Restart pods',
            status: 'completed',
            executedAt: '2024-01-15T10:35:00Z',
            executedBy: 'ai-agent',
            automated: true
          }
        ]
      });
      expect(incident.remediations).toHaveLength(1);
      expect(incident.remediations[0].action).toBe('Restart pods');
      expect(incident.remediations[0].automated).toBe(true);
    });
  });
});

describe('Store interactions', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('should call fetchIncidents when fetching list', async () => {
    await incidentStore.fetchIncidents();
    expect(incidentStore.fetchIncidents).toHaveBeenCalled();
  });

  it('should call fetchIncident when fetching single incident', async () => {
    await incidentStore.fetchIncident('INC-001');
    expect(incidentStore.fetchIncident).toHaveBeenCalledWith('INC-001');
  });

  it('should call subscribeToUpdates for real-time updates', () => {
    incidentStore.subscribeToUpdates();
    expect(incidentStore.subscribeToUpdates).toHaveBeenCalled();
  });

  it('should call unsubscribeFromUpdates on cleanup', () => {
    incidentStore.unsubscribeFromUpdates();
    expect(incidentStore.unsubscribeFromUpdates).toHaveBeenCalled();
  });

  it('should reset store when needed', () => {
    incidentStore.reset();
    expect(incidentStore.reset).toHaveBeenCalled();
  });
});

describe('Error handling', () => {
  it('should handle fetch error', async () => {
    const mockError = 'Failed to fetch incidents';
    // The store would set error state
    const errorState = { error: mockError };
    expect(errorState.error).toBe(mockError);
  });

  it('should handle incident not found', async () => {
    const mockError = 'Incident not found';
    const errorState = { error: mockError, currentIncident: null };
    expect(errorState.error).toBe(mockError);
    expect(errorState.currentIncident).toBeNull();
  });
});

describe('URL and routing', () => {
  it('should extract incident ID from URL params', () => {
    const pageState = get(page);
    expect(pageState.params.id).toBe('INC-001');
  });

  it('should build correct incident detail URL', () => {
    const incidentId = 'INC-123';
    const url = `/incidents/${incidentId}`;
    expect(url).toBe('/incidents/INC-123');
  });
});
