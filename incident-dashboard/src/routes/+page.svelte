<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { incidentStore, activeIncidents, criticalIncidents } from '$stores/incidents';
  import IncidentCard from '$components/IncidentCard.svelte';
  import StatusBadge from '$components/StatusBadge.svelte';
  import type { Severity } from '$types';

  let loading = true;

  const severities: Severity[] = ['critical', 'high', 'medium', 'low', 'info'];

  const severityLabels: Record<Severity, string> = {
    critical: 'Critical',
    high: 'High',
    medium: 'Medium',
    low: 'Low',
    info: 'Info'
  };

  $: stats = $incidentStore.stats;
  $: recentIncidents = $incidentStore.incidents.slice(0, 5);

  onMount(async () => {
    await Promise.all([incidentStore.fetchIncidents(), incidentStore.fetchStats()]);
    incidentStore.subscribeToUpdates();
    loading = false;
  });

  onDestroy(() => {
    incidentStore.unsubscribeFromUpdates();
  });
</script>

<svelte:head>
  <title>Dashboard - Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
  <!-- Page Header -->
  <div class="flex items-center justify-between">
    <div>
      <h1 class="text-2xl font-bold text-gray-900 dark:text-white">Dashboard</h1>
      <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
        Monitor and manage system incidents across all services
      </p>
    </div>
    <div class="flex items-center space-x-3">
      <a href="/incidents" class="btn-secondary">View All Incidents</a>
      <button class="btn-primary">
        <svg class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
        </svg>
        Create Incident
      </button>
    </div>
  </div>

  {#if loading}
    <div class="flex items-center justify-center h-64">
      <div class="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600"></div>
    </div>
  {:else}
    <!-- Stats Overview -->
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
      <!-- Total Active -->
      <div class="card p-6">
        <div class="flex items-center">
          <div class="p-3 rounded-full bg-red-100 dark:bg-red-900">
            <svg class="h-6 w-6 text-red-600 dark:text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
          </div>
          <div class="ml-4">
            <p class="text-sm font-medium text-gray-500 dark:text-gray-400">Active Incidents</p>
            <p class="text-2xl font-bold text-gray-900 dark:text-white">
              {stats ? stats.open + stats.acknowledged + stats.investigating : 0}
            </p>
          </div>
        </div>
      </div>

      <!-- Critical -->
      <div class="card p-6">
        <div class="flex items-center">
          <div class="p-3 rounded-full bg-red-100 dark:bg-red-900">
            <svg class="h-6 w-6 text-red-600 dark:text-red-400 animate-pulse" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
            </svg>
          </div>
          <div class="ml-4">
            <p class="text-sm font-medium text-gray-500 dark:text-gray-400">Critical</p>
            <p class="text-2xl font-bold text-red-600 dark:text-red-400">
              {stats?.bySeverity?.critical ?? 0}
            </p>
          </div>
        </div>
      </div>

      <!-- MTTR -->
      <div class="card p-6">
        <div class="flex items-center">
          <div class="p-3 rounded-full bg-blue-100 dark:bg-blue-900">
            <svg class="h-6 w-6 text-blue-600 dark:text-blue-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </div>
          <div class="ml-4">
            <p class="text-sm font-medium text-gray-500 dark:text-gray-400">MTTR</p>
            <p class="text-2xl font-bold text-gray-900 dark:text-white">
              {stats?.mttr ? `${Math.round(stats.mttr / 60)}m` : '--'}
            </p>
          </div>
        </div>
      </div>

      <!-- Resolved Today -->
      <div class="card p-6">
        <div class="flex items-center">
          <div class="p-3 rounded-full bg-green-100 dark:bg-green-900">
            <svg class="h-6 w-6 text-green-600 dark:text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </div>
          <div class="ml-4">
            <p class="text-sm font-medium text-gray-500 dark:text-gray-400">Resolved</p>
            <p class="text-2xl font-bold text-green-600 dark:text-green-400">
              {stats?.resolved ?? 0}
            </p>
          </div>
        </div>
      </div>
    </div>

    <!-- Severity Distribution -->
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div class="lg:col-span-1 card p-6">
        <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">By Severity</h2>
        <div class="space-y-4">
          {#each severities as severity}
            <div class="flex items-center justify-between">
              <StatusBadge {severity} />
              <div class="flex items-center">
                <div class="w-32 bg-gray-200 dark:bg-gray-700 rounded-full h-2 mr-3">
                  <div
                    class="h-2 rounded-full transition-all duration-500"
                    class:bg-red-500={severity === 'critical'}
                    class:bg-orange-500={severity === 'high'}
                    class:bg-yellow-500={severity === 'medium'}
                    class:bg-green-500={severity === 'low'}
                    class:bg-blue-500={severity === 'info'}
                    style="width: {stats?.bySeverity && stats.total > 0
                      ? ((stats.bySeverity[severity] || 0) / stats.total) * 100
                      : 0}%"
                  ></div>
                </div>
                <span class="text-sm font-medium text-gray-700 dark:text-gray-300 w-8 text-right">
                  {stats?.bySeverity?.[severity] ?? 0}
                </span>
              </div>
            </div>
          {/each}
        </div>
      </div>

      <div class="lg:col-span-2 card p-6">
        <div class="flex items-center justify-between mb-4">
          <h2 class="text-lg font-semibold text-gray-900 dark:text-white">Recent Incidents</h2>
          <a href="/incidents" class="text-sm text-primary-600 dark:text-primary-400 hover:underline">
            View all
          </a>
        </div>

        {#if recentIncidents.length > 0}
          <div class="space-y-3">
            {#each recentIncidents as incident (incident.id)}
              <IncidentCard {incident} compact />
            {/each}
          </div>
        {:else}
          <div class="text-center py-12">
            <svg class="mx-auto h-12 w-12 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <h3 class="mt-2 text-sm font-medium text-gray-900 dark:text-white">No incidents</h3>
            <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
              All systems are operating normally.
            </p>
          </div>
        {/if}
      </div>
    </div>

    <!-- Critical Incidents Alert -->
    {#if $criticalIncidents.length > 0}
      <div class="card border-red-300 dark:border-red-700 bg-red-50 dark:bg-red-900/20 p-6">
        <div class="flex items-start">
          <div class="flex-shrink-0">
            <svg class="h-6 w-6 text-red-600 dark:text-red-400 animate-pulse" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
          </div>
          <div class="ml-3 flex-1">
            <h3 class="text-sm font-medium text-red-800 dark:text-red-200">
              {$criticalIncidents.length} Critical Incident{$criticalIncidents.length !== 1 ? 's' : ''} Requiring Attention
            </h3>
            <div class="mt-4 space-y-2">
              {#each $criticalIncidents.slice(0, 3) as incident (incident.id)}
                <a
                  href="/incidents/{incident.id}"
                  class="block p-3 bg-white dark:bg-gray-800 rounded-lg hover:shadow-md transition-shadow"
                >
                  <div class="flex items-center justify-between">
                    <span class="font-medium text-gray-900 dark:text-white">{incident.title}</span>
                    <StatusBadge status={incident.status} size="sm" />
                  </div>
                </a>
              {/each}
            </div>
          </div>
        </div>
      </div>
    {/if}

    <!-- Status Summary -->
    <div class="card p-6">
      <h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Status Summary</h2>
      <div class="grid grid-cols-2 md:grid-cols-5 gap-4">
        <div class="text-center p-4 rounded-lg bg-red-50 dark:bg-red-900/20">
          <p class="text-2xl font-bold text-red-600 dark:text-red-400">{stats?.open ?? 0}</p>
          <p class="text-sm text-red-700 dark:text-red-300">Open</p>
        </div>
        <div class="text-center p-4 rounded-lg bg-orange-50 dark:bg-orange-900/20">
          <p class="text-2xl font-bold text-orange-600 dark:text-orange-400">{stats?.acknowledged ?? 0}</p>
          <p class="text-sm text-orange-700 dark:text-orange-300">Acknowledged</p>
        </div>
        <div class="text-center p-4 rounded-lg bg-yellow-50 dark:bg-yellow-900/20">
          <p class="text-2xl font-bold text-yellow-600 dark:text-yellow-400">{stats?.investigating ?? 0}</p>
          <p class="text-sm text-yellow-700 dark:text-yellow-300">Investigating</p>
        </div>
        <div class="text-center p-4 rounded-lg bg-green-50 dark:bg-green-900/20">
          <p class="text-2xl font-bold text-green-600 dark:text-green-400">{stats?.resolved ?? 0}</p>
          <p class="text-sm text-green-700 dark:text-green-300">Resolved</p>
        </div>
        <div class="text-center p-4 rounded-lg bg-gray-50 dark:bg-gray-800">
          <p class="text-2xl font-bold text-gray-600 dark:text-gray-400">{stats?.closed ?? 0}</p>
          <p class="text-sm text-gray-700 dark:text-gray-300">Closed</p>
        </div>
      </div>
    </div>
  {/if}
</div>
