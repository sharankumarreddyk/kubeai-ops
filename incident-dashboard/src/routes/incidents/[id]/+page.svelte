<script lang="ts">
  import { page } from '$app/stores';
  import { onMount, onDestroy } from 'svelte';
  import { goto } from '$app/navigation';
  import { incidentStore } from '$stores/incidents';
  import StatusBadge from '$components/StatusBadge.svelte';
  import IncidentTimeline from '$components/IncidentTimeline.svelte';
  import ConfidenceIndicator from '$components/ai/ConfidenceIndicator.svelte';
  import ReasoningExplainer from '$components/ai/ReasoningExplainer.svelte';
  import AlternativeHypotheses from '$components/ai/AlternativeHypotheses.svelte';
  import SimilarIncidents from '$components/ai/SimilarIncidents.svelte';
  import EvidencePanel from '$components/ai/EvidencePanel.svelte';
  import type { AnalysisStep, EvidencePoint } from '$components/ai/ReasoningExplainer.svelte';
  import type { Hypothesis } from '$components/ai/AlternativeHypotheses.svelte';
  import type { SimilarIncident } from '$components/ai/SimilarIncidents.svelte';
  import type { LogEntry, MetricAnomaly, EventEntry, TraceSpan } from '$components/ai/EvidencePanel.svelte';
  import { formatDistanceToNow, format } from 'date-fns';

  let activeTab: 'overview' | 'alerts' | 'timeline' | 'logs' | 'metrics' | 'ai-analysis' = 'overview';
  let showResolveModal = false;
  let resolution = '';
  let showAIInsights = true;

  $: incidentId = $page.params.id;
  $: incident = $incidentStore.currentIncident;
  $: loading = $incidentStore.loading;
  $: error = $incidentStore.error;

  onMount(async () => {
    await incidentStore.fetchIncident(incidentId);
  });

  onDestroy(() => {
    // Clean up if needed
  });

  async function handleAcknowledge() {
    await incidentStore.acknowledgeIncident(incidentId);
  }

  async function handleResolve() {
    await incidentStore.resolveIncident(incidentId, resolution);
    showResolveModal = false;
    resolution = '';
  }

  async function handleEscalate() {
    await incidentStore.escalateIncident(incidentId);
  }

  function handleInvestigateHypothesis(event: CustomEvent<{ hypothesis: Hypothesis }>) {
    const { hypothesis } = event.detail;
    console.log('Investigating hypothesis:', hypothesis.title);
    // In a real app, this would trigger additional investigation workflows
  }

  function handleSelectHypothesis(event: CustomEvent<{ hypothesisId: string }>) {
    const { hypothesisId } = event.detail;
    console.log('Selected hypothesis:', hypothesisId);
    // In a real app, this would update the primary hypothesis
  }

  function handleViewSimilarIncident(event: CustomEvent<{ incidentId: string }>) {
    goto(`/incidents/${event.detail.incidentId}`);
  }

  function handleApplySolution(event: CustomEvent<{ incident: SimilarIncident }>) {
    const { incident: similarIncident } = event.detail;
    console.log('Applying solution from:', similarIncident.title);
    // In a real app, this would apply remediation steps from the similar incident
  }

  $: canAcknowledge = incident?.status === 'open';
  $: canResolve = incident?.status !== 'resolved' && incident?.status !== 'closed';
  $: canEscalate = incident?.status !== 'resolved' && incident?.status !== 'closed';

  // Mock AI analysis data - in a real app, this would come from the incident or a separate API
  $: aiAnalysisSteps = incident?.rootCauseAnalysis ? generateMockAnalysisSteps(incident) : [];
  $: aiEvidencePoints = incident?.rootCauseAnalysis ? generateMockEvidencePoints(incident) : [];
  $: alternativeHypotheses = incident?.rootCauseAnalysis ? generateMockHypotheses(incident) : [];
  $: similarIncidents = incident ? generateMockSimilarIncidents(incident) : [];
  $: evidenceLogs = incident?.logs ? generateMockLogEntries(incident.logs) : [];
  $: evidenceMetrics = incident?.metrics ? generateMockMetricAnomalies() : [];
  $: evidenceEvents = incident?.events ? generateMockEventEntries(incident.events) : [];
  $: evidenceTraces = generateMockTraceSpans();

  function generateMockAnalysisSteps(inc: typeof incident): AnalysisStep[] {
    if (!inc) return [];
    const now = new Date();
    return [
      {
        id: '1',
        title: 'Log Pattern Analysis',
        description: 'Analyzed error logs for anomalous patterns',
        dataSource: 'logs',
        timestamp: new Date(now.getTime() - 300000).toISOString(),
        duration: 1234,
        findings: [
          'Detected spike in error rate at 14:32:15 UTC',
          'Found recurring timeout errors in database connections',
          'Identified 3 services with cascading failures'
        ],
        confidence: 0.85,
        status: 'completed'
      },
      {
        id: '2',
        title: 'Metric Correlation',
        description: 'Correlated metrics across services to identify root cause',
        dataSource: 'metrics',
        timestamp: new Date(now.getTime() - 240000).toISOString(),
        duration: 2156,
        findings: [
          'CPU utilization reached 95% on database pods',
          'Memory pressure detected on 2 worker nodes',
          'Network latency increased 3x during incident window'
        ],
        confidence: 0.78,
        status: 'completed'
      },
      {
        id: '3',
        title: 'Event Timeline Reconstruction',
        description: 'Reconstructed sequence of events leading to incident',
        dataSource: 'events',
        timestamp: new Date(now.getTime() - 180000).toISOString(),
        duration: 892,
        findings: [
          'Deployment triggered 5 minutes before first alert',
          'Pod restarts detected shortly after deployment',
          'Health check failures propagated to load balancer'
        ],
        confidence: 0.92,
        status: 'completed'
      },
      {
        id: '4',
        title: 'Knowledge Base Lookup',
        description: 'Searched historical incidents for similar patterns',
        dataSource: 'knowledge_base',
        timestamp: new Date(now.getTime() - 120000).toISOString(),
        duration: 567,
        findings: [
          'Found 3 similar incidents in the past 90 days',
          'Previous resolutions involved database connection pool tuning',
          'Recommended runbook: RB-2024-DB-POOL'
        ],
        confidence: 0.72,
        status: 'completed'
      }
    ];
  }

  function generateMockEvidencePoints(inc: typeof incident): EvidencePoint[] {
    if (!inc) return [];
    return [
      {
        id: '1',
        type: 'log',
        title: 'Connection Pool Exhaustion',
        content: 'ERROR: connection pool exhausted, max_connections=100, active=100, waiting=47',
        relevance: 'high',
        timestamp: new Date().toISOString()
      },
      {
        id: '2',
        type: 'metric',
        title: 'Database CPU Spike',
        content: 'db_cpu_utilization: 94.7% (threshold: 80%)',
        relevance: 'high',
        timestamp: new Date().toISOString()
      },
      {
        id: '3',
        type: 'event',
        title: 'Deployment Event',
        content: 'Deployment: api-gateway v2.3.1 -> v2.3.2 at 14:27:00 UTC',
        relevance: 'medium',
        timestamp: new Date().toISOString()
      }
    ];
  }

  function generateMockHypotheses(inc: typeof incident): Hypothesis[] {
    if (!inc) return [];
    return [
      {
        id: '1',
        title: 'Database Connection Pool Exhaustion',
        description: 'The database connection pool is exhausted due to increased traffic after recent deployment',
        confidence: 0.87,
        reasons: {
          supporting: [
            'Connection pool metrics show 100% utilization',
            'Error logs contain "connection pool exhausted" messages',
            'Traffic increased 40% after deployment'
          ],
          against: [
            'No configuration changes to pool size in recent commits'
          ]
        },
        affectedComponents: ['api-gateway', 'order-service', 'postgres-primary'],
        suggestedInvestigation: [
          'Check current connection pool configuration',
          'Review recent deployment changes',
          'Analyze query patterns for connection leaks'
        ],
        isSelected: true
      },
      {
        id: '2',
        title: 'Slow Query Performance Degradation',
        description: 'Recent queries are taking longer due to missing indexes or table bloat',
        confidence: 0.62,
        reasons: {
          supporting: [
            'P99 query latency increased from 50ms to 2s',
            'EXPLAIN ANALYZE shows sequential scans on large tables'
          ],
          against: [
            'No schema changes in recent deployments',
            'Index statistics are up to date'
          ]
        },
        affectedComponents: ['postgres-primary', 'order-service'],
        suggestedInvestigation: [
          'Run pg_stat_user_tables to check for missing indexes',
          'Check for table bloat with pgstattuple',
          'Review slow query log for optimization opportunities'
        ],
        isSelected: false
      },
      {
        id: '3',
        title: 'Memory Pressure on Worker Nodes',
        description: 'Kubernetes worker nodes are experiencing memory pressure causing pod evictions',
        confidence: 0.45,
        reasons: {
          supporting: [
            'Node memory utilization at 89%',
            'Several pod restarts in the last hour'
          ],
          against: [
            'No memory limit violations in pod events',
            'Resource requests are within node capacity',
            'Memory usage is consistent with normal operations'
          ]
        },
        affectedComponents: ['k8s-worker-1', 'k8s-worker-2'],
        suggestedInvestigation: [
          'Check kubectl top nodes for memory distribution',
          'Review pod memory requests vs actual usage',
          'Look for memory leaks in application pods'
        ],
        isSelected: false
      }
    ];
  }

  function generateMockSimilarIncidents(inc: typeof incident): SimilarIncident[] {
    if (!inc) return [];
    const now = new Date();
    return [
      {
        id: 'INC-2024-0089',
        title: 'Database connection timeout affecting order processing',
        description: 'Multiple services experienced timeouts when connecting to the primary database during peak traffic',
        severity: 'high',
        status: 'resolved',
        similarity: 0.89,
        createdAt: new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000).toISOString(),
        resolvedAt: new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000 + 45 * 60 * 1000).toISOString(),
        resolution: {
          summary: 'Increased database connection pool size from 100 to 200 and optimized slow queries',
          successful: true,
          timeToResolve: 45,
          actions: [
            'Increased max_connections in postgres config',
            'Added connection pooling with PgBouncer',
            'Optimized top 5 slow queries with new indexes'
          ]
        },
        matchingPatterns: ['connection_timeout', 'pool_exhausted', 'high_traffic'],
        service: inc.service
      },
      {
        id: 'INC-2024-0072',
        title: 'API gateway latency spike during deployment',
        description: 'Rolling deployment caused temporary connection pool exhaustion',
        severity: 'medium',
        status: 'resolved',
        similarity: 0.76,
        createdAt: new Date(now.getTime() - 14 * 24 * 60 * 60 * 1000).toISOString(),
        resolvedAt: new Date(now.getTime() - 14 * 24 * 60 * 60 * 1000 + 30 * 60 * 1000).toISOString(),
        resolution: {
          summary: 'Implemented graceful connection draining during deployments',
          successful: true,
          timeToResolve: 30,
          actions: [
            'Added preStop lifecycle hook for graceful shutdown',
            'Configured PodDisruptionBudget',
            'Increased terminationGracePeriodSeconds to 60s'
          ]
        },
        matchingPatterns: ['deployment', 'latency_spike', 'connection_pool'],
        service: 'api-gateway'
      },
      {
        id: 'INC-2024-0056',
        title: 'Order service database connection leaks',
        description: 'Connection leak in order service caused gradual pool exhaustion',
        severity: 'high',
        status: 'resolved',
        similarity: 0.68,
        createdAt: new Date(now.getTime() - 30 * 24 * 60 * 60 * 1000).toISOString(),
        resolvedAt: new Date(now.getTime() - 30 * 24 * 60 * 60 * 1000 + 120 * 60 * 1000).toISOString(),
        resolution: {
          summary: 'Fixed connection leak in error handling code path',
          successful: true,
          timeToResolve: 120,
          actions: [
            'Identified unclosed connections in exception handler',
            'Added connection cleanup in finally block',
            'Implemented connection pool monitoring alerts'
          ]
        },
        matchingPatterns: ['connection_leak', 'pool_exhausted', 'gradual_degradation'],
        service: 'order-service'
      }
    ];
  }

  function generateMockLogEntries(logs: string[]): LogEntry[] {
    const now = new Date();
    return logs.slice(0, 10).map((log, idx) => ({
      id: `log-${idx}`,
      timestamp: new Date(now.getTime() - (10 - idx) * 1000).toISOString(),
      level: log.includes('ERROR') ? 'error' : log.includes('WARN') ? 'warn' : 'info',
      message: log,
      source: 'api-gateway',
      highlights: log.includes('connection') ? [{ start: log.indexOf('connection'), end: log.indexOf('connection') + 10 }] : undefined
    }));
  }

  function generateMockMetricAnomalies(): MetricAnomaly[] {
    const now = new Date();
    return [
      {
        id: 'metric-1',
        name: 'Database Connection Pool Utilization',
        value: 100,
        expectedRange: { min: 20, max: 80 },
        unit: '%',
        timestamp: now.toISOString(),
        deviation: 25,
        trend: 'increasing',
        dataPoints: Array.from({ length: 20 }, (_, i) => ({
          timestamp: new Date(now.getTime() - (20 - i) * 60000).toISOString(),
          value: 60 + Math.random() * 40
        }))
      },
      {
        id: 'metric-2',
        name: 'API Response Time P99',
        value: 2450,
        expectedRange: { min: 50, max: 500 },
        unit: 'ms',
        timestamp: now.toISOString(),
        deviation: 390,
        trend: 'increasing',
        dataPoints: Array.from({ length: 20 }, (_, i) => ({
          timestamp: new Date(now.getTime() - (20 - i) * 60000).toISOString(),
          value: 200 + Math.random() * 2000
        }))
      },
      {
        id: 'metric-3',
        name: 'Error Rate',
        value: 12.5,
        expectedRange: { min: 0, max: 1 },
        unit: '%',
        timestamp: now.toISOString(),
        deviation: 1150,
        trend: 'stable',
        dataPoints: Array.from({ length: 20 }, (_, i) => ({
          timestamp: new Date(now.getTime() - (20 - i) * 60000).toISOString(),
          value: 5 + Math.random() * 10
        }))
      }
    ];
  }

  function generateMockEventEntries(events: typeof incident.events): EventEntry[] {
    return events.slice(0, 10).map((event, idx) => ({
      id: event.id,
      timestamp: event.timestamp,
      type: event.type.replace('_', ' ').toUpperCase(),
      source: 'kubernetes',
      description: event.description,
      severity: event.type === 'alert_fired' ? 'critical' : event.type === 'escalation' ? 'warning' : 'info'
    }));
  }

  function generateMockTraceSpans(): TraceSpan[] {
    const now = new Date();
    return [
      {
        id: 'span-1',
        traceId: 'abc123def456ghi789jkl012mno345pqr',
        name: 'POST /api/v1/orders',
        service: 'api-gateway',
        duration: 5230,
        status: 'error',
        timestamp: now.toISOString(),
        tags: { 'http.method': 'POST', 'http.status_code': '500', 'error': 'true' },
        errorMessage: 'Connection pool exhausted: Unable to acquire connection from pool within timeout'
      },
      {
        id: 'span-2',
        traceId: 'xyz789abc123def456ghi012jkl345mno',
        name: 'SELECT orders WHERE user_id = ?',
        service: 'order-service',
        duration: 3450,
        status: 'timeout',
        timestamp: new Date(now.getTime() - 5000).toISOString(),
        tags: { 'db.type': 'postgresql', 'db.statement': 'SELECT', 'timeout': 'true' },
        errorMessage: 'Query timeout after 3000ms'
      },
      {
        id: 'span-3',
        traceId: 'mno345pqr678stu901vwx234yz567abc',
        name: 'GET /api/v1/products/:id',
        service: 'product-service',
        duration: 156,
        status: 'ok',
        timestamp: new Date(now.getTime() - 10000).toISOString(),
        tags: { 'http.method': 'GET', 'http.status_code': '200' }
      }
    ];
  }
