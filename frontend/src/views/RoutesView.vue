<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api } from "../api/client";
import type { MethodName, Order } from "../api/types";
import MetricTile from "../components/MetricTile.vue";
import WarehousePlan from "../components/WarehousePlan.vue";
import { useAsync } from "../composables/useAsync";
import { formatGain, formatMeters, formatMs } from "../utils/format";
import { METHOD_COLORS, METHOD_SHORT, METHODS } from "../utils/methods";

const layout = useAsync(api.warehouse);
const orders = useAsync(api.sampleOrders);
const result = useAsync((orderId: string) => api.optimizeRoute({ order_id: orderId }));

const selected = ref<string | null>(null);
const compared = ref<MethodName>("ortools");

async function select(order: Order): Promise<void> {
  selected.value = order.id;
  await result.run(order.id);
}

onMounted(async () => {
  await Promise.all([layout.run(), orders.run(20, 42)]);
  const first = orders.data.value?.[0];
  if (first) await select(first);
});

const routes = computed(() => result.data.value?.routes ?? {});
const naive = computed(() => routes.value.naive ?? null);
const other = computed(() => routes.value[compared.value] ?? null);
const savedMeters = computed(() =>
  naive.value && other.value ? naive.value.distance_m - other.value.distance_m : 0,
);
</script>

<template>
  <section class="routes">
    <aside class="orders" aria-label="Commandes simulées">
      <h2>Commandes</h2>
      <p class="hint">20 commandes simulées (graine 42). Choisissez-en une.</p>
      <p v-if="orders.error.value" class="error">{{ orders.error.value }}</p>
      <ul>
        <li v-for="o in orders.data.value ?? []" :key="o.id">
          <button
            type="button"
            :class="{ active: o.id === selected }"
            :aria-pressed="o.id === selected"
            @click="select(o)"
          >
            <span class="order-id">{{ o.id }}</span>
            <span class="order-meta">{{ o.n_lines }} lignes · {{ o.n_aisles }} allées</span>
          </button>
        </li>
      </ul>
    </aside>

    <div class="detail">
      <p v-if="layout.error.value || result.error.value" class="error" role="alert">
        {{ layout.error.value || result.error.value }}
      </p>

      <div v-if="naive && other" class="tiles" data-testid="route-tiles">
        <MetricTile
          v-for="m in METHODS"
          :key="m"
          :label="routes[m]?.label ?? m"
          :value="routes[m] ? formatMeters(routes[m]!.distance_m) : '—'"
          :sub="
            routes[m]
              ? `${m === 'naive' ? 'référence' : formatGain(routes[m]!.gain_vs_naive_pct)} · ${formatMs(routes[m]!.compute_time_ms)}`
              : ''
          "
          :accent="METHOD_COLORS[m]"
        />
        <MetricTile
          :label="savedMeters >= 0 ? 'Distance économisée' : 'Distance supplémentaire'"
          :value="formatMeters(Math.abs(savedMeters))"
          :sub="`${METHOD_SHORT[compared]} vs ordre de la commande`"
        />
      </div>

      <div class="toolbar">
        <span>Comparer le trajet naïf avec :</span>
        <div class="segmented" role="group" aria-label="Méthode comparée">
          <button
            v-for="m in ['sshape', 'ortools'] as MethodName[]"
            :key="m"
            type="button"
            :class="{ active: compared === m }"
            :aria-pressed="compared === m"
            @click="compared = m"
          >
            {{ METHOD_SHORT[m] }}
          </button>
        </div>
        <span v-if="result.loading.value" class="hint">Calcul en cours…</span>
      </div>

      <div v-if="layout.data.value" class="plans">
        <WarehousePlan
          :layout="layout.data.value"
          :picks="result.data.value?.picks ?? []"
          :route="naive"
          :color="METHOD_COLORS.naive"
          :title="
            naive ? `${naive.label} — ${formatMeters(naive.distance_m)}` : 'Ordre de la commande'
          "
        />
        <WarehousePlan
          :layout="layout.data.value"
          :picks="result.data.value?.picks ?? []"
          :route="other"
          :color="METHOD_COLORS[compared]"
          :title="
            other ? `${other.label} — ${formatMeters(other.distance_m)}` : METHOD_SHORT[compared]
          "
        />
      </div>
      <p class="hint">
        Le préparateur part de la zone d'expédition (carré noir) et y revient. Il circule dans les
        allées et ne traverse jamais un rayonnage. Survolez un point pour voir l'emplacement et son
        rang de prélèvement.
      </p>
    </div>
  </section>
</template>

<style scoped>
.routes {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 20px;
}
.orders ul {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 6px;
  max-height: 70vh;
  overflow-y: auto;
}
.orders button {
  width: 100%;
  text-align: left;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-1);
  color: var(--text-primary);
  cursor: pointer;
}
.orders button.active {
  border-color: var(--series-1);
  box-shadow: inset 3px 0 0 var(--series-1);
}
.order-id {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.order-meta {
  color: var(--text-secondary);
  font-size: 0.8rem;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 18px 0 12px;
}
.plans {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
}
@media (max-width: 760px) {
  .routes {
    grid-template-columns: 1fr;
  }
  .orders ul {
    max-height: 220px;
  }
}
</style>
