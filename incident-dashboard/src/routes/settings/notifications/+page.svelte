<script lang="ts">
	import { onMount } from 'svelte';
	import Card from '$lib/components/common/Card.svelte';
	import Button from '$lib/components/common/Button.svelte';
	import Loading from '$lib/components/common/Loading.svelte';
	import Modal from '$lib/components/common/Modal.svelte';
	import NotificationConfig from '$lib/components/settings/NotificationConfig.svelte';
	import type { NotificationChannel } from '$lib/types';

	let loading = true;
	let testingId: string | null = null;
	let testResult: { success: boolean; message: string } | null = null;
	let showTestResultModal = false;

	// Notification channels
	let channels: (NotificationChannel & { config?: Record<string, unknown> })[] = [];

	// Notification preferences
	let notifyOnCritical = true;
	let notifyOnHigh = true;
	let notifyOnMedium = false;
	let notifyOnLow = false;
	let notifyOnResolved = true;
	let notifyOnEscalation = true;
	let quietHoursEnabled = false;
	let quietHoursStart = '22:00';
	let quietHoursEnd = '07:00';

	async function loadChannels() {
		loading = true;
		// Simulate API call
		await new Promise((resolve) => setTimeout(resolve, 500));

		channels = [
			{
				id: 'slack-1',
				type: 'slack',
				name: 'Incidents Channel',
				enabled: true,
				config: {
					webhookUrl: 'https://hooks.slack.com/services/YOUR_WORKSPACE/YOUR_CHANNEL/YOUR_TOKEN',
					channel: '#incidents'
				}
			},
			{
				id: 'pagerduty-1',
				type: 'pagerduty',
				name: 'On-Call Team',
				enabled: true,
				config: {
					routingKey: 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'
				}
			},
			{
				id: 'email-1',
				type: 'email',
				name: 'SRE Team',
				enabled: false,
				config: {
					recipients: ['sre@example.com', 'oncall@example.com']
				}
			},
			{
				id: 'webhook-1',
				type: 'webhook',
				name: 'Custom Webhook',
				enabled: false,
				config: {
					url: '',
					headers: {}
				}
			}
		];

		loading = false;
	}

	async function handleToggle(event: CustomEvent<{ id: string; enabled: boolean }>) {
		const { id, enabled } = event.detail;
		const channel = channels.find((c) => c.id === id);
		if (channel) {
			channel.enabled = enabled;
			channels = channels;
			// Save to API
		}
	}

	async function handleSave(event: CustomEvent<{ id: string; config: Record<string, unknown> }>) {
		const { id, config } = event.detail;
		const channel = channels.find((c) => c.id === id);
		if (channel) {
			channel.config = config;
			channels = channels;
			// Save to API
		}
	}

	async function handleTest(event: CustomEvent<{ id: string }>) {
		const { id } = event.detail;
		testingId = id;

		// Simulate test notification
		await new Promise((resolve) => setTimeout(resolve, 2000));

		const success = Math.random() > 0.3;
		testResult = {
			success,
			message: success
				? 'Test notification sent successfully!'
				: 'Failed to send test notification. Please check your configuration.'
		};
		showTestResultModal = true;
		testingId = null;
	}

	function closeTestResultModal() {
		showTestResultModal = false;
		testResult = null;
	}

	async function savePreferences() {
		// Save notification preferences to API
		const preferences = {
			notifyOnCritical,
			notifyOnHigh,
			notifyOnMedium,
			notifyOnLow,
			notifyOnResolved,
			notifyOnEscalation,
			quietHoursEnabled,
			quietHoursStart,
			quietHoursEnd
		};
		console.log('Saving preferences:', preferences);
	}

	onMount(() => {
		loadChannels();
	});
</script>

