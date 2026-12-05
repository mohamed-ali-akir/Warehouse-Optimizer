import type {
  Benchmarks,
  ForecastOptions,
  ForecastResult,
  OptimizeRouteResponse,
  Order,
  WarehouseLayout,
} from "./api/types";

export const layout: WarehouseLayout = {
  name: "Test",
  width_m: 12,
  depth_m: 14,
  aisle_count: 3,
  aisle_width_m: 2,
  aisle_length_m: 10,
  rack_depth_m: 1,
  bays_per_side: 5,
  levels: 2,
  aisle_x_m: [2, 6, 10],
  y_front_m: 1,
  y_back_m: 13,
  y_storage_start_m: 2,
  y_storage_end_m: 12,
  depot: { x_m: 0, y_m: 1, label: "Zone d'expédition" },
};

export const orders: Order[] = [
  { id: "CMD-000001", n_lines: 2, n_aisles: 2, lines: [] },
  { id: "CMD-000002", n_lines: 3, n_aisles: 1, lines: [] },
];

const path = [
  { x_m: 0, y_m: 1 },
  { x_m: 2, y_m: 1 },
  { x_m: 2, y_m: 3 },
  { x_m: 2, y_m: 1 },
  { x_m: 0, y_m: 1 },
];

export const optimized: OptimizeRouteResponse = {
  order_id: "CMD-000001",
  picks: [{ location_id: "A01-L-01-1", aisle: 0, side: "L", x_m: 2, y_m: 3 }],
  routes: {
    naive: {
      method: "naive",
      label: "Naïf (ordre de la commande)",
      distance_m: 980.4,
      compute_time_ms: 0.1,
      gain_vs_naive_pct: 0,
      sequence: [0],
      path,
    },
    sshape: {
      method: "sshape",
      label: "S-shape (heuristique)",
      distance_m: 433.6,
      compute_time_ms: 0.1,
      gain_vs_naive_pct: 55.77,
      sequence: [0],
      path,
    },
    ortools: {
      method: "ortools",
      label: "OR-Tools (TSP)",
      distance_m: 400.1,
      compute_time_ms: 204,
      gain_vs_naive_pct: 59.19,
      sequence: [0],
      path,
    },
  },
  best_method: "ortools",
};

export const benchmarks: Benchmarks = {
  routing: {
    orders: 1000,
    lines_per_order: { mean: 12, median: 9, min: 3, max: 40 },
    methods: {
      naive: {
        label: "Naïf",
        mean_distance_m: 521,
        median_distance_m: 0,
        p95_distance_m: 0,
        total_distance_m: 0,
        mean_time_ms: 0.04,
        p95_time_ms: 0,
      },
      sshape: {
        label: "S-shape",
        mean_distance_m: 293,
        median_distance_m: 0,
        p95_distance_m: 0,
        total_distance_m: 0,
        mean_time_ms: 0.07,
        p95_time_ms: 0,
      },
      ortools: {
        label: "OR-Tools",
        mean_distance_m: 252,
        median_distance_m: 0,
        p95_distance_m: 0,
        total_distance_m: 0,
        mean_time_ms: 101,
        p95_time_ms: 0,
      },
    },
    gains_pct: { ortools_vs_naive: 51.59, ortools_vs_sshape: 13.85, sshape_vs_naive: 43.81 },
    by_size: [
      { bin: "1-5", orders: 10, mean_distance_m: { naive: 200, sshape: 180, ortools: 160 } },
    ],
    optimality_gap: { orders_checked: 564, ortools_mean_gap_pct: 0 },
    batching: {
      batch_size: 4,
      single_order_distance_per_order_m: 252,
      fcfs: { batches: 250, distance_per_order_m: 99, gain_vs_single_pct: 60.5 },
      seed: { batches: 250, distance_per_order_m: 91, gain_vs_single_pct: 63.67 },
    },
  },
  forecast: {
    source: "synthetic",
    params: { horizon_days: 14, folds: 12 },
    cutoffs: ["2025-07-17"],
    models: {
      naive_last_week: { overall: { mae: 341.8, rmse: 797.1, mape: 17, wape: 17.6 } },
      lightgbm: { overall: { mae: 171.7, rmse: 345.9, mape: 8.6, wape: 8.8 } },
    },
    best_model: "lightgbm",
    mae_gain_vs_naive_pct: { naive_last_week: 0, lightgbm: 49.8 },
  },
};

export const forecastOptions: ForecastOptions = {
  source: "online_retail",
  series: ["international", "united_kingdom"],
  models: ["naive_last_week", "seasonal_mean", "lightgbm"],
  max_horizon_days: 60,
  default_staffing: {
    lines_per_hour: 120,
    hours_per_shift: 7,
    safety_margin: 0.1,
    min_pickers_when_open: 1,
  },
};

export const forecastResult: ForecastResult = {
  source: "online_retail",
  series_id: "united_kingdom",
  model_name: "lightgbm",
  horizon_days: 2,
  history: [{ date: "2025-12-31", value: 1000 }],
  forecast: [
    { date: "2026-01-01", value: 0, is_open: false, pickers: 0 },
    { date: "2026-01-02", value: 3370, is_open: true, pickers: 5 },
  ],
  staffing: forecastOptions.default_staffing,
  backtest: { folds: 3, horizon_days: 14, mae: 314.2, rmse: 400, mape: 9, wape: 9 },
};
