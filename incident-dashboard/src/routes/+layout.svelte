<script lang="ts">
  import '../app.css';
  import Header from '$components/Header.svelte';
  import Sidebar from '$components/Sidebar.svelte';
  import { onMount } from 'svelte';

  let sidebarOpen = true;

  onMount(() => {
    // Check for saved dark mode preference
    const savedDarkMode = localStorage.getItem('darkMode');
    if (savedDarkMode === 'true') {
      document.documentElement.classList.add('dark');
    } else if (savedDarkMode === null) {
      // Check system preference
      if (window.matchMedia('(prefers-color-scheme: dark)').matches) {
        document.documentElement.classList.add('dark');
      }
    }

    // Check for saved sidebar state
    const savedSidebarState = localStorage.getItem('sidebarOpen');
    if (savedSidebarState !== null) {
      sidebarOpen = savedSidebarState === 'true';
    }
  });

  function toggleSidebar() {
    sidebarOpen = !sidebarOpen;
    localStorage.setItem('sidebarOpen', sidebarOpen.toString());
  }
</script>

<div class="min-h-screen bg-gray-50 dark:bg-gray-900">
  <Header />

  <div class="flex">
    <Sidebar bind:isOpen={sidebarOpen} on:toggle={toggleSidebar} />

    <main
      class="flex-1 transition-all duration-300 p-6"
      class:ml-64={sidebarOpen}
      class:ml-16={!sidebarOpen}
    >
      <slot />
    </main>
  </div>
</div>
