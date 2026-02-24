<script lang="ts">
	import { onMount } from 'svelte';
	import Card from '$lib/components/common/Card.svelte';
	import Button from '$lib/components/common/Button.svelte';
	import Loading from '$lib/components/common/Loading.svelte';

	// Settings state
	let loading = true;
	let saving = false;

	// General settings
	let dashboardName = 'Incident Dashboard';
	let defaultPageSize = '25';
	let autoRefreshEnabled = true;
	let autoRefreshInterval = '30';

	// Theme settings
	type ThemeType = 'light' | 'dark' | 'system';
	let theme: ThemeType = 'system';
	let accentColor = 'blue';

	// Timezone settings
	let timezone = 'UTC';
	let dateFormat = 'YYYY-MM-DD';
	let timeFormat = '24h';

	// Available options
	const pageSizeOptions = ['10', '25', '50', '100'];
	const refreshIntervalOptions = [
		{ value: '15', label: '15 seconds' },
		{ value: '30', label: '30 seconds' },
		{ value: '60', label: '1 minute' },
		{ value: '300', label: '5 minutes' }
	];
	const themeOptions: { value: ThemeType; label: string }[] = [
		{ value: 'light', label: 'Light' },
		{ value: 'dark', label: 'Dark' },
		{ value: 'system', label: 'System' }
	];
	const accentColors = [
		{ value: 'blue', label: 'Blue', class: 'bg-blue-500' },
		{ value: 'purple', label: 'Purple', class: 'bg-purple-500' },
		{ value: 'green', label: 'Green', class: 'bg-green-500' },
		{ value: 'orange', label: 'Orange', class: 'bg-orange-500' },
		{ value: 'pink', label: 'Pink', class: 'bg-pink-500' }
	];
	const dateFormatOptions = ['YYYY-MM-DD', 'MM/DD/YYYY', 'DD/MM/YYYY', 'MMM DD, YYYY'];
	const timeFormatOptions = [
		{ value: '24h', label: '24-hour (14:30)' },
		{ value: '12h', label: '12-hour (2:30 PM)' }
	];

	// Common timezones
	const timezones = [
		'UTC',
		'America/New_York',
		'America/Chicago',
		'America/Denver',
		'America/Los_Angeles',
		'Europe/London',
		'Europe/Paris',
		'Europe/Berlin',
		'Asia/Tokyo',
		'Asia/Shanghai',
		'Asia/Singapore',
		'Australia/Sydney',
		'Pacific/Auckland'
	];

	async function loadSettings() {
		loading = true;
		// Simulate API call to load settings
		await new Promise((resolve) => setTimeout(resolve, 500));

		// Load from localStorage or API
		const savedSettings = localStorage.getItem('dashboardSettings');
		if (savedSettings) {
			const settings = JSON.parse(savedSettings);
			dashboardName = settings.dashboardName || dashboardName;
			defaultPageSize = settings.defaultPageSize || defaultPageSize;
			autoRefreshEnabled = settings.autoRefreshEnabled ?? autoRefreshEnabled;
			autoRefreshInterval = settings.autoRefreshInterval || autoRefreshInterval;
			theme = settings.theme || theme;
			accentColor = settings.accentColor || accentColor;
			timezone = settings.timezone || timezone;
			dateFormat = settings.dateFormat || dateFormat;
			timeFormat = settings.timeFormat || timeFormat;
		}

		loading = false;
	}

	async function saveSettings() {
		saving = true;

		// Simulate API call
		await new Promise((resolve) => setTimeout(resolve, 800));

		const settings = {
			dashboardName,
			defaultPageSize,
			autoRefreshEnabled,
			autoRefreshInterval,
			theme,
			accentColor,
			timezone,
			dateFormat,
			timeFormat
		};

		localStorage.setItem('dashboardSettings', JSON.stringify(settings));

		// Apply theme
		applyTheme();

		saving = false;
	}

	function applyTheme() {
		const root = document.documentElement;

		if (theme === 'system') {
			const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
			root.classList.toggle('dark', prefersDark);
		} else {
			root.classList.toggle('dark', theme === 'dark');
		}
	}

	function resetToDefaults() {
		dashboardName = 'Incident Dashboard';
		defaultPageSize = '25';
		autoRefreshEnabled = true;
		autoRefreshInterval = '30';
		theme = 'system';
		accentColor = 'blue';
		timezone = 'UTC';
		dateFormat = 'YYYY-MM-DD';
		timeFormat = '24h';
	}

	onMount(() => {
		loadSettings();
	});
