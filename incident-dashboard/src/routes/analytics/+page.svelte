<script lang="ts">
	import { onMount } from 'svelte';
	import Card from '$lib/components/common/Card.svelte';
	import Loading from '$lib/components/common/Loading.svelte';
	import IncidentTrendChart from '$lib/components/charts/IncidentTrendChart.svelte';
	import MTTRChart from '$lib/components/charts/MTTRChart.svelte';
	import SeverityDistribution from '$lib/components/charts/SeverityDistribution.svelte';
	import ErrorBudgetGauge from '$lib/components/charts/ErrorBudgetGauge.svelte';
	import ServiceHealthMap from '$lib/components/charts/ServiceHealthMap.svelte';
	import CostSavingsCalculator from '$lib/components/analytics/CostSavingsCalculator.svelte';
	import type { ServiceHealth } from '$lib/types';

	// Tab state
	let activeTab: 'overview' | 'cost-savings' = 'overview';

	// Date range state
	let dateRange: 'today' | '7d' | '30d' | '90d' | 'custom' = '30d';
	let customStartDate = '';
	let customEndDate = '';

	// Loading state
	let loading = true;

	// Metrics data
	let mttr = 0; // Mean Time To Resolve (minutes)
	let mttd = 0; // Mean Time To Detect (minutes)
	let mttrTrend = 0; // Percentage change from previous period
	let mttdTrend = 0;
	let totalIncidents = 0;
	let incidentsTrend = 0;
	let resolvedIncidents = 0;
	let resolvedTrend = 0;

	// Chart data
	let trendData: { date: string; created: number; resolved: number }[] = [];
	let mttrData: { date: string; mttr: number; target: number }[] = [];
	let severityData: Record<string, number> = {};
	let serviceHealthData: ServiceHealth[] = [];

	// Error budget
	let errorBudgetConsumed = 0;
	let errorBudgetRemaining = 100;

	function formatDuration(minutes: number): string {
		if (minutes < 60) {
			return `${Math.round(minutes)}m`;
		}
		const hours = Math.floor(minutes / 60);
		const mins = Math.round(minutes % 60);
		if (hours < 24) {
			return mins > 0 ? `${hours}h ${mins}m` : `${hours}h`;
		}
		const days = Math.floor(hours / 24);
		const remainingHours = hours % 24;
		return remainingHours > 0 ? `${days}d ${remainingHours}h` : `${days}d`;
	}

	function formatTrend(value: number): string {
		const sign = value > 0 ? '+' : '';
		return `${sign}${value.toFixed(1)}%`;
	}

	async function fetchAnalyticsData() {
		loading = true;

		// Simulate API call - replace with actual API calls
		await new Promise((resolve) => setTimeout(resolve, 800));

		// Mock data based on date range
		const days = dateRange === 'today' ? 1 : dateRange === '7d' ? 7 : dateRange === '30d' ? 30 : 90;

		// Generate trend data
		trendData = [];
		const today = new Date();
		for (let i = days - 1; i >= 0; i--) {
			const date = new Date(today);
			date.setDate(date.getDate() - i);
			trendData.push({
				date: date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
				created: Math.floor(Math.random() * 8) + 1,
				resolved: Math.floor(Math.random() * 7) + 1
			});
		}

		// Generate MTTR data
		mttrData = [];
		const targetMTTR = 60; // 60 minutes target
		for (let i = days - 1; i >= 0; i--) {
			const date = new Date(today);
			date.setDate(date.getDate() - i);
			mttrData.push({
				date: date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
				mttr: Math.floor(Math.random() * 90) + 20,
				target: targetMTTR
			});
		}

		// Metrics
		mttr = 45;
		mttd = 8;
		mttrTrend = -12.5;
		mttdTrend = -8.3;
		totalIncidents = trendData.reduce((sum, d) => sum + d.created, 0);
		incidentsTrend = 5.2;
		resolvedIncidents = trendData.reduce((sum, d) => sum + d.resolved, 0);
		resolvedTrend = 15.7;

		// Severity distribution
		severityData = {
			critical: Math.floor(Math.random() * 5) + 2,
			high: Math.floor(Math.random() * 15) + 5,
			medium: Math.floor(Math.random() * 25) + 10,
			low: Math.floor(Math.random() * 20) + 8,
			info: Math.floor(Math.random() * 10) + 3
		};

		// Service health
		serviceHealthData = [
			{ name: 'api-gateway', status: 'healthy', latency: 0.045, errorRate: 0.001, lastIncident: '2024-01-15T10:30:00Z' },
			{ name: 'order-service', status: 'degraded', latency: 0.250, errorRate: 0.025, lastIncident: '2024-01-20T14:15:00Z' },
			{ name: 'user-service', status: 'healthy', latency: 0.032, errorRate: 0.002 },
			{ name: 'payment-service', status: 'healthy', latency: 0.089, errorRate: 0.005 },
			{ name: 'notification-service', status: 'healthy', latency: 0.055, errorRate: 0.003 },
			{ name: 'inventory-service', status: 'unhealthy', latency: 1.250, errorRate: 0.150, lastIncident: '2024-01-21T09:00:00Z' },
			{ name: 'search-service', status: 'healthy', latency: 0.078, errorRate: 0.004 },
			{ name: 'analytics-service', status: 'healthy', latency: 0.125, errorRate: 0.008 }
		];

		// Error budget
		errorBudgetConsumed = 35.5;
		errorBudgetRemaining = 64.5;

		loading = false;
	}

	function handleDateRangeChange() {
		if (dateRange !== 'custom') {
			fetchAnalyticsData();
		}
	}

	function applyCustomDateRange() {
		if (customStartDate && customEndDate) {
			fetchAnalyticsData();
		}
	}

	function handleServiceSelect(event: CustomEvent<ServiceHealth>) {
		// Navigate to service details or show modal
		console.log('Selected service:', event.detail);
	}

	onMount(() => {
		fetchAnalyticsData();
	});
