<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { incidentStore, sortedIncidents } from '$stores/incidents';
  import IncidentCard from '$components/IncidentCard.svelte';
  import StatusBadge from '$components/StatusBadge.svelte';
  import type { Severity, IncidentStatus } from '$types';

  let searchQuery = '';
  let searchTimeout: ReturnType<typeof setTimeout>;

  const severities: Severity[] = ['critical', 'high', 'medium', 'low', 'info'];
  const statuses: IncidentStatus[] = ['open', 'acknowledged', 'investigating', 'resolved', 'closed'];

  $: filters = $incidentStore.filters;
  $: loading = $incidentStore.loading;
  $: currentPage = $incidentStore.page;
  $: pageSize = $incidentStore.pageSize;
  $: total = $incidentStore.total;
  $: totalPages = Math.ceil(total / pageSize);

  function handleSearch() {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
      incidentStore.setSearchQuery(searchQuery);
      incidentStore.fetchIncidents();
    }, 300);
  }

  function toggleSeverityFilter(severity: Severity) {
    if (filters.severity?.includes(severity)) {
      incidentStore.removeSeverityFilter(severity);
    } else {
      incidentStore.addSeverityFilter(severity);
    }
    incidentStore.fetchIncidents();
  }

  function toggleStatusFilter(status: IncidentStatus) {
    if (filters.status?.includes(status)) {
      incidentStore.removeStatusFilter(status);
    } else {
      incidentStore.addStatusFilter(status);
    }
    incidentStore.fetchIncidents();
  }

  function clearFilters() {
    searchQuery = '';
    incidentStore.clearFilters();
    incidentStore.fetchIncidents();
  }

  function goToPage(page: number) {
    incidentStore.setPage(page);
    incidentStore.fetchIncidents();
  }

  function changePageSize(event: Event) {
    const target = event.target as HTMLSelectElement;
    incidentStore.setPageSize(parseInt(target.value));
    incidentStore.fetchIncidents();
  }

  function changeSortBy(event: Event) {
    const target = event.target as HTMLSelectElement;
    const [sortBy, sortOrder] = target.value.split('-') as [
      'createdAt' | 'updatedAt' | 'severity',
      'asc' | 'desc'
    ];
    incidentStore.setSort(sortBy, sortOrder);
  }

  $: hasFilters =
    (filters.severity && filters.severity.length > 0) ||
    (filters.status && filters.status.length > 0) ||
    filters.search;

  onMount(async () => {
    await incidentStore.fetchIncidents();
    incidentStore.subscribeToUpdates();
  });

  onDestroy(() => {
    incidentStore.unsubscribeFromUpdates();
    clearTimeout(searchTimeout);
  });
</script>