</script>

<svelte:head>
  <title>{incident?.title ?? 'Incident Detail'} - Incident Dashboard</title>
</svelte:head>

{#if loading}
  <div class="flex items-center justify-center h-64">
    <div class="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600"></div>
  </div>
{:else if error}
  <div class="card p-6">
    <div class="text-center">
      <svg class="mx-auto h-12 w-12 text-red-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
      </svg>
      <h3 class="mt-2 text-sm font-medium text-gray-900 dark:text-white">Error loading incident</h3>
      <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">{error}</p>
      <a href="/incidents" class="mt-4 btn-primary inline-block">Back to Incidents</a>
    </div>
  </div>
{:else if incident}
  <div class="space-y-6">
    <!-- Breadcrumb -->
    <nav class="flex items-center space-x-2 text-sm">
      <a href="/incidents" class="text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200">
        Incidents
      </a>
      <svg class="h-4 w-4 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
      </svg>
      <span class="text-gray-900 dark:text-white font-medium">{incident.id}</span>
    </nav>

    <!-- Header -->
    <div class="card p-6">
      <div class="flex items-start justify-between">
        <div class="flex-1">
          <div class="flex items-center space-x-3 mb-2">
            <StatusBadge severity={incident.severity} size="lg" />
            <StatusBadge status={incident.status} size="lg" />
            {#if incident.rootCauseAnalysis}
              <div class="flex items-center space-x-2 ml-4 pl-4 border-l border-gray-200 dark:border-gray-700">
                <ConfidenceIndicator
                  confidence={incident.rootCauseAnalysis.confidence}
                  size="sm"
                  showLabel={false}
                  explanation="AI confidence in the root cause analysis based on available evidence and historical patterns."
                />
                <span class="text-xs text-gray-500 dark:text-gray-400">AI Confidence</span>
              </div>
            {/if}
          </div>
          <h1 class="text-2xl font-bold text-gray-900 dark:text-white">{incident.title}</h1>
          <p class="mt-2 text-gray-600 dark:text-gray-400">{incident.description}</p>

          <div class="mt-4 flex flex-wrap items-center gap-4 text-sm text-gray-500 dark:text-gray-400">
            <span class="flex items-center">
              <svg class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
              </svg>
              {incident.service}
            </span>
            <span class="flex items-center">
              <svg class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3.055 11H5a2 2 0 012 2v1a2 2 0 002 2 2 2 0 012 2v2.945M8 3.935V5.5A2.5 2.5 0 0010.5 8h.5a2 2 0 012 2 2 2 0 104 0 2 2 0 012-2h1.064M15 20.488V18a2 2 0 012-2h3.064M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              {incident.environment}
            </span>
            <span class="flex items-center">
              <svg class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              Created {formatDistanceToNow(new Date(incident.createdAt), { addSuffix: true })}
            </span>
            {#if incident.assignee}
              <span class="flex items-center">
                <svg class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
                </svg>
                {incident.assignee}
              </span>
            {/if}
          </div>

          {#if incident.tags.length > 0}
            <div class="mt-3 flex flex-wrap gap-2">
              {#each incident.tags as tag}
                <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 dark:bg-gray-700 text-gray-800 dark:text-gray-200">
                  {tag}
                </span>
              {/each}
            </div>
          {/if}
        </div>

        <div class="ml-6 flex flex-col space-y-2">
          {#if canAcknowledge}
            <button on:click={handleAcknowledge} class="btn-warning">
              <svg class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
              </svg>
              Acknowledge
            </button>
          {/if}
          {#if canResolve}
            <button on:click={() => (showResolveModal = true)} class="btn-success">
              <svg class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
              </svg>
              Resolve
            </button>
          {/if}
          {#if canEscalate}
            <button on:click={handleEscalate} class="btn-danger">
              <svg class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 10l7-7m0 0l7 7m-7-7v18" />
              </svg>
              Escalate
            </button>
          {/if}
        </div>
      </div>
    </div>

    <!-- Tabs -->
    <div class="border-b border-gray-200 dark:border-gray-700">
      <nav class="-mb-px flex space-x-8 overflow-x-auto">
        {#each ['overview', 'ai-analysis', 'alerts', 'timeline', 'logs', 'metrics'] as tab}
          <button
            on:click={() => (activeTab = tab)}
            class="py-4 px-1 border-b-2 font-medium text-sm transition-colors whitespace-nowrap"
            class:border-primary-500={activeTab === tab}
            class:text-primary-600={activeTab === tab}
            class:dark:text-primary-400={activeTab === tab}
            class:border-transparent={activeTab !== tab}
            class:text-gray-500={activeTab !== tab}
            class:dark:text-gray-400={activeTab !== tab}
            class:hover:text-gray-700={activeTab !== tab}
            class:dark:hover:text-gray-200={activeTab !== tab}
          >
            {#if tab === 'ai-analysis'}
              <span class="flex items-center">
                <svg class="h-4 w-4 mr-1.5 text-indigo-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
                </svg>
                AI Analysis
              </span>
            {:else}
              {tab.charAt(0).toUpperCase() + tab.slice(1)}
            {/if}
            {#if tab === 'alerts'}
              <span class="ml-2 inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-gray-100 dark:bg-gray-700 text-gray-800 dark:text-gray-200">
                {incident.alerts.length}
              </span>
            {/if}
          </button>
        {/each}
      </nav>
    </div>

    <!-- Tab Content -->
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div class="lg:col-span-2">
        {#if activeTab === 'overview'}
          <!-- AI Insights Summary (Collapsible) -->
          {#if incident.rootCauseAnalysis}
            <div class="card mb-6 overflow-hidden">
              <button
                on:click={() => (showAIInsights = !showAIInsights)}
                class="w-full p-4 flex items-center justify-between bg-gradient-to-r from-indigo-50 to-purple-50 dark:from-indigo-900/20 dark:to-purple-900/20 border-b border-indigo-100 dark:border-indigo-800"
              >
                <div class="flex items-center space-x-3">
                  <div class="p-2 bg-indigo-100 dark:bg-indigo-900 rounded-lg">
                    <svg class="h-5 w-5 text-indigo-600 dark:text-indigo-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                      <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
                    </svg>
                  </div>
                  <div class="text-left">
                    <h2 class="text-lg font-semibold text-gray-900 dark:text-white">AI-Powered Insights</h2>
                    <p class="text-sm text-gray-500 dark:text-gray-400">Root cause analysis and recommendations</p>
                  </div>
                </div>
                <div class="flex items-center space-x-4">
                  <ConfidenceIndicator
                    confidence={incident.rootCauseAnalysis.confidence}
                    size="sm"
                    showLabel={false}
                    showTooltip={false}
                  />
                  <svg
                    class="h-5 w-5 text-gray-400 transform transition-transform"
                    class:rotate-180={showAIInsights}
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                  >
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7" />
                  </svg>
                </div>
              </button>

              {#if showAIInsights}
                <div class="p-6">
                  <div class="flex items-start space-x-4">
                    <div class="flex-1">
                      <h3 class="text-sm font-semibold text-gray-900 dark:text-white mb-2">Summary</h3>
                      <p class="text-gray-700 dark:text-gray-300">{incident.rootCauseAnalysis.summary}</p>
                    </div>
                    <ConfidenceIndicator
                      confidence={incident.rootCauseAnalysis.confidence}
                      size="md"
                      explanation="This confidence score reflects how certain the AI is about the root cause analysis, based on the quality and quantity of available evidence."
                    />
                  </div>

                  <div class="mt-6 grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <h3 class="text-sm font-medium text-gray-900 dark:text-white mb-2">Possible Causes</h3>
                      <ul class="space-y-1">
                        {#each incident.rootCauseAnalysis.possibleCauses as cause}
                          <li class="flex items-start text-sm text-gray-600 dark:text-gray-400">
                            <svg class="h-4 w-4 mr-2 mt-0.5 text-gray-400" fill="currentColor" viewBox="0 0 8 8">
                              <circle cx="4" cy="4" r="3" />
                            </svg>
                            {cause}
                          </li>
                        {/each}
                      </ul>
                    </div>

                    <div>
                      <h3 class="text-sm font-medium text-gray-900 dark:text-white mb-2">Affected Components</h3>
                      <div class="flex flex-wrap gap-2">
                        {#each incident.rootCauseAnalysis.affectedComponents as component}
                          <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-red-100 dark:bg-red-900 text-red-800 dark:text-red-200">
                            {component}
                          </span>
                        {/each}
                      </div>
                    </div>
                  </div>

                  {#if incident.rootCauseAnalysis.suggestedActions.length > 0}
                    <div class="mt-4">
                      <h3 class="text-sm font-medium text-gray-900 dark:text-white mb-2">Suggested Actions</h3>
                      <ul class="space-y-2">
                        {#each incident.rootCauseAnalysis.suggestedActions as action, idx}
                          <li class="flex items-start text-sm text-gray-600 dark:text-gray-400 p-2 rounded bg-gray-50 dark:bg-gray-700">
                            <span class="flex-shrink-0 w-6 h-6 rounded-full bg-primary-100 dark:bg-primary-900 text-primary-600 dark:text-primary-400 flex items-center justify-center text-xs font-medium mr-2">
                              {idx + 1}
                            </span>
                            {action}
                          </li>
                        {/each}
                      </ul>
                    </div>
                  {/if}

                  <div class="mt-4 pt-4 border-t border-gray-200 dark:border-gray-700">
                    <button
                      on:click={() => (activeTab = 'ai-analysis')}
                      class="text-sm text-primary-600 dark:text-primary-400 hover:text-primary-700 dark:hover:text-primary-300 flex items-center"
                    >
                      View detailed AI analysis
                      <svg class="h-4 w-4 ml-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
                      </svg>
                    </button>
                  </div>
                </div>
              {/if}
            </div>
          {/if}

          <!-- Remediations -->
          {#if incident.remediations.length > 0}
            <div class="card p-6">
              <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Remediation Actions</h2>
              <div class="space-y-3">
                {#each incident.remediations as remediation}
                  <div class="flex items-center justify-between p-3 rounded-lg bg-gray-50 dark:bg-gray-700">
                    <div class="flex items-center">
                      {#if remediation.status === 'completed'}
                        <svg class="h-5 w-5 text-green-500 mr-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                        </svg>
                      {:else if remediation.status === 'in_progress'}
                        <svg class="h-5 w-5 text-yellow-500 mr-3 animate-spin" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                        </svg>
                      {:else if remediation.status === 'failed'}
                        <svg class="h-5 w-5 text-red-500 mr-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
                        </svg>
                      {:else}
                        <svg class="h-5 w-5 text-gray-400 mr-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                        </svg>
                      {/if}
                      <div>
                        <p class="text-sm font-medium text-gray-900 dark:text-white">{remediation.action}</p>
                        {#if remediation.executedBy}
                          <p class="text-xs text-gray-500 dark:text-gray-400">
                            {remediation.automated ? 'Automated' : `By ${remediation.executedBy}`}
                          </p>
                        {/if}
                      </div>
                    </div>
                    <span
                      class="text-xs font-medium px-2 py-1 rounded"
                      class:bg-green-100={remediation.status === 'completed'}
                      class:text-green-800={remediation.status === 'completed'}
                      class:bg-yellow-100={remediation.status === 'in_progress'}
                      class:text-yellow-800={remediation.status === 'in_progress'}
                      class:bg-red-100={remediation.status === 'failed'}
                      class:text-red-800={remediation.status === 'failed'}
                      class:bg-gray-100={remediation.status === 'pending'}
                      class:text-gray-800={remediation.status === 'pending'}
                    >
                      {remediation.status}
                    </span>
                  </div>
                {/each}
              </div>
            </div>
          {/if}

        {:else if activeTab === 'ai-analysis'}
          <!-- AI Analysis Tab -->
          <div class="space-y-6">
            <!-- Confidence Overview -->
            {#if incident.rootCauseAnalysis}
              <div class="card p-6">
                <div class="flex items-center justify-between mb-4">
                  <h2 class="text-lg font-semibold text-gray-900 dark:text-white">Analysis Confidence</h2>
                </div>
                <div class="flex items-center space-x-8">
                  <ConfidenceIndicator
                    confidence={incident.rootCauseAnalysis.confidence}
                    size="lg"
                    explanation="Overall confidence in the AI analysis. This score is calculated based on evidence quality, pattern matching strength, and historical data availability."
                  />
                  <div class="flex-1">
                    <h3 class="text-sm font-medium text-gray-900 dark:text-white mb-2">What influences this score?</h3>
                    <ul class="space-y-1 text-sm text-gray-600 dark:text-gray-400">
                      <li class="flex items-center">
                        <svg class="h-4 w-4 mr-2 text-green-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
                        </svg>
                        Strong log pattern correlation detected
                      </li>
                      <li class="flex items-center">
                        <svg class="h-4 w-4 mr-2 text-green-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
                        </svg>
                        Similar incidents found in knowledge base
                      </li>
                      <li class="flex items-center">
                        <svg class="h-4 w-4 mr-2 text-yellow-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                        </svg>
                        Limited trace data available
                      </li>
                    </ul>
                  </div>
                </div>
              </div>
            {/if}

            <!-- Reasoning Process -->
            <ReasoningExplainer
              steps={aiAnalysisSteps}
              evidencePoints={aiEvidencePoints}
              startedAt={new Date(Date.now() - 360000).toISOString()}
              completedAt={new Date(Date.now() - 120000).toISOString()}
              totalDuration={4849}
            />

            <!-- Alternative Hypotheses -->
            <AlternativeHypotheses
              hypotheses={alternativeHypotheses}
              on:investigate={handleInvestigateHypothesis}
              on:select={handleSelectHypothesis}
            />

            <!-- Evidence Panel -->
            <EvidencePanel
              logs={evidenceLogs}
              metrics={evidenceMetrics}
              events={evidenceEvents}
              traces={evidenceTraces}
            />

            <!-- Similar Incidents -->
            <SimilarIncidents
              incidents={similarIncidents}
              on:viewIncident={handleViewSimilarIncident}
              on:applySolution={handleApplySolution}
            />
          </div>

        {:else if activeTab === 'alerts'}
          <div class="card p-6">
            <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Alerts ({incident.alerts.length})</h2>
            <div class="space-y-4">
              {#each incident.alerts as alert}
                <div class="p-4 rounded-lg border border-gray-200 dark:border-gray-700">
                  <div class="flex items-start justify-between">
                    <div>
                      <div class="flex items-center space-x-2 mb-1">
                        <StatusBadge severity={alert.severity} size="sm" />
                        <span class="text-xs text-gray-500 dark:text-gray-400">{alert.type}</span>
                      </div>
                      <h3 class="font-medium text-gray-900 dark:text-white">{alert.name}</h3>
                      <p class="text-sm text-gray-600 dark:text-gray-400 mt-1">{alert.message}</p>
                    </div>
                    <span class="text-xs text-gray-500 dark:text-gray-400">
                      {formatDistanceToNow(new Date(alert.startsAt), { addSuffix: true })}
                    </span>
                  </div>
                  {#if Object.keys(alert.labels).length > 0}
                    <div class="mt-3 flex flex-wrap gap-1">
                      {#each Object.entries(alert.labels) as [key, value]}
                        <span class="inline-flex items-center px-2 py-0.5 rounded text-xs bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-300">
                          {key}: {value}
                        </span>
                      {/each}
                    </div>
                  {/if}
                </div>
              {/each}
            </div>
          </div>
        {:else if activeTab === 'timeline'}
          <div class="card p-6">
            <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Event Timeline</h2>
            <IncidentTimeline events={incident.events} />
          </div>
        {:else if activeTab === 'logs'}
          <div class="card p-6">
            <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Logs</h2>
            {#if incident.logs && incident.logs.length > 0}
              <div class="bg-gray-900 rounded-lg p-4 overflow-x-auto">
                <pre class="text-xs text-green-400 font-mono whitespace-pre-wrap">{incident.logs.join('\n')}</pre>
              </div>
            {:else}
              <p class="text-gray-500 dark:text-gray-400">No logs available for this incident.</p>
            {/if}
          </div>
        {:else if activeTab === 'metrics'}
          <div class="card p-6">
            <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Metrics</h2>
            {#if incident.metrics && incident.metrics.length > 0}
              <p class="text-gray-500 dark:text-gray-400">Metrics visualization coming soon.</p>
            {:else}
              <p class="text-gray-500 dark:text-gray-400">No metrics available for this incident.</p>
            {/if}
          </div>
        {/if}
      </div>

      <!-- Sidebar -->
      <div class="lg:col-span-1 space-y-6">
        <!-- Details -->
        <div class="card p-6">
          <h3 class="text-sm font-semibold text-gray-900 dark:text-white mb-4">Details</h3>
          <dl class="space-y-3 text-sm">
            <div class="flex justify-between">
              <dt class="text-gray-500 dark:text-gray-400">ID</dt>
              <dd class="text-gray-900 dark:text-white font-mono">{incident.id}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-gray-500 dark:text-gray-400">Source</dt>
              <dd class="text-gray-900 dark:text-white">{incident.source}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-gray-500 dark:text-gray-400">Created</dt>
              <dd class="text-gray-900 dark:text-white">{format(new Date(incident.createdAt), 'PPp')}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-gray-500 dark:text-gray-400">Updated</dt>
              <dd class="text-gray-900 dark:text-white">{format(new Date(incident.updatedAt), 'PPp')}</dd>
            </div>
            {#if incident.acknowledgedAt}
              <div class="flex justify-between">
                <dt class="text-gray-500 dark:text-gray-400">Acknowledged</dt>
                <dd class="text-gray-900 dark:text-white">{format(new Date(incident.acknowledgedAt), 'PPp')}</dd>
              </div>
            {/if}
            {#if incident.resolvedAt}
              <div class="flex justify-between">
                <dt class="text-gray-500 dark:text-gray-400">Resolved</dt>
                <dd class="text-gray-900 dark:text-white">{format(new Date(incident.resolvedAt), 'PPp')}</dd>
              </div>
            {/if}
          </dl>
        </div>

        <!-- AI Quick Stats (if root cause analysis exists) -->
        {#if incident.rootCauseAnalysis}
          <div class="card p-6">
            <h3 class="text-sm font-semibold text-gray-900 dark:text-white mb-4 flex items-center">
              <svg class="h-4 w-4 mr-2 text-indigo-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
              </svg>
              AI Analysis
            </h3>
            <div class="space-y-4">
              <div class="flex items-center justify-between">
                <span class="text-sm text-gray-500 dark:text-gray-400">Confidence</span>
                <ConfidenceIndicator
                  confidence={incident.rootCauseAnalysis.confidence}
                  size="sm"
                  showLabel={false}
                  showTooltip={false}
                />
              </div>
              <div class="flex items-center justify-between">
                <span class="text-sm text-gray-500 dark:text-gray-400">Hypotheses</span>
                <span class="text-sm font-medium text-gray-900 dark:text-white">{alternativeHypotheses.length}</span>
              </div>
              <div class="flex items-center justify-between">
                <span class="text-sm text-gray-500 dark:text-gray-400">Similar Incidents</span>
                <span class="text-sm font-medium text-gray-900 dark:text-white">{similarIncidents.length}</span>
              </div>
              <div class="flex items-center justify-between">
                <span class="text-sm text-gray-500 dark:text-gray-400">Evidence Points</span>
                <span class="text-sm font-medium text-gray-900 dark:text-white">{aiEvidencePoints.length}</span>
              </div>
            </div>
            <button
              on:click={() => (activeTab = 'ai-analysis')}
              class="mt-4 w-full text-center text-sm text-primary-600 dark:text-primary-400 hover:text-primary-700 dark:hover:text-primary-300"
            >
              View Full Analysis
            </button>
          </div>
        {/if}

        <!-- Recent Timeline -->
        <div class="card p-6">
          <h3 class="text-sm font-semibold text-gray-900 dark:text-white mb-4">Recent Activity</h3>
          <IncidentTimeline events={incident.events} maxItems={5} />
        </div>
      </div>
    </div>
  </div>

  <!-- Resolve Modal -->
  {#if showResolveModal}
    <div class="fixed inset-0 z-50 overflow-y-auto">
      <div class="flex items-center justify-center min-h-screen px-4">
        <div class="fixed inset-0 bg-black bg-opacity-50" on:click={() => (showResolveModal = false)}></div>
        <div class="relative bg-white dark:bg-gray-800 rounded-lg shadow-xl max-w-md w-full p-6">
          <h3 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Resolve Incident</h3>
          <textarea
            bind:value={resolution}
            placeholder="Describe the resolution..."
            class="w-full h-32 px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-gray-100 focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          ></textarea>
          <div class="mt-4 flex justify-end space-x-3">
            <button on:click={() => (showResolveModal = false)} class="btn-secondary">Cancel</button>
            <button on:click={handleResolve} class="btn-success">Resolve</button>
          </div>
        </div>
      </div>
    </div>
  {/if}
{:else}
  <div class="card p-6">
    <div class="text-center">
      <svg class="mx-auto h-12 w-12 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9.172 16.172a4 4 0 015.656 0M9 10h.01M15 10h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
      <h3 class="mt-2 text-sm font-medium text-gray-900 dark:text-white">Incident not found</h3>
      <a href="/incidents" class="mt-4 btn-primary inline-block">Back to Incidents</a>
    </div>
  </div>
{/if}
