"""Plan and route drawings (PNG or SVG, chosen from the file extension)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.patches import Rectangle

from warehouse_optimizer.warehouse.layout import Location, Point, Warehouse

# Reference categorical palette (validated for colour-blind readers), fixed order.
SERIES_COLORS = ("#257de0", "#f47230", "#00b894")
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
RACK_FILL = "#e3e3e3"
RACK_EDGE = "#bdbdbd"


@dataclass(frozen=True, slots=True)
class RouteDrawing:
    label: str
    path: Sequence[Point]
    color: str = SERIES_COLORS[0]


def _draw_layout(ax: Axes, wh: Warehouse) -> None:
    ax.add_patch(
        Rectangle((0, 0), wh.width, wh.depth, fill=False, edgecolor=RACK_EDGE, linewidth=1.0)
    )
    height = wh.y_storage_end - wh.y_storage_start
    for aisle in range(wh.aisle_count):
        x = wh.aisle_x(aisle)
        for x0 in (x - wh.aisle_width / 2 - wh.rack_depth, x + wh.aisle_width / 2):
            ax.add_patch(
                Rectangle(
                    (x0, wh.y_storage_start),
                    wh.rack_depth,
                    height,
                    facecolor=RACK_FILL,
                    edgecolor=RACK_EDGE,
                    linewidth=0.6,
                )
            )
        ax.text(
            x,
            wh.y_storage_end + (wh.depth - wh.y_storage_end) / 2,
            f"A{aisle + 1:02d}",
            ha="center",
            va="center",
            fontsize=7,
            color=TEXT_SECONDARY,
        )
    ax.plot(
        wh.depot.x,
        wh.depot.y,
        marker="s",
        markersize=11,
        color=TEXT_PRIMARY,
        zorder=5,
    )
    ax.annotate(
        wh.config.depot.label,
        (wh.depot.x, wh.depot.y),
        xytext=(0, -14),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=8,
        color=TEXT_PRIMARY,
    )


def plot_plan(
    warehouse: Warehouse,
    out_path: str | Path,
    picks: Sequence[Location] = (),
    routes: Sequence[RouteDrawing] = (),
    title: str | None = None,
) -> Path:
    """Draw the warehouse plan, optional picks and routes; return the written path."""
    out_path = Path(out_path)
    if out_path.suffix.lower() not in {".png", ".svg"}:
        raise ValueError("format non supporté : utilisez .png ou .svg")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    aspect = warehouse.depth / warehouse.width
    fig, ax = plt.subplots(figsize=(10, max(4.0, 10 * aspect + 1.2)))
    _draw_layout(ax, warehouse)

    # Small offsets so that overlapping routes stay distinguishable.
    offsets = [((i - (len(routes) - 1) / 2) * 0.35) for i in range(len(routes))]
    for route, offset in zip(routes, offsets, strict=True):
        xs = [p.x + offset for p in route.path]
        ys = [p.y + offset for p in route.path]
        ax.plot(xs, ys, color=route.color, linewidth=2, label=route.label, zorder=3)

    if picks:
        # Draw each pick next to the rack face it belongs to (left or right of the aisle).
        face = max(0.0, warehouse.aisle_width / 2 - 0.45)
        ax.scatter(
            [loc.x - face if loc.side == "L" else loc.x + face for loc in picks],
            [loc.y for loc in picks],
            s=40,
            color=TEXT_PRIMARY,
            edgecolors="white",
            linewidths=1.5,
            zorder=6,
            label=f"Emplacements à prélever ({len(picks)})",
        )

    ax.set_xlim(-1, warehouse.width + 1)
    ax.set_ylim(-2, warehouse.depth + 1)
    ax.set_aspect("equal")
    ax.set_xlabel("x (m)", color=TEXT_SECONDARY, fontsize=8)
    ax.set_ylabel("y (m)", color=TEXT_SECONDARY, fontsize=8)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=7)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(title or warehouse.config.name, color=TEXT_PRIMARY, fontsize=11, loc="left")
    if routes or picks:
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.08),
            ncol=min(4, len(routes) + (1 if picks else 0)),
            frameon=False,
            fontsize=8,
        )
    fig.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_path
