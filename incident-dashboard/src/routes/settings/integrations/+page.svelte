<script lang="ts">
	import { onMount } from 'svelte';
	import Card from '$lib/components/common/Card.svelte';
	import Button from '$lib/components/common/Button.svelte';
	import Loading from '$lib/components/common/Loading.svelte';
	import Modal from '$lib/components/common/Modal.svelte';
	import IntegrationCard from '$lib/components/settings/IntegrationCard.svelte';

	interface Integration {
		id: string;
		type: string;
		name: string;
		status: 'connected' | 'disconnected' | 'error';
		config: Record<string, unknown>;
		lastChecked?: string;
		error?: string;
	}

	let loading = true;
	let testingId: string | null = null;
	let testResult: { success: boolean; message: string; details?: string } | null = null;
	let showTestResultModal = false;

	// Integration data
	let integrations: Integration[] = [];

	// Integration health summary
	let healthSummary = {
		connected: 0,
		disconnected: 0,
		error: 0
	};

	async function loadIntegrations() {
		loading = true;
		// Simulate API call
		await new Promise((resolve) => setTimeout(resolve, 600));

		integrations = [
			{
				id: 'prometheus-1',
				type: 'prometheus',
				name: 'Production Prometheus',
				status: 'connected',
				config: {
					url: 'https://prometheus.example.com',
					token: ''
				},
				lastChecked: new Date().toISOString()
			},
			{
				id: 'loki-1',
				type: 'loki',
				name: 'Production Loki',
				status: 'connected',
				config: {
					url: 'https://loki.example.com',
					token: ''
				},
				lastChecked: new Date().toISOString()
			},
			{
				id: 'kubernetes-1',
				type: 'kubernetes',
				name: 'Production Cluster',
				status: 'connected',
				config: {
					cluster: 'production-us-east-1'
				},
				lastChecked: new Date().toISOString()
			},
			{
				id: 'ai-engine-1',
				type: 'ai_engine',
				name: 'AI Analysis Engine',
				status: 'disconnected',
				config: {
					backendType: 'openai',
					apiKey: '',
					model: 'gpt-4'
				}
			},
			{
				id: 'argocd-1',
				type: 'argocd',
				name: 'ArgoCD',
				status: 'error',
				config: {
					url: 'https://argocd.example.com',
					token: ''
				},
				lastChecked: new Date(Date.now() - 3600000).toISOString(),
				error: 'Connection timeout - unable to reach ArgoCD server'
			}
		];

		updateHealthSummary();
		loading = false;
	}

	function updateHealthSummary() {
		healthSummary = {
			connected: integrations.filter((i) => i.status === 'connected').length,
			disconnected: integrations.filter((i) => i.status === 'disconnected').length,
			error: integrations.filter((i) => i.status === 'error').length
		};
	}

	async function handleTest(event: CustomEvent<{ id: string }>) {
		const { id } = event.detail;
		testingId = id;

		// Simulate connection test
		await new Promise((resolve) => setTimeout(resolve, 2500));

		const integration = integrations.find((i) => i.id === id);
		const success = Math.random() > 0.2;

		if (integration) {
			integration.status = success ? 'connected' : 'error';
			integration.lastChecked = new Date().toISOString();
			if (!success) {
				integration.error = 'Failed to establish connection. Please verify your configuration.';
			} else {
				integration.error = undefined;
			}
			integrations = integrations;
			updateHealthSummary();
		}

		testResult = {
			success,
			message: success
				? 'Connection test successful!'
				: 'Connection test failed.',
			details: success
				? `Successfully connected to ${integration?.name}. Response time: ${Math.floor(Math.random() * 100) + 50}ms`
				: 'Unable to establish connection. Please check your URL and credentials.'
		};
		showTestResultModal = true;
		testingId = null;
	}

	async function handleSave(event: CustomEvent<{ id: string; config: Record<string, unknown> }>) {
		const { id, config } = event.detail;
		const integration = integrations.find((i) => i.id === id);
		if (integration) {
			integration.config = config;
			integrations = integrations;
			// Save to API
		}
	}

	function closeTestResultModal() {
		showTestResultModal = false;
		testResult = null;
	}

	async function refreshAllConnections() {
		for (const integration of integrations) {
			testingId = integration.id;
			await new Promise((resolve) => setTimeout(resolve, 500));
			integration.status = Math.random() > 0.2 ? 'connected' : 'error';
			integration.lastChecked = new Date().toISOString();
			integrations = integrations;
		}
		testingId = null;
		updateHealthSummary();
	}

	onMount(() => {
		loadIntegrations();
	});
</script>