<svelte:head>
  <title>Incidents - Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
  <!-- Page Header -->
  <div class="flex items-center justify-between">
    <div>
      <h1 class="text-2xl font-bold text-gray-900 dark:text-white">Incidents</h1>
      <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
        Browse and filter all incidents
      </p>
    </div>
    <button class="btn-primary">
      <svg class="h-4 w-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
      </svg>
      Create Incident
    </button>
  </div>

  <!-- Filters -->
  <div class="card p-6">
    <div class="space-y-4">
      <!-- Search Bar -->
      <div class="flex items-center space-x-4">
        <div class="flex-1 relative">
          <input
            type="text"
            placeholder="Search incidents by title, service, or description..."
            bind:value={searchQuery}
            on:input={handleSearch}
            class="w-full pl-10 pr-4 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-gray-100 focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          />
          <svg
            class="absolute left-3 top-2.5 h-5 w-5 text-gray-400"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
            />
          </svg>
        </div>

        <select
          on:change={changeSortBy}
          class="px-4 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-gray-100 focus:ring-2 focus:ring-primary-500 focus:border-transparent"
        >
          <option value="createdAt-desc">Newest First</option>
          <option value="createdAt-asc">Oldest First</option>
          <option value="updatedAt-desc">Recently Updated</option>
          <option value="severity-asc">Severity (High to Low)</option>
          <option value="severity-desc">Severity (Low to High)</option>
        </select>

        {#if hasFilters}
          <button on:click={clearFilters} class="btn-secondary text-sm">
            <svg class="h-4 w-4 mr-1" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
            Clear Filters
          </button>
        {/if}
      </div>

      <!-- Filter Chips -->
      <div class="flex flex-wrap gap-4">
        <!-- Severity Filters -->
        <div class="flex items-center space-x-2">
          <span class="text-sm font-medium text-gray-700 dark:text-gray-300">Severity:</span>
          <div class="flex flex-wrap gap-2">
            {#each severities as severity}
              <button
                on:click={() => toggleSeverityFilter(severity)}
                class="px-3 py-1 rounded-full text-xs font-medium transition-all duration-200"
                class:ring-2={filters.severity?.includes(severity)}
                class:ring-primary-500={filters.severity?.includes(severity)}
                class:bg-red-100={severity === 'critical'}
                class:text-red-800={severity === 'critical'}
                class:dark:bg-red-900={severity === 'critical'}
                class:dark:text-red-200={severity === 'critical'}
                class:bg-orange-100={severity === 'high'}
                class:text-orange-800={severity === 'high'}
                class:dark:bg-orange-900={severity === 'high'}
                class:dark:text-orange-200={severity === 'high'}
                class:bg-yellow-100={severity === 'medium'}
                class:text-yellow-800={severity === 'medium'}
                class:dark:bg-yellow-900={severity === 'medium'}
                class:dark:text-yellow-200={severity === 'medium'}
                class:bg-green-100={severity === 'low'}
                class:text-green-800={severity === 'low'}
                class:dark:bg-green-900={severity === 'low'}
                class:dark:text-green-200={severity === 'low'}
                class:bg-blue-100={severity === 'info'}
                class:text-blue-800={severity === 'info'}
                class:dark:bg-blue-900={severity === 'info'}
                class:dark:text-blue-200={severity === 'info'}
              >
                {severity.charAt(0).toUpperCase() + severity.slice(1)}
              </button>
            {/each}
          </div>
        </div>

        <!-- Status Filters -->
        <div class="flex items-center space-x-2">
          <span class="text-sm font-medium text-gray-700 dark:text-gray-300">Status:</span>
          <div class="flex flex-wrap gap-2">
            {#each statuses as status}
              <button
                on:click={() => toggleStatusFilter(status)}
                class="px-3 py-1 rounded-full text-xs font-medium transition-all duration-200"
                class:ring-2={filters.status?.includes(status)}
                class:ring-primary-500={filters.status?.includes(status)}
                class:bg-red-100={status === 'open'}
                class:text-red-800={status === 'open'}
                class:dark:bg-red-900={status === 'open'}
                class:dark:text-red-200={status === 'open'}
                class:bg-orange-100={status === 'acknowledged'}
                class:text-orange-800={status === 'acknowledged'}
                class:dark:bg-orange-900={status === 'acknowledged'}
                class:dark:text-orange-200={status === 'acknowledged'}
                class:bg-yellow-100={status === 'investigating'}
                class:text-yellow-800={status === 'investigating'}
                class:dark:bg-yellow-900={status === 'investigating'}
                class:dark:text-yellow-200={status === 'investigating'}
                class:bg-green-100={status === 'resolved'}
                class:text-green-800={status === 'resolved'}
                class:dark:bg-green-900={status === 'resolved'}
                class:dark:text-green-200={status === 'resolved'}
                class:bg-gray-100={status === 'closed'}
                class:text-gray-800={status === 'closed'}
                class:dark:bg-gray-700={status === 'closed'}
                class:dark:text-gray-200={status === 'closed'}
              >
                {status.charAt(0).toUpperCase() + status.slice(1)}
              </button>
            {/each}
          </div>
        </div>
      </div>
    </div>
  </div>

  <!-- Results -->
  <div class="card">
    {#if loading}
      <div class="flex items-center justify-center h-64">
        <div class="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600"></div>
      </div>
    {:else if $sortedIncidents.length > 0}
      <!-- Incidents Table -->
      <div class="overflow-x-auto">
        <table class="table">
          <thead>
            <tr>
              <th>Incident</th>
              <th>Severity</th>
              <th>Status</th>
              <th>Service</th>
              <th>Environment</th>
              <th>Alerts</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-200 dark:divide-gray-700">
            {#each $sortedIncidents as incident (incident.id)}
              <tr>
                <td>
                  <a
                    href="/incidents/{incident.id}"
                    class="font-medium text-primary-600 dark:text-primary-400 hover:underline"
                  >
                    {incident.title}
                  </a>
                </td>
                <td>
                  <StatusBadge severity={incident.severity} />
                </td>
                <td>
                  <StatusBadge status={incident.status} />
                </td>
                <td class="text-gray-600 dark:text-gray-400">{incident.service}</td>
                <td>
                  <span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-gray-100 dark:bg-gray-700 text-gray-800 dark:text-gray-200">
                    {incident.environment}
                  </span>
                </td>
                <td class="text-gray-600 dark:text-gray-400">{incident.alertCount}</td>
                <td class="text-gray-500 dark:text-gray-400 text-sm">
                  {new Date(incident.createdAt).toLocaleString()}
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>

      <!-- Pagination -->
      <div class="px-6 py-4 border-t border-gray-200 dark:border-gray-700 flex items-center justify-between">
        <div class="flex items-center space-x-4">
          <span class="text-sm text-gray-700 dark:text-gray-300">
            Showing {(currentPage - 1) * pageSize + 1} to {Math.min(currentPage * pageSize, total)} of {total} results
          </span>
          <select
            on:change={changePageSize}
            value={pageSize}
            class="px-3 py-1 rounded border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-sm text-gray-900 dark:text-gray-100"
          >
            <option value={10}>10 per page</option>
            <option value={20}>20 per page</option>
            <option value={50}>50 per page</option>
            <option value={100}>100 per page</option>
          </select>
        </div>

        <div class="flex items-center space-x-2">
          <button
            on:click={() => goToPage(currentPage - 1)}
            disabled={currentPage === 1}
            class="p-2 rounded-lg border border-gray-300 dark:border-gray-600 disabled:opacity-50 disabled:cursor-not-allowed hover:bg-gray-100 dark:hover:bg-gray-700"
          >
            <svg class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7" />
            </svg>
          </button>

          {#each Array(Math.min(5, totalPages)) as _, i}
            {@const pageNum =
              totalPages <= 5
                ? i + 1
                : currentPage <= 3
                  ? i + 1
                  : currentPage >= totalPages - 2
                    ? totalPages - 4 + i
                    : currentPage - 2 + i}
            <button
              on:click={() => goToPage(pageNum)}
              class="px-4 py-2 rounded-lg text-sm font-medium transition-colors"
              class:bg-primary-600={pageNum === currentPage}
              class:text-white={pageNum === currentPage}
              class:border={pageNum !== currentPage}
              class:border-gray-300={pageNum !== currentPage}
              class:dark:border-gray-600={pageNum !== currentPage}
              class:hover:bg-gray-100={pageNum !== currentPage}
              class:dark:hover:bg-gray-700={pageNum !== currentPage}
            >
              {pageNum}
            </button>
          {/each}

          <button
            on:click={() => goToPage(currentPage + 1)}
            disabled={currentPage === totalPages}
            class="p-2 rounded-lg border border-gray-300 dark:border-gray-600 disabled:opacity-50 disabled:cursor-not-allowed hover:bg-gray-100 dark:hover:bg-gray-700"
          >
            <svg class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
            </svg>
          </button>
        </div>
      </div>
    {:else}
      <div class="text-center py-12">
        <svg class="mx-auto h-12 w-12 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
        <h3 class="mt-2 text-sm font-medium text-gray-900 dark:text-white">No incidents found</h3>
        <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
          {hasFilters ? 'Try adjusting your filters.' : 'No incidents have been reported yet.'}
        </p>
      </div>
    {/if}
  </div>
</div>
