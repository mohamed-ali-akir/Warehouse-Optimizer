<script setup lang="ts">
import { RouterLink, RouterView } from "vue-router";
import { API_DOCS_URL } from "./api/client";
</script>

<template>
  <header class="app-header">
    <div class="brand">
      <span class="logo" aria-hidden="true"></span>
      <div>
        <h1>Warehouse Optimizer</h1>
        <p>Trajets de préparation et prévision de la demande — entrepôt simulé</p>
      </div>
    </div>
    <nav aria-label="Navigation principale">
      <RouterLink to="/">Trajets</RouterLink>
      <RouterLink to="/dashboard">Tableau de bord</RouterLink>
      <a :href="API_DOCS_URL" target="_blank" rel="noopener">API</a>
    </nav>
  </header>
  <main>
    <RouterView />
  </main>
</template>

<style scoped>
.app-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 24px;
  border-bottom: 1px solid var(--border);
  background: var(--surface-1);
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.logo {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background:
    linear-gradient(
      90deg,
      transparent 20%,
      #fff 20% 32%,
      transparent 32% 44%,
      #fff 44% 56%,
      transparent 56% 68%,
      #fff 68% 80%,
      transparent 80%
    ),
    var(--series-1);
}
h1 {
  font-size: 1.15rem;
  margin: 0;
}
.brand p {
  margin: 0;
  color: var(--text-secondary);
  font-size: 0.85rem;
}
nav {
  display: flex;
  gap: 4px;
}
nav a {
  padding: 6px 12px;
  border-radius: 8px;
  color: var(--text-primary);
  text-decoration: none;
}
nav a.router-link-exact-active {
  background: var(--surface-2);
  font-weight: 600;
}
main {
  padding: 20px 24px 40px;
  max-width: 1400px;
  margin: 0 auto;
}
@media (max-width: 600px) {
  .app-header,
  main {
    padding-left: 16px;
    padding-right: 16px;
  }
}
</style>
