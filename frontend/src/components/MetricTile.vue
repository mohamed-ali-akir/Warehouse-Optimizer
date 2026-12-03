<script setup lang="ts">
defineProps<{ label: string; value: string; sub?: string; accent?: string }>();
</script>

<template>
  <div class="tile" :style="accent ? { borderTopColor: accent } : undefined">
    <div class="tile-label">{{ label }}</div>
    <div class="tile-value">{{ value }}</div>
    <div v-if="sub" class="tile-sub">{{ sub }}</div>
  </div>
</template>

<style scoped>
.tile {
  background: var(--surface-1);
  border: 1px solid var(--border);
  border-top: 3px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  min-width: 0;
}
.tile-label {
  color: var(--text-secondary);
  font-size: 0.8rem;
}
.tile-value {
  font-size: 1.6rem;
  font-weight: 650;
  margin-top: 4px;
  font-variant-numeric: tabular-nums;
}
.tile-sub {
  color: var(--text-secondary);
  font-size: 0.8rem;
  margin-top: 2px;
}
</style>
