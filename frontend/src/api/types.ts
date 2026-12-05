// Mirrors src/warehouse_optimizer/api/schemas.py (keep in sync).

export type MethodName = "naive" | "sshape" | "ortools";
export type ModelName = "naive_last_week" | "seasonal_mean" | "lightgbm";

export interface PointOut {
  x_m: number;
  y_m: number;
}

export interface WarehouseLayout {
  name: string;
  width_m: number;
  depth_m: number;
  aisle_count: number;
  aisle_width_m: number;
  aisle_length_m: number;
  rack_depth_m: number;
  bays_per_side: number;
  levels: number;
  aisle_x_m: number[];
  y_front_m: number;
  y_back_m: number;
  y_storage_start_m: number;
  y_storage_end_m: number;
  depot: { x_m: number; y_m: number; label: string };
}

export interface OrderLine {
  sku: string;
  location_id: string;
  quantity: number;
}

export interface Order {
  id: string;
  n_lines: number;
  n_aisles: number;
  lines: OrderLine[];
}

export interface Pick {
  location_id: string;
  aisle: number;
  side: "L" | "R";
  x_m: number;
  y_m: number;
}

export interface RouteOut {
  method: MethodName;
  label: string;
  distance_m: number;
  compute_time_ms: number;
  gain_vs_naive_pct: number | null;
  sequence: number[];
  path: PointOut[];
}

export interface OptimizeRouteRequest {
  order_id?: string;
  seed?: number;
  location_ids?: string[];
  methods?: MethodName[];
  time_limit_ms?: number;
}

export interface OptimizeRouteResponse {
  order_id: string | null;
  picks: Pick[];
  routes: Partial<Record<MethodName, RouteOut>>;
  best_method: MethodName;
}

export interface StaffingParams {
  lines_per_hour: number;
  hours_per_shift: number;
  safety_margin: number;
  min_pickers_when_open: number;
}

export interface ForecastOptions {
  source: "online_retail" | "synthetic" | "m5";
  series: string[];
  models: ModelName[];
  max_horizon_days: number;
  default_staffing: StaffingParams;
}

export interface ForecastRequest {
  series_id: string;
  horizon_days: number;
  model: ModelName;
  source?: "online_retail" | "synthetic" | "m5";
  history_days?: number;
  staffing?: Partial<StaffingParams>;
}

export interface ForecastPoint {
  date: string;
  value: number;
  is_open: boolean;
  pickers: number;
}

export interface ForecastResult {
  source: string;
  series_id: string;
  model_name: ModelName;
  horizon_days: number;
  history: { date: string; value: number }[];
  forecast: ForecastPoint[];
  staffing: StaffingParams;
  backtest: {
    folds: number;
    horizon_days: number;
    mae: number;
    rmse: number;
    mape: number | null;
    wape: number | null;
  } | null;
}

export interface MethodSummary {
  label: string;
  mean_distance_m: number;
  median_distance_m: number;
  p95_distance_m: number;
  total_distance_m: number;
  mean_time_ms: number;
  p95_time_ms: number;
}

export interface RoutingBenchmark {
  orders: number;
  lines_per_order: { mean: number; median: number; min: number; max: number };
  methods: Record<MethodName, MethodSummary>;
  gains_pct: { ortools_vs_naive: number; ortools_vs_sshape: number; sshape_vs_naive: number };
  by_size: { bin: string; orders: number; mean_distance_m: Record<MethodName, number> }[];
  optimality_gap: {
    orders_checked: number;
    ortools_mean_gap_pct?: number;
    ortools_optimal_share_pct?: number;
    sshape_mean_gap_pct?: number;
  };
  params?: { exact_max_lines: number; time_limit_ms: number; seed: number };
  batching: {
    batch_size: number;
    single_order_distance_per_order_m: number;
    fcfs: { batches: number; distance_per_order_m: number; gain_vs_single_pct: number };
    seed: { batches: number; distance_per_order_m: number; gain_vs_single_pct: number };
  };
}

export interface ForecastMetrics {
  source: string;
  params: { horizon_days: number; folds: number };
  cutoffs: string[];
  models: Record<
    string,
    { overall: { mae: number; rmse: number; mape: number | null; wape: number | null } }
  >;
  best_model: string;
  mae_gain_vs_naive_pct: Record<string, number>;
}

export interface Benchmarks {
  routing: RoutingBenchmark | null;
  forecast: ForecastMetrics | null;
}