</script>

<svelte:head>
	<title>Analytics | Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
	<!-- Tab Navigation -->
	<div class="border-b border-gray-200 dark:border-gray-700">
		<nav class="flex space-x-8" aria-label="Tabs">
			<button
				on:click={() => (activeTab = 'overview')}
				class="py-4 px-1 border-b-2 font-medium text-sm transition-colors {activeTab === 'overview'
					? 'border-blue-500 text-blue-600 dark:text-blue-400'
					: 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300 dark:text-gray-400 dark:hover:text-gray-300'}"
			>
				<span class="flex items-center gap-2">
					<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
					</svg>
					Overview
				</span>
			</button>
			<button
				on:click={() => (activeTab = 'cost-savings')}
				class="py-4 px-1 border-b-2 font-medium text-sm transition-colors {activeTab === 'cost-savings'
					? 'border-green-500 text-green-600 dark:text-green-400'
					: 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300 dark:text-gray-400 dark:hover:text-gray-300'}"
			>
				<span class="flex items-center gap-2">
					<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
					</svg>
					Cost Savings
					<span class="px-2 py-0.5 text-xs font-medium bg-green-100 dark:bg-green-900/30 text-green-800 dark:text-green-300 rounded-full">
						New
					</span>
				</span>
			</button>
		</nav>
	</div>

	{#if activeTab === 'overview'}
		<!-- Header -->
		<div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
			<div>
				<h1 class="text-2xl font-bold text-gray-900 dark:text-white">Analytics</h1>
				<p class="text-gray-500 dark:text-gray-400 mt-1">
					Incident metrics and performance insights
				</p>
			</div>

			<!-- Date Range Selector -->
			<div class="flex items-center gap-2">
				<select
					bind:value={dateRange}
					on:change={handleDateRangeChange}
					class="px-4 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
				>
					<option value="today">Today</option>
					<option value="7d">Last 7 days</option>
					<option value="30d">Last 30 days</option>
					<option value="90d">Last 90 days</option>
					<option value="custom">Custom range</option>
				</select>

				{#if dateRange === 'custom'}
					<input
						type="date"
						bind:value={customStartDate}
						class="px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
					/>
					<span class="text-gray-500 dark:text-gray-400">to</span>
					<input
						type="date"
						bind:value={customEndDate}
						class="px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
					/>
					<button
						on:click={applyCustomDateRange}
						class="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
					>
						Apply
					</button>
				{/if}
			</div>
		</div>

		{#if loading}
			<div class="flex items-center justify-center py-20">
				<Loading size="lg" text="Loading analytics..." />
			</div>
		{:else}
			<!-- Key Metrics -->
			<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
				<!-- MTTR -->
				<Card>
					<div class="flex items-center justify-between">
						<div>
							<p class="text-sm font-medium text-gray-500 dark:text-gray-400">MTTR</p>
							<p class="text-2xl font-bold text-gray-900 dark:text-white mt-1">
								{formatDuration(mttr)}
							</p>
						</div>
						<div class="p-3 bg-blue-100 dark:bg-blue-900/30 rounded-full">
							<svg class="w-6 h-6 text-blue-600 dark:text-blue-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
							</svg>
						</div>
					</div>
					<div class="mt-2 flex items-center text-sm">
						<span class={mttrTrend < 0 ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}>
							{formatTrend(mttrTrend)}
						</span>
						<span class="text-gray-500 dark:text-gray-400 ml-1">vs previous period</span>
					</div>
				</Card>

				<!-- MTTD -->
				<Card>
					<div class="flex items-center justify-between">
						<div>
							<p class="text-sm font-medium text-gray-500 dark:text-gray-400">MTTD</p>
							<p class="text-2xl font-bold text-gray-900 dark:text-white mt-1">
								{formatDuration(mttd)}
							</p>
						</div>
						<div class="p-3 bg-purple-100 dark:bg-purple-900/30 rounded-full">
							<svg class="w-6 h-6 text-purple-600 dark:text-purple-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
							</svg>
						</div>
					</div>
					<div class="mt-2 flex items-center text-sm">
						<span class={mttdTrend < 0 ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}>
							{formatTrend(mttdTrend)}
						</span>
						<span class="text-gray-500 dark:text-gray-400 ml-1">vs previous period</span>
					</div>
				</Card>

				<!-- Total Incidents -->
				<Card>
					<div class="flex items-center justify-between">
						<div>
							<p class="text-sm font-medium text-gray-500 dark:text-gray-400">Total Incidents</p>
							<p class="text-2xl font-bold text-gray-900 dark:text-white mt-1">
								{totalIncidents}
							</p>
						</div>
						<div class="p-3 bg-red-100 dark:bg-red-900/30 rounded-full">
							<svg class="w-6 h-6 text-red-600 dark:text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
							</svg>
						</div>
					</div>
					<div class="mt-2 flex items-center text-sm">
						<span class={incidentsTrend > 0 ? 'text-red-600 dark:text-red-400' : 'text-green-600 dark:text-green-400'}>
							{formatTrend(incidentsTrend)}
						</span>
						<span class="text-gray-500 dark:text-gray-400 ml-1">vs previous period</span>
					</div>
				</Card>

				<!-- Resolved Incidents -->
				<Card>
					<div class="flex items-center justify-between">
						<div>
							<p class="text-sm font-medium text-gray-500 dark:text-gray-400">Resolved</p>
							<p class="text-2xl font-bold text-gray-900 dark:text-white mt-1">
								{resolvedIncidents}
							</p>
						</div>
						<div class="p-3 bg-green-100 dark:bg-green-900/30 rounded-full">
							<svg class="w-6 h-6 text-green-600 dark:text-green-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
							</svg>
						</div>
					</div>
					<div class="mt-2 flex items-center text-sm">
						<span class={resolvedTrend > 0 ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}>
							{formatTrend(resolvedTrend)}
						</span>
						<span class="text-gray-500 dark:text-gray-400 ml-1">vs previous period</span>
					</div>
				</Card>
			</div>

			<!-- Charts Row 1 -->
			<div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
				<!-- Incident Trends -->
				<Card title="Incident Trends" subtitle="Created vs Resolved incidents over time">
					<IncidentTrendChart data={trendData} height="300px" />
				</Card>

				<!-- MTTR Over Time -->
				<Card title="MTTR Trend" subtitle="Mean Time To Resolve with target line">
					<MTTRChart data={mttrData} height="300px" />
				</Card>
			</div>

			<!-- Charts Row 2 -->
			<div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
				<!-- Severity Distribution -->
				<Card title="Severity Distribution" subtitle="Incidents by severity level">
					<SeverityDistribution data={severityData} height="280px" />
				</Card>

				<!-- Error Budget Gauge -->
				<Card title="Error Budget" subtitle="Monthly SLO error budget status">
					<ErrorBudgetGauge consumed={errorBudgetConsumed} remaining={errorBudgetRemaining} height="200px" />
				</Card>

				<!-- Quick Stats -->
				<Card title="Quick Stats" subtitle="Performance summary">
					<div class="space-y-4">
						<div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900/50 rounded-lg">
							<span class="text-sm text-gray-600 dark:text-gray-400">Avg. Resolution Rate</span>
							<span class="font-semibold text-gray-900 dark:text-white">
								{((resolvedIncidents / totalIncidents) * 100).toFixed(1)}%
							</span>
						</div>
						<div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900/50 rounded-lg">
							<span class="text-sm text-gray-600 dark:text-gray-400">P99 Response Time</span>
							<span class="font-semibold text-gray-900 dark:text-white">2.3h</span>
						</div>
						<div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900/50 rounded-lg">
							<span class="text-sm text-gray-600 dark:text-gray-400">Incidents per Day</span>
							<span class="font-semibold text-gray-900 dark:text-white">
								{(totalIncidents / (dateRange === 'today' ? 1 : dateRange === '7d' ? 7 : dateRange === '30d' ? 30 : 90)).toFixed(1)}
							</span>
						</div>
						<div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900/50 rounded-lg">
							<span class="text-sm text-gray-600 dark:text-gray-400">Escalation Rate</span>
							<span class="font-semibold text-gray-900 dark:text-white">12.5%</span>
						</div>
					</div>
				</Card>
			</div>

			<!-- Service Health Heatmap -->
			<Card title="Service Health" subtitle="Current health status of all monitored services">
				<ServiceHealthMap services={serviceHealthData} columns={4} on:select={handleServiceSelect} />
			</Card>
		{/if}
	{:else if activeTab === 'cost-savings'}
		<!-- Cost Savings Calculator Dashboard -->
		<CostSavingsCalculator
			showROICalculator={true}
			showReport={true}
			defaultPeriod="30d"
		/>
	{/if}
</div>
