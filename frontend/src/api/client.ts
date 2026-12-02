import type {
  Benchmarks,
  ForecastOptions,
  ForecastRequest,
  ForecastResult,
  OptimizeRouteRequest,
  OptimizeRouteResponse,
  Order,
  WarehouseLayout,
} from "./types";

/** Base URL of the API: always relative, served by the nginx container or the Vite proxy. */
export const API_BASE = "/api";
/** Status codes returned by the proxy itself when the API is down. */
const PROXY_DOWN = new Set([502, 503, 504]);
const UNREACHABLE = "API injoignable : vérifiez qu'elle est démarrée.";

/** Swagger UI of the API (the proxy also forwards /openapi.json, which it loads). */
export const API_DOCS_URL = `${API_BASE}/docs`;

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : String(d)))
        .join(" ; ");
    }
  }
  return `Erreur HTTP ${status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(init?.headers);
    // Only requests with a body are JSON: plain GETs stay "simple" (no CORS preflight).
    if (init?.body !== undefined) headers.set("Content-Type", "application/json");
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    // A 5xx without a JSON body comes from the proxy, not from the API.
    if (body === undefined && PROXY_DOWN.has(response.status)) {
      throw new ApiError(response.status, UNREACHABLE);
    }
    throw new ApiError(response.status, errorMessage(response.status, body));
  }
  if (body === undefined) {
    throw new ApiError(response.status, "Réponse inattendue de l'API (pas du JSON).");
  }
  return body as T;
}

export const api = {
  warehouse: () => request<WarehouseLayout>("/warehouse"),
  sampleOrders: (count = 20, seed = 42) =>
    request<Order[]>(`/orders/sample?count=${count}&seed=${seed}`),
  optimizeRoute: (body: OptimizeRouteRequest) =>
    request<OptimizeRouteResponse>("/optimize-route", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  forecastOptions: () => request<ForecastOptions>("/forecast/options"),
  forecast: (body: ForecastRequest) =>
    request<ForecastResult>("/forecast", { method: "POST", body: JSON.stringify(body) }),
  benchmarks: () => request<Benchmarks>("/benchmarks"),
};
