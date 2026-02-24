<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { goto } from '$app/navigation';
  import ServiceMap from '$lib/components/visualizations/ServiceMap.svelte';
  import ServiceNode from '$lib/components/visualizations/ServiceNode.svelte';
  import ServiceMapControls from '$lib/components/visualizations/ServiceMapControls.svelte';
  import ServiceMapLegend from '$lib/components/visualizations/ServiceMapLegend.svelte';
  import Card from '$lib/components/common/Card.svelte';
  import Button from '$lib/components/common/Button.svelte';
  import {
    serviceMapStore,
    filteredNodes,
    filteredEdges,
    availableNamespaces,
    serviceStats,
    selectedNode,
    type ServiceNode as ServiceNodeType,
    type HealthStatus
  } from '$lib/stores/serviceMap';

  let serviceMapComponent: ServiceMap;
  let containerWidth = 1200;
  let containerHeight = 700;
  let containerRef: HTMLDivElement;

  // Tooltip state
  let tooltip: { node: ServiceNodeType; x: number; y: number } | null = null;

  // Selected service details panel
  let showDetailsPanel = false;

  onMount(async () => {
    await serviceMapStore.fetchServiceMap();
    serviceMapStore.startAutoRefresh();

    // Handle resize
    const resizeObserver = new ResizeObserver(entries => {
      for (const entry of entries) {
        containerWidth = entry.contentRect.width;
        containerHeight = Math.max(entry.contentRect.height, 500);
      }
    });

    if (containerRef) {
      resizeObserver.observe(containerRef);
    }

    return () => {
      resizeObserver.disconnect();
    };
  });

  onDestroy(() => {
    serviceMapStore.unsubscribeFromUpdates();
  });

  function handleNodeClick(event: CustomEvent<ServiceNodeType>) {
    const node = event.detail;
    serviceMapStore.setSelectedNode(node.id);
    showDetailsPanel = true;
  }

  function handleNodeDblClick(event: CustomEvent<ServiceNodeType>) {
    const node = event.detail;
    serviceMapStore.focusOnService(node.id);
    if (serviceMapComponent) {
      serviceMapComponent.focusOnNode(node.id);
    }
  }

  function handleNodeHover(event: CustomEvent<ServiceNodeType | null>) {
    const node = event.detail;
    serviceMapStore.setHoveredNode(node?.id || null);

    if (node) {
      // Position tooltip near the cursor
      tooltip = {
        node,
        x: 0, // Would need mouse position
        y: 0
      };
    } else {
      tooltip = null;
    }
  }

  function handleBackgroundClick() {
    serviceMapStore.setSelectedNode(null);
    showDetailsPanel = false;
  }

  function handleZoomIn() {
    serviceMapComponent?.zoomIn();
  }

  function handleZoomOut() {
    serviceMapComponent?.zoomOut();
  }

  function handleResetZoom() {
    serviceMapComponent?.resetZoom();
  }

  function handleFitToScreen() {
    serviceMapComponent?.fitToScreen();
  }

  function handleRefresh() {
    serviceMapStore.fetchServiceMap();
  }

  function handleSearch(event: CustomEvent<string>) {
    serviceMapStore.setSearchQuery(event.detail);
  }

  function handleNamespaceChange(event: CustomEvent<string[]>) {
    serviceMapStore.setNamespaceFilter(event.detail);
  }

  function handleStatusChange(event: CustomEvent<HealthStatus[]>) {
    serviceMapStore.setStatusFilter(event.detail);
  }

  function handleToggleHealthy() {
    serviceMapStore.toggleShowHealthy();
  }

  function handleToggleAutoRefresh() {
    serviceMapStore.setAutoRefresh(!$serviceMapStore.autoRefresh);
  }

  function handleClearFilters() {
    serviceMapStore.setFilters({
      namespaces: [],
      statuses: [],
      searchQuery: '',
      showHealthy: true,
      focusedServiceId: null
    });
  }

  function handleClearFocus() {
    serviceMapStore.focusOnService(null);
    serviceMapComponent?.fitToScreen();
  }

  function navigateToIncidents(service: string) {
    goto(`/incidents?service=${encodeURIComponent(service)}`);
  }

  function formatLatency(latency: number): string {
    if (latency < 1000) return `${latency.toFixed(0)}ms`;
    return `${(latency / 1000).toFixed(2)}s`;
  }

  $: isFocused = $serviceMapStore.filters.focusedServiceId !== null;
