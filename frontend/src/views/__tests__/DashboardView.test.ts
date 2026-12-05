import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { benchmarks, forecastOptions, forecastResult } from "../../__fixtures__";
import DashboardView from "../DashboardView.vue";

const api = vi.hoisted(() => ({
  benchmarks: vi.fn(),
  forecastOptions: vi.fn(),
  forecast: vi.fn(),
}));
vi.mock("../../api/client", () => ({ api }));
// Canvas is not available in jsdom: replace the charts by stubs that expose their data.
vi.mock("vue-chartjs", () => {
  const stub = (name: string) => ({
    name,
    props: ["data", "options"],
    template: `<div class="chart-stub" :data-labels="JSON.stringify(data.labels)"></div>`,
  });
  return { Bar: stub("Bar"), Line: stub("Line") };
});

const nbsp = (s: string) => s.replace(/\s/g, " ");

beforeEach(() => {
  api.benchmarks.mockResolvedValue(benchmarks);
  api.forecastOptions.mockResolvedValue(forecastOptions);
  api.forecast.mockResolvedValue(forecastResult);
});

describe("DashboardView", () => {
  it("shows routing gains from the benchmark", async () => {
    const w = mount(DashboardView);
    await flushPromises();
    const tiles = nbsp(w.find("[data-testid=routing-tiles]").text());
    expect(tiles).toContain("−51,6 %");
    expect(tiles).toContain("−13,9 %");
    expect(tiles).toContain("564 commandes");
    expect(tiles).toContain("−63,7 %");
  });

  it("runs a forecast with the staffing parameters and shows pickers", async () => {
    const w = mount(DashboardView);
    await flushPromises();
    expect(api.forecast).toHaveBeenCalledWith({
      series_id: "united_kingdom",
      model: "lightgbm",
      horizon_days: 14,
      staffing: { lines_per_hour: 120, hours_per_shift: 7, safety_margin: 0.1 },
    });
    const tiles = nbsp(w.find("[data-testid=forecast-tiles]").text());
    expect(tiles).toContain("3 370"); // lines to pick
    expect(tiles).toContain("5"); // peak pickers
    expect(tiles).toContain("1 jours ouvrés");

    await w.find("input[name=horizon]").setValue(7);
    await w.find("select[name=model]").setValue("seasonal_mean");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(api.forecast).toHaveBeenLastCalledWith(
      expect.objectContaining({ horizon_days: 7, model: "seasonal_mean" }),
    );
  });

  it("lists the forecast model comparison with the best model highlighted", async () => {
    const w = mount(DashboardView);
    await flushPromises();
    const best = w.find("tr.best");
    expect(best.text()).toContain("LightGBM");
    expect(nbsp(best.text())).toContain("49,8 %");
  });

  it("uses the API staffing defaults and validates empty fields", async () => {
    api.forecastOptions.mockResolvedValueOnce({
      ...forecastOptions,
      default_staffing: { ...forecastOptions.default_staffing, lines_per_hour: 90 },
    });
    const w = mount(DashboardView);
    await flushPromises();
    expect(api.forecast).toHaveBeenLastCalledWith(
      expect.objectContaining({ staffing: expect.objectContaining({ lines_per_hour: 90 }) }),
    );
    const calls = api.forecast.mock.calls.length;
    await w.find("input[name=horizon]").setValue("");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(api.forecast.mock.calls.length).toBe(calls);
    expect(w.find("[role=alert]").text()).toContain("champs");
  });

  it("renders a forecast without history", async () => {
    api.forecast.mockResolvedValueOnce({ ...forecastResult, history: [] });
    const w = mount(DashboardView);
    await flushPromises();
    expect(w.find("[data-testid=forecast-tiles]").exists()).toBe(true);
  });

  it("reports unavailable forecast options", async () => {
    api.forecastOptions.mockRejectedValueOnce(new Error("Jeu M5 non disponible"));
    const w = mount(DashboardView);
    await flushPromises();
    expect(w.text()).toContain("Options de prévision indisponibles : Jeu M5 non disponible");
  });

  it("shows an error when results are missing", async () => {
    api.benchmarks.mockRejectedValueOnce(new Error("aucun résultat"));
    const w = mount(DashboardView);
    await flushPromises();
    expect(w.find("[role=alert]").text()).toBe("aucun résultat");
  });
});
