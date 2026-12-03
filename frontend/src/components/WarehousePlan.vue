<script setup lang="ts">
import { computed } from "vue";
import type { Pick, RouteOut, WarehouseLayout } from "../api/types";
import { flipY, pickX, rackRects, toSvgPoints } from "../utils/geometry";

const props = defineProps<{
  layout: WarehouseLayout;
  picks?: Pick[];
  route?: RouteOut | null;
  color?: string;
  title?: string;
}>();

const racks = computed(() => rackRects(props.layout));
const points = computed(() => (props.route ? toSvgPoints(props.layout, props.route.path) : ""));
const viewBox = computed(() => `-1 -1 ${props.layout.width_m + 2} ${props.layout.depth_m + 2}`);
/** Visit rank of each pick (1-based) for the tooltip. */
const rank = computed(() => {
  const r = new Map<number, number>();
  props.route?.sequence.forEach((pickIndex, k) => r.set(pickIndex, k + 1));
  return r;
});
const labelY = computed(() =>
  flipY(props.layout, (props.layout.y_storage_end_m + props.layout.depth_m) / 2),
);
</script>

<template>
  <figure class="plan">
    <figcaption v-if="title">{{ title }}</figcaption>
    <svg
      :viewBox="viewBox"
      role="img"
      :aria-label="title ?? layout.name"
      preserveAspectRatio="xMidYMid meet"
    >
      <rect class="building" x="0" y="0" :width="layout.width_m" :height="layout.depth_m" />
      <rect
        v-for="(r, i) in racks"
        :key="i"
        class="rack"
        :x="r.x"
        :y="r.y"
        :width="r.width"
        :height="r.height"
      />
      <text
        v-for="(x, i) in layout.aisle_x_m"
        :key="`a${i}`"
        class="aisle-label"
        :x="x"
        :y="labelY"
      >
        A{{ String(i + 1).padStart(2, "0") }}
      </text>
      <polyline
        v-if="route"
        class="route"
        :points="points"
        :stroke="color ?? 'var(--series-1)'"
        data-testid="route"
      />
      <g v-for="(p, i) in picks ?? []" :key="p.location_id + i">
        <circle class="pick" :cx="pickX(layout, p.x_m, p.side)" :cy="flipY(layout, p.y_m)" r="0.55">
          <title>
            {{ p.location_id }}{{ rank.get(i) ? ` — prélevé en n° ${rank.get(i)}` : "" }}
          </title>
        </circle>
      </g>
      <rect
        class="depot"
        :x="layout.depot.x_m - 0.9"
        :y="flipY(layout, layout.depot.y_m) - 0.9"
        width="1.8"
        height="1.8"
        rx="0.3"
      >
        <title>{{ layout.depot.label }}</title>
      </rect>
      <text
        class="depot-label"
        :x="layout.depot.x_m + 1.4"
        :y="flipY(layout, layout.depot.y_m) + 0.5"
      >
        {{ layout.depot.label }}
      </text>
    </svg>
  </figure>
</template>

<style scoped>
.plan {
  margin: 0;
}
figcaption {
  font-weight: 600;
  margin-bottom: 6px;
}
svg {
  width: 100%;
  height: auto;
  display: block;
  background: var(--surface-1);
  border: 1px solid var(--border);
  border-radius: 10px;
}
.building {
  fill: none;
  stroke: var(--border);
  stroke-width: 0.15;
}
.rack {
  fill: var(--rack);
  stroke: var(--rack-edge);
  stroke-width: 0.08;
}
.aisle-label {
  fill: var(--text-secondary);
  font-size: 1.1px;
  text-anchor: middle;
  dominant-baseline: middle;
}
.route {
  fill: none;
  stroke-width: 0.35;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.pick {
  fill: var(--text-primary);
  stroke: var(--surface-1);
  stroke-width: 0.25;
}
.depot {
  fill: var(--text-primary);
}
.depot-label {
  fill: var(--text-primary);
  font-size: 1.2px;
  dominant-baseline: middle;
}
</style>