</script>

<svelte:head>
	<title>Settings | Incident Dashboard</title>
</svelte:head>

<div class="space-y-6">
	<!-- Header -->
	<div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
		<div>
			<h1 class="text-2xl font-bold text-gray-900 dark:text-white">Settings</h1>
			<p class="text-gray-500 dark:text-gray-400 mt-1">
				Configure your dashboard preferences
			</p>
		</div>
		<div class="flex items-center gap-3">
			<Button variant="secondary" on:click={resetToDefaults}>
				Reset to Defaults
			</Button>
			<Button on:click={saveSettings} loading={saving}>
				Save Changes
			</Button>
		</div>
	</div>

	<!-- Navigation Tabs -->
	<nav class="flex space-x-4 border-b border-gray-200 dark:border-gray-700">
		<a
			href="/settings"
			class="px-3 py-2 text-sm font-medium border-b-2 border-blue-500 text-blue-600 dark:text-blue-400"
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
			class="px-3 py-2 text-sm font-medium border-b-2 border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-300 hover:border-gray-300"
		>
			Integrations
		</a>
	</nav>

	{#if loading}
		<div class="flex items-center justify-center py-20">
			<Loading size="lg" text="Loading settings..." />
		</div>
	{:else}
		<div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
			<!-- General Settings -->
			<Card title="General Settings" subtitle="Basic dashboard configuration">
				<div class="space-y-4">
					<div>
						<label
							for="dashboardName"
							class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							Dashboard Name
						</label>
						<input
							id="dashboardName"
							type="text"
							bind:value={dashboardName}
							class="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
						/>
					</div>

					<div>
						<label
							for="pageSize"
							class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							Default Page Size
						</label>
						<select
							id="pageSize"
							bind:value={defaultPageSize}
							class="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
						>
							{#each pageSizeOptions as size}
								<option value={size}>{size} items</option>
							{/each}
						</select>
					</div>

					<div class="flex items-center justify-between">
						<div>
							<label class="block text-sm font-medium text-gray-700 dark:text-gray-300">
								Auto Refresh
							</label>
							<p class="text-xs text-gray-500 dark:text-gray-400">
								Automatically refresh incident data
							</p>
						</div>
						<label class="relative inline-flex items-center cursor-pointer">
							<input type="checkbox" bind:checked={autoRefreshEnabled} class="sr-only peer" />
							<div
								class="w-11 h-6 bg-gray-200 peer-focus:outline-none peer-focus:ring-4 peer-focus:ring-blue-300 dark:peer-focus:ring-blue-800 rounded-full peer dark:bg-gray-700 peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all dark:border-gray-600 peer-checked:bg-blue-600"
							></div>
						</label>
					</div>

					{#if autoRefreshEnabled}
						<div>
							<label
								for="refreshInterval"
								class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
							>
								Refresh Interval
							</label>
							<select
								id="refreshInterval"
								bind:value={autoRefreshInterval}
								class="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
							>
								{#each refreshIntervalOptions as option}
									<option value={option.value}>{option.label}</option>
								{/each}
							</select>
						</div>
					{/if}
				</div>
			</Card>

			<!-- Theme Settings -->
			<Card title="Appearance" subtitle="Customize the look and feel">
				<div class="space-y-4">
					<div>
						<label class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
							Theme
						</label>
						<div class="flex gap-2">
							{#each themeOptions as option}
								<button
									type="button"
									on:click={() => (theme = option.value)}
									class="flex-1 px-4 py-2 rounded-lg border-2 transition-colors
										{theme === option.value
										? 'border-blue-500 bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300'
										: 'border-gray-200 dark:border-gray-700 hover:border-gray-300 dark:hover:border-gray-600'}"
								>
									{option.label}
								</button>
							{/each}
						</div>
					</div>

					<div>
						<label class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
							Accent Color
						</label>
						<div class="flex gap-3">
							{#each accentColors as color}
								<button
									type="button"
									on:click={() => (accentColor = color.value)}
									class="w-10 h-10 rounded-full {color.class} transition-transform hover:scale-110
										{accentColor === color.value ? 'ring-2 ring-offset-2 ring-gray-900 dark:ring-white dark:ring-offset-gray-800' : ''}"
									aria-label={color.label}
								/>
							{/each}
						</div>
					</div>
				</div>
			</Card>

			<!-- Timezone Settings -->
			<Card title="Date & Time" subtitle="Configure timezone and format preferences">
				<div class="space-y-4">
					<div>
						<label
							for="timezone"
							class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							Timezone
						</label>
						<select
							id="timezone"
							bind:value={timezone}
							class="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
						>
							{#each timezones as tz}
								<option value={tz}>{tz}</option>
							{/each}
						</select>
					</div>

					<div>
						<label
							for="dateFormat"
							class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							Date Format
						</label>
						<select
							id="dateFormat"
							bind:value={dateFormat}
							class="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
						>
							{#each dateFormatOptions as format}
								<option value={format}>{format}</option>
							{/each}
						</select>
					</div>

					<div>
						<label
							for="timeFormat"
							class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							Time Format
						</label>
						<select
							id="timeFormat"
							bind:value={timeFormat}
							class="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
						>
							{#each timeFormatOptions as option}
								<option value={option.value}>{option.label}</option>
							{/each}
						</select>
					</div>

					<div class="pt-2 text-sm text-gray-500 dark:text-gray-400">
						<p>Current time: <span class="font-medium text-gray-900 dark:text-white">{new Date().toLocaleString('en-US', { timeZone: timezone })}</span></p>
					</div>
				</div>
			</Card>

			<!-- Data Management -->
			<Card title="Data Management" subtitle="Manage your dashboard data">
				<div class="space-y-4">
					<div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-lg">
						<h4 class="font-medium text-gray-900 dark:text-white mb-1">Export Settings</h4>
						<p class="text-sm text-gray-500 dark:text-gray-400 mb-3">
							Download your current configuration as JSON
						</p>
						<Button variant="secondary" size="sm">
							<svg class="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
							</svg>
							Export Settings
						</Button>
					</div>

					<div class="p-4 bg-gray-50 dark:bg-gray-900/50 rounded-lg">
						<h4 class="font-medium text-gray-900 dark:text-white mb-1">Import Settings</h4>
						<p class="text-sm text-gray-500 dark:text-gray-400 mb-3">
							Load configuration from a JSON file
						</p>
						<Button variant="secondary" size="sm">
							<svg class="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
							</svg>
							Import Settings
						</Button>
					</div>

					<div class="p-4 bg-red-50 dark:bg-red-900/20 rounded-lg border border-red-200 dark:border-red-800">
						<h4 class="font-medium text-red-900 dark:text-red-200 mb-1">Clear All Data</h4>
						<p class="text-sm text-red-600 dark:text-red-400 mb-3">
							This will reset all settings and clear local storage
						</p>
						<Button variant="danger" size="sm">
							<svg class="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
							</svg>
							Clear Data
						</Button>
					</div>
				</div>
			</Card>
		</div>
	{/if}
</div>
