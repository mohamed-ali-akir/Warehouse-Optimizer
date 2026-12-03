import { describe, expect, it } from "vitest";
import { layout } from "../../__fixtures__";
import { flipY, pickX, rackRects, toSvgPoints } from "../geometry";

describe("geometry", () => {
  it("flips the y axis so that the depot is at the bottom", () => {
    expect(flipY(layout, 1)).toBe(13);
    expect(
      toSvgPoints(layout, [
        { x_m: 0, y_m: 1 },
        { x_m: 2, y_m: 3.333 },
      ]),
    ).toBe("0,13 2,10.67");
  });
  it("draws two racks per aisle, around the aisle centre line", () => {
    const racks = rackRects(layout);
    expect(racks).toHaveLength(6);
    expect(racks[0]).toEqual({ x: 0, y: 2, width: 1, height: 10 });
    expect(racks[1]).toEqual({ x: 3, y: 2, width: 1, height: 10 });
  });
  it("places picks next to their rack face", () => {
    expect(pickX(layout, 6, "L")).toBeCloseTo(5.45);
    expect(pickX(layout, 6, "R")).toBeCloseTo(6.55);
    expect(pickX({ ...layout, aisle_width_m: 0.5 }, 6, "L")).toBe(6);
  });
});
