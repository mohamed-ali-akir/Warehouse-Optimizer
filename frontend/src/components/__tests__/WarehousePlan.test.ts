import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { layout, optimized } from "../../__fixtures__";
import WarehousePlan from "../WarehousePlan.vue";

describe("WarehousePlan", () => {
  it("draws racks, aisle labels, depot and picks", () => {
    const w = mount(WarehousePlan, { props: { layout, picks: optimized.picks, title: "Plan" } });
    expect(w.findAll("rect.rack")).toHaveLength(6);
    expect(w.findAll("text.aisle-label").map((t) => t.text())).toEqual(["A01", "A02", "A03"]);
    expect(w.findAll("circle.pick")).toHaveLength(1);
    expect(w.find("figcaption").text()).toBe("Plan");
    expect(w.find("[data-testid=route]").exists()).toBe(false);
  });

  it("draws the route and the visit rank of each pick", () => {
    const route = optimized.routes.ortools!;
    const w = mount(WarehousePlan, {
      props: { layout, picks: optimized.picks, route, color: "#257de0" },
    });
    const line = w.find("[data-testid=route]");
    expect(line.attributes("points")).toBe("0,13 2,13 2,11 2,13 0,13");
    expect(line.attributes("stroke")).toBe("#257de0");
    expect(w.find("circle.pick title").text()).toContain("prélevé en n° 1");
  });
});
