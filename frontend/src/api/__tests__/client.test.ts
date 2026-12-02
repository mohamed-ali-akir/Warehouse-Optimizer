import { afterEach, describe, expect, it, vi } from "vitest";
import { api, API_DOCS_URL, ApiError } from "../client";

function mockFetch(status: number, body: unknown, isJson = true) {
  const fn = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: () => (isJson ? Promise.resolve(body) : Promise.reject(new SyntaxError("not JSON"))),
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("calls the relative /api base with JSON", async () => {
    const fetch = mockFetch(200, { order_id: "CMD-000001" });
    await api.optimizeRoute({ order_id: "CMD-000001" });
    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe("/api/optimize-route");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ order_id: "CMD-000001" });
    expect(init.headers.get("Content-Type")).toBe("application/json");
  });

  it("builds query strings", async () => {
    const fetch = mockFetch(200, []);
    await api.sampleOrders(5, 7);
    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe("/api/orders/sample?count=5&seed=7");
    expect(init.headers.has("Content-Type")).toBe(false); // simple GET, no CORS preflight
  });

  it("surfaces string and validation error details", async () => {
    mockFetch(404, { detail: "commande inconnue : CMD-999999" });
    await expect(api.benchmarks()).rejects.toMatchObject({
      status: 404,
      message: "commande inconnue : CMD-999999",
    });
    mockFetch(422, { detail: [{ msg: "champ requis" }, { msg: "trop grand" }] });
    await expect(
      api.forecast({ series_id: "x", horizon_days: 1, model: "lightgbm" }),
    ).rejects.toThrow("champ requis ; trop grand");
    mockFetch(500, null);
    await expect(api.warehouse()).rejects.toThrow("Erreur HTTP 500");
  });

  it("reports an unreachable API", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = await api.forecastOptions().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(0);
  });
});

it("points the documentation link to the proxied Swagger UI", () => {
  expect(API_DOCS_URL).toBe("/api/docs");
});

it("treats a proxy 502 without JSON as an unreachable API", async () => {
  mockFetch(502, null, false);
  await expect(api.benchmarks()).rejects.toMatchObject({
    status: 502,
    message: expect.stringContaining("injoignable"),
  });
});

it("rejects a successful response that is not JSON", async () => {
  mockFetch(200, null, false);
  await expect(api.warehouse()).rejects.toThrow("pas du JSON");
});
