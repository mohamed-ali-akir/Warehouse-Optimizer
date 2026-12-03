"""Benchmark charts (PNG) for the README and the dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.axes import Axes

from warehouse_optimizer.routing.base import METHODS
from warehouse_optimizer.warehouse.visualize import TEXT_PRIMARY, TEXT_SECONDARY

# Colour follows the method everywhere (charts, plan, front-end).
METHOD_COLORS = {"naive": "#f47230", "sshape": "#00b894", "ortools": "#257de0"}
GRID = "#e6e6e6"


def _style(ax: Axes, title: str, xlabel: str = "", ylabel: str = "") -> None:
    ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=12)
    ax.set_xlabel(xlabel, color=TEXT_SECONDARY, fontsize=9)
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY, fontsize=9)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.set_axisbelow(True)


def plot_mean_distance(summary: dict[str, Any], out: Path) -> Path:
    methods = summary["methods"]
    labels = [methods[m]["label"] for m in METHODS]
    values = [methods[m]["mean_distance_m"] for m in METHODS]
    naive = methods["naive"]["mean_distance_m"]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    bars = ax.barh(labels, values, color=[METHOD_COLORS[m] for m in METHODS], height=0.55)
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    for bar, value, m in zip(bars, values, METHODS, strict=True):
        note = "" if m == "naive" else f"  (−{100 * (1 - value / naive):.0f} % vs naïf)"
        ax.text(
            bar.get_width() + max(values) * 0.01,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.0f} m{note}",
            va="center",
            fontsize=9,
            color=TEXT_PRIMARY,
        )
    ax.set_xlim(0, max(values) * 1.35)
    _style(
        ax,
        f"Distance moyenne par commande ({summary['orders']} commandes simulées)",
        xlabel="mètres parcourus",
    )
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def spread_labels(values: dict[str, float], min_gap: float) -> dict[str, float]:
    """Move end-of-line label positions apart so that they never overlap."""
    ordered = sorted(values.items(), key=lambda kv: kv[1])
    placed: dict[str, float] = {}
    previous: float | None = None
    for key, value in ordered:
        y = value if previous is None else max(value, previous + min_gap)
        placed[key] = y
        previous = y
    return placed


def plot_by_size(summary: dict[str, Any], out: Path) -> Path:
    rows = summary["by_size"]
    fig, ax = plt.subplots(figsize=(8, 4))
    if not rows:
        ax.text(0.5, 0.5, "Aucune commande", ha="center", va="center", color=TEXT_SECONDARY)
        fig.savefig(out, dpi=150)
        plt.close(fig)
        return out
    bins = [r["bin"] for r in rows]
    ends: dict[str, float] = {m: float(rows[-1]["mean_distance_m"][m]) for m in METHODS}
    top = max(max(r["mean_distance_m"].values()) for r in rows)
    label_y = spread_labels(ends, min_gap=top * 0.06)
    for m in METHODS:
        ys = [r["mean_distance_m"][m] for r in rows]
        ax.plot(bins, ys, color=METHOD_COLORS[m], linewidth=2, marker="o", markersize=6)
        ax.annotate(
            summary["methods"][m]["label"].split(" (")[0],
            (len(bins) - 1, ys[-1]),
            xytext=(len(bins) - 1 + 0.12, label_y[m]),
            textcoords="data",
            va="center",
            fontsize=9,
            color=TEXT_PRIMARY,
        )
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_xlim(-0.3, len(bins) - 0.3 + 0.9)
    ax.set_ylim(0, None)
    ax.legend(
        [summary["methods"][m]["label"] for m in METHODS],
        frameon=False,
        fontsize=8,
        loc="upper left",
    )
    _style(
        ax,
        "Distance moyenne selon la taille de la commande",
        xlabel="lignes par commande",
        ylabel="mètres",
    )
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_compute_time(summary: dict[str, Any], out: Path) -> Path:
    methods = summary["methods"]
    labels = [methods[m]["label"] for m in METHODS]
    values = [max(methods[m]["mean_time_ms"], 1e-3) for m in METHODS]
    fig, ax = plt.subplots(figsize=(8, 3.2))
    bars = ax.barh(labels, values, color=[METHOD_COLORS[m] for m in METHODS], height=0.55)
    ax.invert_yaxis()
    ax.set_xscale("log")
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    for bar, value in zip(bars, values, strict=True):
        ax.text(
            bar.get_width() * 1.15,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.2f} ms",
            va="center",
            fontsize=9,
            color=TEXT_PRIMARY,
        )
    ax.set_xlim(min(values) / 3, max(values) * 20)
    _style(ax, "Temps de calcul moyen par commande (échelle log)", xlabel="millisecondes")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def write_charts(summary: dict[str, Any], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return [
        plot_mean_distance(summary, out_dir / "benchmark_distance.png"),
        plot_by_size(summary, out_dir / "benchmark_by_size.png"),
        plot_compute_time(summary, out_dir / "benchmark_time.png"),
    ]
