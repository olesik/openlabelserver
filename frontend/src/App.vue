<template>
  <div class="shell">
    <header class="shell__header">
      <span class="shell__brand">OpenLabelServer</span>
      <nav class="shell__nav" aria-label="Sections">
        <RouterLink
          v-for="route in sections"
          :key="route.name"
          :to="route.path"
          class="shell__link"
        >
          {{ route.meta.title }}
        </RouterLink>
      </nav>
    </header>
    <main class="shell__main">
      <RouterView />
    </main>
  </div>
</template>

<script setup>
import { routes } from "./router/index.js";

const sections = routes.filter((route) => route.meta?.title);
</script>

<style scoped>
.shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.shell__header {
  display: flex;
  flex-wrap: wrap;
  gap: 1.5rem;
  align-items: baseline;
  padding: 0.75rem 1.5rem;
  border-bottom: 1px solid #c9c9c4;
}

.shell__brand {
  font-weight: 600;
}

.shell__nav {
  display: flex;
  gap: 1rem;
}

.shell__link {
  text-decoration: none;
  padding-bottom: 0.25rem;
  border-bottom: 2px solid transparent;
}

.shell__link.router-link-active {
  border-bottom-color: currentColor;
}

.shell__main {
  flex: 1;
  padding: 1.5rem;
}
</style>
