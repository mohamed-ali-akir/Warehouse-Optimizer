import type { PointOut, WarehouseLayout } from "../api/types";

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** SVG y axis points down: flip the warehouse y so that the shipping zone is at the bottom. */
export function flipY(layout: WarehouseLayout, y: number): number {
  return layout.depth_m - y;
}

export function toSvgPoints(layout: WarehouseLayout, path: PointOut[]): string {
  return path.map((p) => `${round(p.x_m)},${round(flipY(layout, p.y_m))}`).join(" ");
}

/** Two racks per aisle (left and right), in SVG coordinates. */
export function rackRects(layout: WarehouseLayout): Rect[] {
  const height = layout.y_storage_end_m - layout.y_storage_start_m;
  const y = flipY(layout, layout.y_storage_end_m);
  return layout.aisle_x_m.flatMap((x) => [
    {
      x: x - layout.aisle_width_m / 2 - layout.rack_depth_m,
      y,
      width: layout.rack_depth_m,
      height,
    },
    { x: x + layout.aisle_width_m / 2, y, width: layout.rack_depth_m, height },
  ]);
}

/** A pick is drawn next to the rack face it belongs to. */
export function pickX(layout: WarehouseLayout, x: number, side: "L" | "R"): number {
  const face = Math.max(0, layout.aisle_width_m / 2 - 0.45);
  return side === "L" ? x - face : x + face;
}

function round(v: number): number {
  return Math.round(v * 100) / 100;
}
