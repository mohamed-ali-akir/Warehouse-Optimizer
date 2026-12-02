import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { layout, optimized, orders } from "../../__fixtures__";
import RoutesView from "../RoutesView.vue";

const api = vi.hoisted(() => ({
  warehouse: vi.fn(),
  sampleOrders: vi.fn(),
  optimizeRoute: vi.fn(),
}));
vi.mock("../../api/client", () => ({ api }));

const nbsp = (s: string) => s.replace(/\s/g, " ");

beforeEach(() => {
  api.warehouse.mockResolvedValue(layout);
  api.sampleOrders.mockResolvedValue(orders);
  api.optimizeRoute.mockResolvedValue(optimized);
});

describe("RoutesView", () => {
  it("optimises the first order on load and shows the gains", async () => {
    const w = mount(RoutesView);
    await flushPromises();
    expect(api.optimizeRoute).toHaveBeenCalledWith({ order_id: "CMD-000001" });
    const tiles = nbsp(w.find("[data-testid=route-tiles]").text());
    expect(tiles).toContain("980 m");
    expect(tiles).toContain("400 m");
    expect(tiles).toContain("−59,2 %");
    expect(tiles).toContain("580 m"); // saved distance
    expect(w.findAll("figure")).toHaveLength(2);
  });

  it("switches the compared method and the selected order", async () => {
    const w = mount(RoutesView);
    await flushPromises();
    await w.findAll(".segmented button")[0]!.trigger("click");
    expect(w.findAll("figcaption")[1]!.text()).toContain("S-shape");
    await w.findAll(".orders button")[1]!.trigger("click");
    await flushPromises();
    expect(api.optimizeRoute).toHaveBeenLastCalledWith({ order_id: "CMD-000002" });
    expect(w.findAll(".orders button")[1]!.attributes("aria-pressed")).toBe("true");
  });

  it("shows a longer route as an increase, not a reduction", async () => {
    const worse = structuredClone(optimized);
    worse.routes.sshape!.gain_vs_naive_pct = -8.5;
    worse.routes.sshape!.distance_m = 1063.7;
    api.optimizeRoute.mockResolvedValueOnce(worse);
    const w = mount(RoutesView);
    await flushPromises();
    expect(nbsp(w.find("[data-testid=route-tiles]").text())).toContain("+8,5 %");
    await w.findAll(".segmented button")[0]!.trigger("click");
    const tiles = nbsp(w.find("[data-testid=route-tiles]").text());
    expect(tiles).toContain("Distance supplémentaire");
    expect(tiles).toContain("83 m");
  });

  it("clears the previous result when a newer request fails", async () => {
    const w = mount(RoutesView);
    await flushPromises();
    api.optimizeRoute.mockRejectedValueOnce(new Error("erreur interne"));
    await w.findAll(".orders button")[1]!.trigger("click");
    await flushPromises();
    expect(w.find("[role=alert]").text()).toBe("erreur interne");
    expect(w.find("[data-testid=route-tiles]").exists()).toBe(false);
  });

  it("shows API errors", async () => {
    api.optimizeRoute.mockRejectedValueOnce(new Error("API injoignable"));
    const w = mount(RoutesView);
    await flushPromises();
    expect(w.find("[role=alert]").text()).toBe("API injoignable");
    expect(w.find("[data-testid=route-tiles]").exists()).toBe(false);
  });
});
