<script setup lang="ts">
import type { ChartData, ChartOptions } from "chart.js";
import { computed, onMounted, reactive } from "vue";
import { Bar, Line } from "vue-chartjs";
import { api } from "../api/client";
import type { ModelName } from "../api/types";
import { themeColors } from "../charts";
import MetricTile from "../components/MetricTile.vue";
import { useAsync } from "../composables/useAsync";
import { formatDay, formatGain, formatMeters, formatNumber, formatPct } from "../utils/format";
import { METHOD_COLORS, METHOD_SHORT, METHODS } from "../utils/methods";

const benchmarks = useAsync(api.benchmarks);
const options = useAsync(api.forecastOptions);
const forecast = useAsync(api.forecast);

const MODEL_LABELS: Record<ModelName, string> = {
  naive_last_week: "Naïf (semaine précédente)",
  seasonal_mean: "Moyenne saisonnière",
  lightgbm: "LightGBM",
};

const form = reactive({
  series_id: "electronics",
  model: "lightgbm" as ModelName,
  horizon_days: 14,
  lines_per_hour: 120,
  hours_per_shift: 7,
  safety_margin_pct: 10,
});

const maxHorizon = computed(() => options.data.value?.max_horizon_days ?? 60);
const modelChoices = computed(() =>
  (options.data.value?.models ?? (Object.keys(MODEL_LABELS) as ModelName[])).map((m) => ({
    value: m,
    label: MODEL_LABELS[m] ?? m,
  })),
);

function formIsValid(): boolean {
  const numbers = [
    form.horizon_days,
    form.lines_per_hour,
    form.hours_per_shift,
    form.safety_margin_pct,
  ];
  return numbers.every((n) => typeof n === "number" && Number.isFinite(n));
}

function runForecast(): Promise<unknown> {
  if (!formIsValid()) {
    forecast.error.value = "Renseignez tous les champs numériques.";
    return Promise.resolve(null);
  }
  return forecast.run({
    series_id: form.series_id,
    model: form.model,
    horizon_days: form.horizon_days,
    staffing: {
      lines_per_hour: form.lines_per_hour,
      hours_per_shift: form.hours_per_shift,
      safety_margin: form.safety_margin_pct / 100,
    },
  });
}

onMounted(async () => {
  await Promise.all([benchmarks.run(), options.run()]);
  const opts = options.data.value;
  if (opts) {
    // Defaults come from the API (configs/forecast.yaml), not from the front-end.
    form.lines_per_hour = opts.default_staffing.lines_per_hour;
    form.hours_per_shift = opts.default_staffing.hours_per_shift;
    form.safety_margin_pct = Math.round(opts.default_staffing.safety_margin * 100);
    const first = opts.series[0];
    if (first && !opts.series.includes(form.series_id)) form.series_id = first;
  }
  await runForecast();
});

const routing = computed(() => benchmarks.data.value?.routing ?? null);
const fmetrics = computed(() => benchmarks.data.value?.forecast ?? null);

function axes(title: string): ChartOptions<"bar" | "line">["scales"] {
  const c = themeColors();
  return {
    x: { grid: { display: false }, ticks: { color: c.muted } },
    y: {
      beginAtZero: true,
      grid: { color: c.grid },
      ticks: { color: c.muted },
      title: { display: true, text: title, color: c.muted },
    },
  };
}

const distanceData = computed<ChartData<"bar">>(() => {
  const r = routing.value;
  return {
    labels: METHODS.map((m) => METHOD_SHORT[m]),
    datasets: [
      {
        label: "Distance moyenne par commande (m)",
        data: r ? METHODS.map((m) => r.methods[m].mean_distance_m) : [],
        backgroundColor: METHODS.map((m) => METHOD_COLORS[m]),
        borderRadius: 4,
        maxBarThickness: 56,
      },
    ],
  };
});

const bySizeData = computed<ChartData<"line">>(() => {
  const rows = routing.value?.by_size ?? [];
  return {
    labels: rows.map((r) => r.bin),
    datasets: METHODS.map((m) => ({
      label: METHOD_SHORT[m],
      data: rows.map((r) => r.mean_distance_m[m]),
      borderColor: METHOD_COLORS[m],
      backgroundColor: METHOD_COLORS[m],
      borderWidth: 2,
      pointRadius: 4,
    })),
  };
});