<svelte:head>
	<title>Notifications | Settings | Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
	<!-- Header -->
	<div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
		<div>
			<h1 class="text-2xl font-bold text-gray-900 dark:text-white">Notification Settings</h1>
			<p class="text-gray-500 dark:text-gray-400 mt-1">
				Configure how and when you receive incident alerts
			</p>
		</div>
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
			class="px-3 py-2 text-sm font-medium border-b-2 border-blue-500 text-blue-600 dark:text-blue-400"
		>
			Notifications
		</a>
		<a
			href="/settings/integrations"
			class="px-3 py-2 text-sm font-medium border-b-2 border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:border-gray-300"
		>
			Integrations
		</a>
	</nav>

	{#if loading}
		<div class="flex items-center justify-center py-20">
			<Loading size="lg" text="Loading notification settings..." />
		</div>
	{:else}
		<div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
			<!-- Notification Channels -->
			<div class="lg:col-span-2 space-y-4">
				<h2 class="text-lg font-semibold text-gray-900 dark:text-white">Notification Channels</h2>

				<!-- Slack -->
				{#each channels.filter((c) => c.type === 'slack') as channel}
					<NotificationConfig
						{channel}
						{testingId}
						on:toggle={handleToggle}
						on:save={handleSave}
						on:test={handleTest}
					/>
				{/each}

				<!-- PagerDuty -->
				{#each channels.filter((c) => c.type === 'pagerduty') as channel}
					<NotificationConfig
						{channel}
						{testingId}
						on:toggle={handleToggle}
						on:save={handleSave}
						on:test={handleTest}
					/>
				{/each}

				<!-- Email -->
				{#each channels.filter((c) => c.type === 'email') as channel}
					<NotificationConfig
						{channel}
						{testingId}
						on:toggle={handleToggle}
						on:save={handleSave}
						on:test={handleTest}
					/>
				{/each}

				<!-- Webhook -->
				{#each channels.filter((c) => c.type === 'webhook') as channel}
					<NotificationConfig
						{channel}
						{testingId}
						on:toggle={handleToggle}
						on:save={handleSave}
						on:test={handleTest}
					/>
				{/each}

				<!-- Add New Channel -->
				<Card padding="md">
					<button
						type="button"
						class="w-full flex items-center justify-center gap-2 py-3 text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300"
					>
						<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
						</svg>
						<span>Add New Notification Channel</span>
					</button>
				</Card>
			</div>

			<!-- Notification Preferences -->
			<div class="space-y-4">
				<h2 class="text-lg font-semibold text-gray-900 dark:text-white">Preferences</h2>

				<Card title="Severity Filters" subtitle="Notify me for incidents with severity:">
					<div class="space-y-3">
						<label class="flex items-center justify-between">
							<span class="flex items-center gap-2">
								<span class="w-2 h-2 rounded-full bg-red-600"></span>
								<span class="text-sm text-gray-700 dark:text-gray-300">Critical</span>
							</span>
							<input
								type="checkbox"
								bind:checked={notifyOnCritical}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>
						<label class="flex items-center justify-between">
							<span class="flex items-center gap-2">
								<span class="w-2 h-2 rounded-full bg-orange-500"></span>
								<span class="text-sm text-gray-700 dark:text-gray-300">High</span>
							</span>
							<input
								type="checkbox"
								bind:checked={notifyOnHigh}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>
						<label class="flex items-center justify-between">
							<span class="flex items-center gap-2">
								<span class="w-2 h-2 rounded-full bg-yellow-500"></span>
								<span class="text-sm text-gray-700 dark:text-gray-300">Medium</span>
							</span>
							<input
								type="checkbox"
								bind:checked={notifyOnMedium}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>
						<label class="flex items-center justify-between">
							<span class="flex items-center gap-2">
								<span class="w-2 h-2 rounded-full bg-green-500"></span>
								<span class="text-sm text-gray-700 dark:text-gray-300">Low</span>
							</span>
							<input
								type="checkbox"
								bind:checked={notifyOnLow}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>
					</div>
				</Card>

				<Card title="Event Types" subtitle="Also notify me when:">
					<div class="space-y-3">
						<label class="flex items-center justify-between">
							<span class="text-sm text-gray-700 dark:text-gray-300">Incident resolved</span>
							<input
								type="checkbox"
								bind:checked={notifyOnResolved}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>
						<label class="flex items-center justify-between">
							<span class="text-sm text-gray-700 dark:text-gray-300">Incident escalated</span>
							<input
								type="checkbox"
								bind:checked={notifyOnEscalation}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>
					</div>
				</Card>

				<Card title="Quiet Hours" subtitle="Suppress non-critical notifications">
					<div class="space-y-4">
						<label class="flex items-center justify-between">
							<span class="text-sm text-gray-700 dark:text-gray-300">Enable quiet hours</span>
							<input
								type="checkbox"
								bind:checked={quietHoursEnabled}
								on:change={savePreferences}
								class="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
							/>
						</label>

						{#if quietHoursEnabled}
							<div class="grid grid-cols-2 gap-4">
								<div>
									<label
										for="quietStart"
										class="block text-xs text-gray-500 dark:text-gray-400 mb-1"
									>
										Start
									</label>
									<input
										id="quietStart"
										type="time"
										bind:value={quietHoursStart}
										on:change={savePreferences}
										class="w-full px-3 py-2 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100"
									/>
								</div>
								<div>
									<label
										for="quietEnd"
										class="block text-xs text-gray-500 dark:text-gray-400 mb-1"
									>
										End
									</label>
									<input
										id="quietEnd"
										type="time"
										bind:value={quietHoursEnd}
										on:change={savePreferences}
										class="w-full px-3 py-2 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100"
									/>
								</div>
							</div>
							<p class="text-xs text-gray-500 dark:text-gray-400">
								Critical incidents will still notify during quiet hours
							</p>
						{/if}
					</div>
				</Card>
			</div>
		</div>
	{/if}
</div>

<!-- Test Result Modal -->
<Modal bind:open={showTestResultModal} title="Test Notification" size="sm" on:close={closeTestResultModal}>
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
			<p class="text-center text-gray-700 dark:text-gray-300">{testResult.message}</p>
		</div>
	{/if}
	<div slot="footer">
		<Button on:click={closeTestResultModal}>Close</Button>
	</div>
</Modal>