<svelte:head>
	<title>Integrations | Settings | Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
	<!-- Header -->
	<div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
		<div>
			<h1 class="text-2xl font-bold text-gray-900 dark:text-white">Integrations</h1>
			<p class="text-gray-500 dark:text-gray-400 mt-1">
				Connect external services for monitoring and analysis
			</p>
		</div>
		<Button variant="secondary" on:click={refreshAllConnections}>
			<svg class="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
				<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
			</svg>
			Refresh All
		</Button>
	</div>

	<!-- Navigation Tabs -->
	<nav class="flex space-x-4 border-b border-gray-200 dark:border-gray-700">
		<a
			href="/settings"
			class="px-3 py-2 text-sm font-medium border-b-2 border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:border-gray-300"
		>
			General
		</a>
		<a
			href="/settings/notifications"
			class="px-3 py-2 text-sm font-medium border-b-2 border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:border-gray-300"
		>
			Notifications
		</a>
		<a
			href="/settings/integrations"
			class="px-3 py-2 text-sm font-medium border-b-2 border-blue-500 text-blue-600 dark:text-blue-400"
		>
			Integrations
		</a>
	</nav>

	{#if loading}
		<div class="flex items-center justify-center py-20">
			<Loading size="lg" text="Loading integrations..." />
		</div>
	{:else}
		<!-- Health Summary -->
		<div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
			<Card>
				<div class="flex items-center gap-4">
					<div class="p-3 bg-green-100 dark:bg-green-900/30 rounded-full">
						<svg class="w-6 h-6 text-green-600 dark:text-green-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
						</svg>
					</div>
					<div>
						<p class="text-2xl font-bold text-gray-900 dark:text-white">{healthSummary.connected}</p>
						<p class="text-sm text-gray-500 dark:text-gray-400">Connected</p>
					</div>
				</div>
			</Card>
			<Card>
				<div class="flex items-center gap-4">
					<div class="p-3 bg-gray-100 dark:bg-gray-700 rounded-full">
						<svg class="w-6 h-6 text-gray-600 dark:text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M18.364 18.364A9 9 0 005.636 5.636m12.728 12.728A9 9 0 015.636 5.636m12.728 12.728L5.636 5.636" />
						</svg>
					</div>
					<div>
						<p class="text-2xl font-bold text-gray-900 dark:text-white">{healthSummary.disconnected}</p>
						<p class="text-sm text-gray-500 dark:text-gray-400">Disconnected</p>
					</div>
				</div>
			</Card>
			<Card>
				<div class="flex items-center gap-4">
					<div class="p-3 bg-red-100 dark:bg-red-900/30 rounded-full">
						<svg class="w-6 h-6 text-red-600 dark:text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
						</svg>
					</div>
					<div>
						<p class="text-2xl font-bold text-gray-900 dark:text-white">{healthSummary.error}</p>
						<p class="text-sm text-gray-500 dark:text-gray-400">Errors</p>
					</div>
				</div>
			</Card>
		</div>

		<!-- Integration Categories -->
		<div class="space-y-6">
			<!-- Monitoring -->
			<div>
				<h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Monitoring</h2>
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
					{#each integrations.filter((i) => ['prometheus', 'loki'].includes(i.type)) as integration}
						<IntegrationCard
							{integration}
							{testingId}
							on:test={handleTest}
							on:save={handleSave}
						/>
					{/each}
				</div>
			</div>

			<!-- Infrastructure -->
			<div>
				<h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">Infrastructure</h2>
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
					{#each integrations.filter((i) => ['kubernetes', 'argocd'].includes(i.type)) as integration}
						<IntegrationCard
							{integration}
							{testingId}
							on:test={handleTest}
							on:save={handleSave}
						/>
					{/each}
				</div>
			</div>

			<!-- AI & Analysis -->
			<div>
				<h2 class="text-lg font-semibold text-gray-900 dark:text-white mb-4">AI & Analysis</h2>
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
					{#each integrations.filter((i) => i.type === 'ai_engine') as integration}
						<IntegrationCard
							{integration}
							{testingId}
							on:test={handleTest}
							on:save={handleSave}
						/>
					{/each}
				</div>
			</div>
		</div>

		<!-- Documentation -->
		<Card title="Integration Documentation" subtitle="Learn how to configure integrations">
			<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
				<a
					href="#prometheus-docs"
					class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-900/70 transition-colors"
				>
					<h4 class="font-medium text-gray-900 dark:text-white mb-1">Prometheus Setup</h4>
					<p class="text-sm text-gray-500 dark:text-gray-400">Connect your Prometheus instance</p>
				</a>
				<a
					href="#loki-docs"
					class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-900/70 transition-colors"
				>
					<h4 class="font-medium text-gray-900 dark:text-white mb-1">Loki Setup</h4>
					<p class="text-sm text-gray-500 dark:text-gray-400">Configure log aggregation</p>
				</a>
				<a
					href="#kubernetes-docs"
					class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-900/70 transition-colors"
				>
					<h4 class="font-medium text-gray-900 dark:text-white mb-1">Kubernetes Setup</h4>
					<p class="text-sm text-gray-500 dark:text-gray-400">Connect your K8s clusters</p>
				</a>
				<a
					href="#ai-docs"
					class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-900/70 transition-colors"
				>
					<h4 class="font-medium text-gray-900 dark:text-white mb-1">AI Engine Setup</h4>
					<p class="text-sm text-gray-500 dark:text-gray-400">Enable AI-powered analysis</p>
				</a>
			</div>
		</Card>
	{/if}
</div>

<!-- Test Result Modal -->
<Modal bind:open={showTestResultModal} title="Connection Test" size="sm" on:close={closeTestResultModal}>
	{#if testResult}
		<div class="flex flex-col items-center py-4">
			{#if testResult.success}
				<div class="w-16 h-16 rounded-full bg-green-100 dark:bg-green-900/30 flex items-center justify-center mb-4">
					<svg class="w-8 h-8 text-green-600 dark:text-green-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
					</svg>
				</div>
			{:else}
				<div class="w-16 h-16 rounded-full bg-red-100 dark:bg-red-900/30 flex items-center justify-center mb-4">
					<svg class="w-8 h-8 text-red-600 dark:text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
					</svg>
				</div>
			{/if}
			<h3 class="text-lg font-semibold text-gray-900 dark:text-white mb-2">{testResult.message}</h3>
			{#if testResult.details}
				<p class="text-sm text-center text-gray-500 dark:text-gray-400">{testResult.details}</p>
			{/if}
		</div>
	{/if}
	<div slot="footer">
		<Button on:click={closeTestResultModal}>Close</Button>
	</div>
</Modal>