</script>

<svelte:head>
  <title>Service Map - Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
  <!-- Page Header -->
  <div class="flex items-center justify-between">
    <div>
      <h1 class="text-2xl font-bold text-gray-900 dark:text-white">Service Dependency Map</h1>
      <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
        Visualize service dependencies and monitor health status across your infrastructure
      </p>
    </div>
    <div class="flex items-center space-x-3">
      {#if isFocused}
        <Button variant="secondary" on:click={handleClearFocus}>
          <svg class="w-4 h-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
          </svg>
          Clear Focus
        </Button>
      {/if}
      {#if $serviceMapStore.lastUpdated}
        <span class="text-xs text-gray-500 dark:text-gray-400">
          Last updated: {$serviceMapStore.lastUpdated.toLocaleTimeString()}
        </span>
      {/if}
    </div>
  </div>

  <!-- Stats Overview -->
  <div class="grid grid-cols-2 md:grid-cols-5 gap-4">
    <div class="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4">
      <div class="flex items-center justify-between">
        <span class="text-sm font-medium text-gray-500 dark:text-gray-400">Total Services</span>
        <span class="text-2xl font-bold text-gray-900 dark:text-white">{$serviceStats.total}</span>
      </div>
    </div>
    <div class="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4">
      <div class="flex items-center justify-between">
        <span class="text-sm font-medium text-green-600 dark:text-green-400">Healthy</span>
        <span class="text-2xl font-bold text-green-600 dark:text-green-400">{$serviceStats.healthy}</span>
      </div>
    </div>
    <div class="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4">
      <div class="flex items-center justify-between">
        <span class="text-sm font-medium text-yellow-600 dark:text-yellow-400">Degraded</span>
        <span class="text-2xl font-bold text-yellow-600 dark:text-yellow-400">{$serviceStats.degraded}</span>
      </div>
    </div>
    <div class="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4">
      <div class="flex items-center justify-between">
        <span class="text-sm font-medium text-red-600 dark:text-red-400">Critical</span>
        <span class="text-2xl font-bold text-red-600 dark:text-red-400">{$serviceStats.critical}</span>
      </div>
    </div>
    <div class="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4">
      <div class="flex items-center justify-between">
        <span class="text-sm font-medium text-orange-600 dark:text-orange-400">With Incidents</span>
        <span class="text-2xl font-bold text-orange-600 dark:text-orange-400">{$serviceStats.withIncidents}</span>
      </div>
    </div>
  </div>

  <!-- Main Content -->
  <div class="flex gap-6">
    <!-- Service Map -->
    <div class="flex-1">
      <div
        bind:this={containerRef}
        class="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 overflow-hidden"
        style="height: {containerHeight}px; min-height: 500px;"
      >
        {#if $serviceMapStore.loading && $filteredNodes.length === 0}
          <div class="flex items-center justify-center h-full">
            <div class="text-center">
              <div class="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mx-auto mb-4"></div>
              <p class="text-gray-500 dark:text-gray-400">Loading service map...</p>
            </div>
          </div>
        {:else if $serviceMapStore.error}
          <div class="flex items-center justify-center h-full">
            <div class="text-center">
              <svg class="w-12 h-12 text-red-500 mx-auto mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
              </svg>
              <p class="text-red-600 dark:text-red-400 font-medium">{$serviceMapStore.error}</p>
              <Button variant="secondary" size="sm" on:click={handleRefresh} class="mt-4">
                Try Again
              </Button>
            </div>
          </div>
        {:else if $filteredNodes.length === 0}
          <div class="flex items-center justify-center h-full">
            <div class="text-center">
              <svg class="w-12 h-12 text-gray-400 mx-auto mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9.172 16.172a4 4 0 015.656 0M9 10h.01M15 10h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              <p class="text-gray-500 dark:text-gray-400">No services match your filters</p>
              <Button variant="ghost" size="sm" on:click={handleClearFilters} class="mt-2">
                Clear Filters
              </Button>
            </div>
          </div>
        {:else}
          <ServiceMap
            bind:this={serviceMapComponent}
            nodes={$filteredNodes}
            edges={$filteredEdges}
            selectedNodeId={$serviceMapStore.selectedNodeId}
            hoveredNodeId={$serviceMapStore.hoveredNodeId}
            width={containerWidth}
            height={containerHeight}
            showMinimap={true}
            showLegend={true}
            showControls={true}
            on:nodeClick={handleNodeClick}
            on:nodeDblClick={handleNodeDblClick}
            on:nodeHover={handleNodeHover}
            on:backgroundClick={handleBackgroundClick}
          />
        {/if}
      </div>
    </div>

    <!-- Controls Sidebar -->
    <div class="w-64 space-y-4 flex-shrink-0">
      <ServiceMapControls
        namespaces={$availableNamespaces}
        selectedNamespaces={$serviceMapStore.filters.namespaces}
        selectedStatuses={$serviceMapStore.filters.statuses}
        searchQuery={$serviceMapStore.filters.searchQuery}
        showHealthy={$serviceMapStore.filters.showHealthy}
        autoRefresh={$serviceMapStore.autoRefresh}
        isLoading={$serviceMapStore.loading}
        on:zoomIn={handleZoomIn}
        on:zoomOut={handleZoomOut}
        on:resetZoom={handleResetZoom}
        on:fitToScreen={handleFitToScreen}
        on:refresh={handleRefresh}
        on:search={handleSearch}
        on:namespaceChange={handleNamespaceChange}
        on:statusChange={handleStatusChange}
        on:toggleHealthy={handleToggleHealthy}
        on:toggleAutoRefresh={handleToggleAutoRefresh}
        on:clearFilters={handleClearFilters}
      />
    </div>
  </div>

  <!-- Selected Service Details Panel -->
  {#if showDetailsPanel && $selectedNode}
    <div class="fixed inset-0 z-50 overflow-hidden" role="dialog" aria-modal="true">
      <div class="absolute inset-0 bg-gray-500 bg-opacity-25 dark:bg-gray-900 dark:bg-opacity-50" on:click={handleBackgroundClick}></div>

      <div class="absolute right-0 top-0 h-full w-full max-w-md bg-white dark:bg-gray-800 shadow-xl">
        <div class="flex flex-col h-full">
          <!-- Header -->
          <div class="flex items-center justify-between px-6 py-4 border-b border-gray-200 dark:border-gray-700">
            <div class="flex items-center space-x-3">
              <span
                class="w-4 h-4 rounded-full"
                class:bg-green-500={$selectedNode.status === 'healthy'}
                class:bg-yellow-500={$selectedNode.status === 'degraded'}
                class:bg-red-500={$selectedNode.status === 'critical'}
                class:animate-pulse={$selectedNode.status === 'critical'}
              ></span>
              <h2 class="text-lg font-semibold text-gray-900 dark:text-white">{$selectedNode.name}</h2>
            </div>
            <button
              type="button"
              class="p-2 text-gray-400 hover:text-gray-500 dark:hover:text-gray-300 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700"
              on:click={handleBackgroundClick}
            >
              <svg class="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          <!-- Content -->
          <div class="flex-1 overflow-y-auto p-6 space-y-6">
            <!-- Service Node Card -->
            <div class="flex justify-center">
              <ServiceNode node={$selectedNode} selected={true} size="lg" />
            </div>

            <!-- Details Grid -->
            <div class="grid grid-cols-2 gap-4">
              <div class="bg-gray-50 dark:bg-gray-900/50 rounded-lg p-3">
                <dt class="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">Namespace</dt>
                <dd class="mt-1 text-sm font-semibold text-gray-900 dark:text-white">{$selectedNode.namespace}</dd>
              </div>
              <div class="bg-gray-50 dark:bg-gray-900/50 rounded-lg p-3">
                <dt class="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">Type</dt>
                <dd class="mt-1 text-sm font-semibold text-gray-900 dark:text-white capitalize">{$selectedNode.type}</dd>
              </div>
              <div class="bg-gray-50 dark:bg-gray-900/50 rounded-lg p-3">
                <dt class="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">Pods</dt>
                <dd class="mt-1 text-sm font-semibold" class:text-yellow-600={$selectedNode.podCount < $selectedNode.replicas} class:text-gray-900={$selectedNode.podCount >= $selectedNode.replicas} class:dark:text-white={$selectedNode.podCount >= $selectedNode.replicas} class:dark:text-yellow-400={$selectedNode.podCount < $selectedNode.replicas}>
                  {$selectedNode.podCount}/{$selectedNode.replicas}
                </dd>
              </div>
              <div class="bg-gray-50 dark:bg-gray-900/50 rounded-lg p-3">
                <dt class="text-xs font-medium text-gray-500 dark:text-gray-400 uppercase">Status</dt>
                <dd class="mt-1">
                  <span
                    class="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium capitalize"
                    class:bg-green-100={$selectedNode.status === 'healthy'}
                    class:text-green-800={$selectedNode.status === 'healthy'}
                    class:dark:bg-green-900={$selectedNode.status === 'healthy'}
                    class:dark:text-green-200={$selectedNode.status === 'healthy'}
                    class:bg-yellow-100={$selectedNode.status === 'degraded'}
                    class:text-yellow-800={$selectedNode.status === 'degraded'}
                    class:dark:bg-yellow-900={$selectedNode.status === 'degraded'}
                    class:dark:text-yellow-200={$selectedNode.status === 'degraded'}
                    class:bg-red-100={$selectedNode.status === 'critical'}
                    class:text-red-800={$selectedNode.status === 'critical'}
                    class:dark:bg-red-900={$selectedNode.status === 'critical'}
                    class:dark:text-red-200={$selectedNode.status === 'critical'}
                  >
                    {$selectedNode.status}
                  </span>
                </dd>
              </div>
            </div>

            <!-- Metrics -->
            <div class="space-y-4">
              <h3 class="text-sm font-semibold text-gray-900 dark:text-white">Performance Metrics</h3>

              <!-- Latency -->
              <div>
                <div class="flex items-center justify-between mb-1">
                  <span class="text-sm text-gray-600 dark:text-gray-400">Latency</span>
                  <span
                    class="text-sm font-medium"
                    class:text-green-600={$selectedNode.latency < 100}
                    class:text-yellow-600={$selectedNode.latency >= 100 && $selectedNode.latency < 500}
                    class:text-red-600={$selectedNode.latency >= 500}
                  >
                    {formatLatency($selectedNode.latency)}
                  </span>
                </div>
                <div class="h-2 bg-gray-200 dark:bg-gray-700 rounded-full overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    class:bg-green-500={$selectedNode.latency < 100}
                    class:bg-yellow-500={$selectedNode.latency >= 100 && $selectedNode.latency < 500}
                    class:bg-red-500={$selectedNode.latency >= 500}
                    style="width: {Math.min(($selectedNode.latency / 1000) * 100, 100)}%"
                  ></div>
                </div>
              </div>

              <!-- Error Rate -->
              <div>
                <div class="flex items-center justify-between mb-1">
                  <span class="text-sm text-gray-600 dark:text-gray-400">Error Rate</span>
                  <span
                    class="text-sm font-medium"
                    class:text-green-600={$selectedNode.errorRate < 0.01}
                    class:text-yellow-600={$selectedNode.errorRate >= 0.01 && $selectedNode.errorRate < 0.05}
                    class:text-red-600={$selectedNode.errorRate >= 0.05}
                  >
                    {($selectedNode.errorRate * 100).toFixed(2)}%
                  </span>
                </div>
                <div class="h-2 bg-gray-200 dark:bg-gray-700 rounded-full overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    class:bg-green-500={$selectedNode.errorRate < 0.01}
                    class:bg-yellow-500={$selectedNode.errorRate >= 0.01 && $selectedNode.errorRate < 0.05}
                    class:bg-red-500={$selectedNode.errorRate >= 0.05}
                    style="width: {Math.min($selectedNode.errorRate * 100 * 10, 100)}%"
                  ></div>
                </div>
              </div>
            </div>

            <!-- Active Incidents -->
            {#if $selectedNode.incidentCount > 0}
              <div class="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4">
                <div class="flex items-center space-x-2 mb-2">
                  <svg class="w-5 h-5 text-red-600 dark:text-red-400 animate-pulse" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                  </svg>
                  <h3 class="text-sm font-semibold text-red-800 dark:text-red-200">
                    {$selectedNode.incidentCount} Active Incident{$selectedNode.incidentCount !== 1 ? 's' : ''}
                  </h3>
                </div>
                <Button variant="danger" size="sm" fullWidth on:click={() => navigateToIncidents($selectedNode.name)}>
                  View Incidents
                </Button>
              </div>
            {/if}

            <!-- Dependencies -->
            <div>
              <h3 class="text-sm font-semibold text-gray-900 dark:text-white mb-3">Dependencies</h3>
              <div class="space-y-2">
                {#each $filteredEdges.filter(e => e.source === $selectedNode.id || e.target === $selectedNode.id) as edge}
                  {@const isOutgoing = edge.source === $selectedNode.id}
                  {@const connectedNodeId = isOutgoing ? edge.target : edge.source}
                  {@const connectedNode = $filteredNodes.find(n => n.id === connectedNodeId)}
                  {#if connectedNode}
                    <button
                      type="button"
                      class="w-full flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900/50 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-900 transition-colors text-left"
                      on:click={() => serviceMapStore.setSelectedNode(connectedNodeId)}
                    >
                      <div class="flex items-center space-x-3">
                        <span
                          class="w-2.5 h-2.5 rounded-full"
                          class:bg-green-500={connectedNode.status === 'healthy'}
                          class:bg-yellow-500={connectedNode.status === 'degraded'}
                          class:bg-red-500={connectedNode.status === 'critical'}
                        ></span>
                        <div>
                          <p class="text-sm font-medium text-gray-900 dark:text-white">{connectedNode.name}</p>
                          <p class="text-xs text-gray-500 dark:text-gray-400">
                            {isOutgoing ? 'Depends on' : 'Depended by'} - {edge.protocol.toUpperCase()}
                          </p>
                        </div>
                      </div>
                      <div class="text-right text-xs text-gray-500 dark:text-gray-400">
                        <p>{formatLatency(edge.latency)}</p>
                        <p class:text-red-600={edge.errorRate > 0.05}>{(edge.errorRate * 100).toFixed(1)}% err</p>
                      </div>
                    </button>
                  {/if}
                {/each}
              </div>
            </div>
          </div>

          <!-- Footer -->
          <div class="border-t border-gray-200 dark:border-gray-700 px-6 py-4">
            <div class="flex space-x-3">
              <Button variant="primary" fullWidth on:click={() => handleNodeDblClick({ detail: $selectedNode } as CustomEvent<ServiceNodeType>)}>
                Focus on Service
              </Button>
              <Button variant="secondary" fullWidth on:click={() => navigateToIncidents($selectedNode.name)}>
                View Logs
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  {/if}
</div>

<style>
  /* Ensure the service map container takes full height */
  :global(.service-map-container) {
    min-height: 500px;
  }
</style>