const forecastData = computed<ChartData<"line">>(() => {
  const f = forecast.data.value;
  if (!f) return { labels: [], datasets: [] };
  const hist = f.history.slice(-28);
  const labels = [
    ...hist.map((h) => formatDay(h.date)),
    ...f.forecast.map((p) => formatDay(p.date)),
  ];
  const pad = (n: number) => Array<number | null>(Math.max(0, n)).fill(null);
  const bridge = hist.length ? [hist[hist.length - 1]!.value] : [];
  return {
    labels,
    datasets: [
      {
        label: "Historique (lignes/jour)",
        data: [...hist.map((h) => h.value), ...pad(f.forecast.length)],
        borderColor: themeColors().muted,
        backgroundColor: themeColors().muted,
        borderWidth: 2,
        pointRadius: 0,
      },
      {
        label: `Prévision — ${MODEL_LABELS[f.model_name]}`,
        data: [...pad(hist.length - 1), ...bridge, ...f.forecast.map((p) => p.value)],
        borderColor: METHOD_COLORS.ortools,
        backgroundColor: METHOD_COLORS.ortools,
        borderWidth: 2,
        borderDash: [6, 4],
        pointRadius: 3,
      },
    ],
  };
});

const pickersData = computed<ChartData<"bar">>(() => {
  const f = forecast.data.value;
  return {
    labels: f?.forecast.map((p) => formatDay(p.date)) ?? [],
    datasets: [
      {
        label: "Préparateurs nécessaires",
        data: f?.forecast.map((p) => p.pickers) ?? [],
        backgroundColor: METHOD_COLORS.ortools,
        borderRadius: 4,
        maxBarThickness: 28,
      },
    ],
  };
});

const staffingTotals = computed(() => {
  const f = forecast.data.value;
  if (!f) return null;
  const open = f.forecast.filter((p) => p.is_open);
  return {
    lines: f.forecast.reduce((s, p) => s + p.value, 0),
    peak: Math.max(0, ...f.forecast.map((p) => p.pickers)),
    personDays: f.forecast.reduce((s, p) => s + p.pickers, 0),
    openDays: open.length,
  };
});

const barOptions = computed<ChartOptions<"bar">>(() => ({
  responsive: true,
  maintainAspectRatio: false,
  plugins: { legend: { display: false } },
  scales: axes("mètres") as ChartOptions<"bar">["scales"],
}));
const lineOptions = (title: string) =>
  computed<ChartOptions<"line">>(() => ({
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { labels: { color: themeColors().text, usePointStyle: true } } },
    scales: axes(title) as ChartOptions<"line">["scales"],
  }));
const bySizeOptions = lineOptions("mètres par commande");
const forecastOptions = lineOptions("lignes de commande / jour");
const pickersOptions = computed<ChartOptions<"bar">>(() => ({
  ...barOptions.value,
  scales: axes("préparateurs") as ChartOptions<"bar">["scales"],
}));
</script>

<template>
  <section class="dashboard">
    <p v-if="benchmarks.error.value" class="error" role="alert">{{ benchmarks.error.value }}</p>
    <p v-if="options.error.value" class="error" role="alert">
      Options de prévision indisponibles : {{ options.error.value }}
    </p>

    <h2>Gains du routage</h2>
    <p v-if="routing" class="hint">
      Benchmark sur {{ formatNumber(routing.orders) }} commandes simulées ({{
        formatNumber(routing.lines_per_order.mean, 1)
      }}
      lignes en moyenne).
    </p>
    <div v-if="routing" class="tiles" data-testid="routing-tiles">
      <MetricTile
        label="OR-Tools vs ordre de la commande"
        :value="formatGain(routing.gains_pct.ortools_vs_naive)"
        :sub="`${formatMeters(routing.methods.naive.mean_distance_m)} → ${formatMeters(routing.methods.ortools.mean_distance_m)} par commande`"
        :accent="METHOD_COLORS.ortools"
      />
      <MetricTile
        label="OR-Tools vs S-shape"
        :value="formatGain(routing.gains_pct.ortools_vs_sshape)"
        sub="face à l'heuristique classique"
        :accent="METHOD_COLORS.sshape"
      />
      <MetricTile
        label="Écart à l'optimum exact"
        :value="formatPct(routing.optimality_gap.ortools_mean_gap_pct, 2)"
        :sub="`sur ${routing.optimality_gap.orders_checked} commandes ≤ ${routing.params?.exact_max_lines ?? 10} lignes (Held-Karp)`"
      />
      <MetricTile
        :label="`Regroupement par ${routing.batching.batch_size} commandes`"
        :value="formatGain(routing.batching.seed.gain_vs_single_pct)"
        sub="distance par commande (similarité d'allées)"
      />
    </div>
    <div v-if="routing" class="charts">
      <div class="card">
        <h3>Distance moyenne par commande</h3>
        <div class="chart"><Bar :data="distanceData" :options="barOptions" /></div>
      </div>
      <div class="card">
        <h3>Distance selon la taille de la commande</h3>
        <div class="chart"><Line :data="bySizeData" :options="bySizeOptions" /></div>
      </div>
    </div>

    <h2>Prévision de la demande et effectif</h2>
    <form class="card form" @submit.prevent="runForecast">
      <label>
        Catégorie
        <select v-model="form.series_id" name="series">
          <option v-for="s in options.data.value?.series ?? [form.series_id]" :key="s" :value="s">
            {{ s }}
          </option>
        </select>
      </label>
      <label>
        Modèle
        <select v-model="form.model" name="model">
          <option v-for="m in modelChoices" :key="m.value" :value="m.value">{{ m.label }}</option>
        </select>
      </label>
      <label>
        Horizon (jours)
        <input
          v-model.number="form.horizon_days"
          type="number"
          min="1"
          :max="maxHorizon"
          name="horizon"
          required
        />
      </label>
      <label>
        Lignes / heure / préparateur
        <input v-model.number="form.lines_per_hour" type="number" min="1" max="10000" required />
      </label>
      <label>
        Heures / poste
        <input
          v-model.number="form.hours_per_shift"
          type="number"
          min="0.5"
          max="24"
          step="0.5"
          required
        />
      </label>
      <label>
        Marge de sécurité (%)
        <input v-model.number="form.safety_margin_pct" type="number" min="0" max="200" required />
      </label>
      <button type="submit" class="primary" :disabled="forecast.loading.value">
        {{ forecast.loading.value ? "Calcul…" : "Prévoir" }}
      </button>
    </form>
    <p v-if="forecast.error.value" class="error" role="alert">{{ forecast.error.value }}</p>

    <div v-if="staffingTotals && forecast.data.value" class="tiles" data-testid="forecast-tiles">
      <MetricTile
        label="Lignes à préparer"
        :value="formatNumber(staffingTotals.lines)"
        :sub="`sur ${forecast.data.value.horizon_days} jours (${staffingTotals.openDays} jours ouvrés)`"
      />
      <MetricTile
        label="Pic de préparateurs"
        :value="formatNumber(staffingTotals.peak)"
        :sub="`${formatNumber(staffingTotals.personDays)} jours-personne au total`"
      />
      <MetricTile
        label="Erreur du modèle (MAE)"
        :value="forecast.data.value.backtest ? formatNumber(forecast.data.value.backtest.mae) : '—'"
        sub="lignes/jour, validation temporelle récente"
      />
    </div>
    <div v-if="forecast.data.value" class="charts">
      <div class="card">
        <h3>Demande : 4 dernières semaines et prévision</h3>
        <div class="chart"><Line :data="forecastData" :options="forecastOptions" /></div>
      </div>
      <div class="card">
        <h3>Préparateurs nécessaires par jour</h3>
        <div class="chart"><Bar :data="pickersData" :options="pickersOptions" /></div>
      </div>
    </div>

    <div v-if="fmetrics" class="card">
      <h3>
        Comparaison des modèles (validation temporelle, {{ fmetrics.cutoffs.length }} coupures)
      </h3>
      <table>
        <thead>
          <tr>
            <th scope="col">Modèle</th>
            <th scope="col">MAE</th>
            <th scope="col">RMSE</th>
            <th scope="col">MAPE</th>
            <th scope="col">Gain MAE vs naïf</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(m, name) in fmetrics.models"
            :key="name"
            :class="{ best: name === fmetrics.best_model }"
          >
            <th scope="row">{{ MODEL_LABELS[name as ModelName] ?? name }}</th>
            <td>{{ formatNumber(m.overall.mae, 1) }}</td>
            <td>{{ formatNumber(m.overall.rmse, 1) }}</td>
            <td>{{ formatPct(m.overall.mape) }}</td>
            <td>{{ formatPct(fmetrics.mae_gain_vs_naive_pct[name]) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
h2 {
  margin: 28px 0 6px;
}
h2:first-of-type {
  margin-top: 0;
}
h3 {
  margin: 0 0 10px;
  font-size: 0.95rem;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  margin: 12px 0;
}
.charts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
  margin-bottom: 12px;
}
.chart {
  position: relative;
  height: 260px;
}
.form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
  align-items: end;
}
.form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.85rem;
  color: var(--text-secondary);
}
table {
  width: 100%;
  border-collapse: collapse;
  font-variant-numeric: tabular-nums;
}
th,
td {
  text-align: right;
  padding: 6px 8px;
  border-bottom: 1px solid var(--border);
}
th:first-child {
  text-align: left;
}
tr.best th,
tr.best td {
  font-weight: 650;
}
.card {
  overflow-x: auto;
}
</style>
