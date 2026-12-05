"""Evaluation report of the forecast models: JSON summary and PNG chart.

``results/forecast_metrics.json`` schema (read by the API)::

    {
      "generated_at": "2026-01-01T12:00:00+00:00",   # UTC, ISO 8601
      "source": "online_retail" | "synthetic" | "m5",
      "params": {
        "horizon_days": 14, "folds": 12, "step_days": 14, "min_train_days": 365,
        "seasonal_mean_weeks": 4, "lightgbm": {...}, "synthetic": {...} | null,
        "m5_level": "store" | null
      },
      "data": {"series": [...], "start": "YYYY-MM-DD", "end": "YYYY-MM-DD",
               "n_days": int, "n_rows": int},
      "cutoffs": ["YYYY-MM-DD", ...],                 # first forecast day of each fold
      "metric_definitions": {"mae": "...", "rmse": "...", "mape": "...", "wape": "..."},
      "models": {
        "<model>": {
          "overall":    {"mae": float, "rmse": float, "mape": float|null, "wape": float|null},
          "per_series": {"<series_id>": {same keys}},
          "per_fold":   [{"cutoff": "YYYY-MM-DD", same keys}, ...]
        }, ...
      },
      "best_model": "<model with the lowest overall MAE>",
      "mae_gain_vs_naive_pct": {"<model>": float}     # (1 - MAE / MAE_naive) × 100
    }

MAPE and WAPE are in percent; ``null`` replaces an undefined value (NaN).
"""

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from warehouse_optimizer.forecast.config import ForecastConfig
from warehouse_optimizer.forecast.validation import BacktestResult

METRIC_DEFINITIONS: dict[str, str] = {
    "mae": "Erreur absolue moyenne, en lignes par jour.",
    "rmse": "Racine de l'erreur quadratique moyenne (pénalise les gros écarts).",
    "mape": "Erreur absolue moyenne en pourcentage du réel, jours à 0 ignorés (fermetures).",
    "wape": "Somme des erreurs absolues / somme des volumes réels, en pourcentage.",
}

MODEL_LABELS: dict[str, str] = {
    "naive_last_week": "Naïf (semaine précédente)",
    "seasonal_mean": "Moyenne saisonnière",
    "lightgbm": "LightGBM",
}
NAIVE_MODEL = "naive_last_week"

# Reference categorical palette (light mode): first three slots validate all-pairs.
_SERIES_COLORS = ("#257de0", "#f47230", "#00b894")
_ACTUAL_COLOR = "#191919"
_TEXT_SECONDARY = "#666666"
_GRID_COLOR = "#e5e5e5"


def _clean(value: float) -> float | None:
    return None if math.isnan(value) else round(value, 4)


def _clean_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    return {k: _clean(v) if isinstance(v, float) else v for k, v in metrics.items()}


def build_report(
    result: BacktestResult,
    history: pd.DataFrame,
    config: ForecastConfig,
    source: str,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Assemble the JSON-serialisable report described in the module docstring."""
    overall = result.metrics()
    by_series = result.metrics_by_series()
    by_fold = result.metrics_by_fold()
    models = {
        name: {
            "overall": _clean_metrics(overall[name]),
            "per_series": {sid: _clean_metrics(m) for sid, m in by_series[name].items()},
            "per_fold": [_clean_metrics(row) for row in by_fold[name]],
        }
        for name in result.model_names
    }
    best = min(overall, key=lambda name: overall[name]["mae"])
    gains: dict[str, float] = {}
    if NAIVE_MODEL in overall and overall[NAIVE_MODEL]["mae"] > 0:
        naive_mae = overall[NAIVE_MODEL]["mae"]
        gains = {n: round(100.0 * (1 - m["mae"] / naive_mae), 2) for n, m in overall.items()}
    bt = config.backtest
    start = pd.Timestamp(history["date"].min())
    end = pd.Timestamp(history["date"].max())
    return {
        "generated_at": (generated_at or datetime.now(UTC)).isoformat(timespec="seconds"),
        "source": source,
        "params": {
            "horizon_days": result.horizon,
            "folds": len(result.cutoffs),
            "step_days": bt.step_days or result.horizon,
            "min_train_days": bt.min_train_days,
            "seasonal_mean_weeks": config.models.seasonal_mean_weeks,
            "lightgbm": config.models.lightgbm.model_dump(),
            "synthetic": config.synthetic.model_dump(mode="json")
            if source == "synthetic"
            else None,
            "m5_level": config.m5.level if source == "m5" else None,
        },
        "data": {
            "series": sorted(history["series_id"].unique().tolist()),
            "start": start.date().isoformat(),
            "end": end.date().isoformat(),
            "n_days": (end - start).days + 1,
            "n_rows": len(history),
        },
        "cutoffs": [c.date().isoformat() for c in result.cutoffs],
        "metric_definitions": METRIC_DEFINITIONS,
        "models": models,
        "best_model": best,
        "mae_gain_vs_naive_pct": gains,
    }


def format_table(report: dict[str, Any]) -> str:
    """Plain-text table of the overall metrics (French headers)."""
    header = f"{'Modèle':<28}{'MAE':>10}{'RMSE':>10}{'MAPE %':>10}{'WAPE %':>10}"
    lines = [header, "-" * len(header)]
    for name, block in report["models"].items():
        m = block["overall"]
        cells = ["n/d" if m[k] is None else f"{m[k]:.1f}" for k in ("mae", "rmse", "mape", "wape")]
        label = MODEL_LABELS.get(name, name)
        lines.append(f"{label:<28}" + "".join(f"{c:>10}" for c in cells))
    return "\n".join(lines)


def plot_backtest(
    result: BacktestResult,
    history: pd.DataFrame,
    path: Path,
    context_days: int = 28,
) -> Path:
    """Draw actual vs forecasts on the last fold (one panel per series) and MAE per model."""
    preds = result.predictions
    last_cutoff = result.cutoffs[-1]
    last = preds[preds["cutoff"] == last_cutoff]
    series = sorted(last["series_id"].unique().tolist())
    models = result.model_names
    colors = {m: _SERIES_COLORS[i % len(_SERIES_COLORS)] for i, m in enumerate(models)}
    n_cols = 2
    n_rows = math.ceil(len(series) / n_cols) + 1
    fig = plt.figure(figsize=(12, 3.2 * n_rows), dpi=100)
    grid = fig.add_gridspec(n_rows, n_cols)
    fig.suptitle(
        f"Prévision des lignes à préparer : réel vs prévisions (coupure du {last_cutoff.date()})",
        fontsize=13,
        y=0.99,
    )
    fig.subplots_adjust(left=0.16, right=0.97, top=0.9, bottom=0.07, hspace=0.6, wspace=0.2)
    start = last_cutoff - pd.Timedelta(days=context_days)
    end = last_cutoff + pd.Timedelta(days=result.horizon)

    for i, sid in enumerate(series):
        ax = fig.add_subplot(grid[i // n_cols, i % n_cols])
        obs = history[
            (history["series_id"] == sid) & (history["date"] >= start) & (history["date"] < end)
        ]
        ax.plot(obs["date"], obs["y"], color=_ACTUAL_COLOR, linewidth=2, label="Réel")
        for m in models:
            p = last[(last["model"] == m) & (last["series_id"] == sid)]
            ax.plot(
                p["date"], p["y_pred"], color=colors[m], linewidth=2, label=MODEL_LABELS.get(m, m)
            )
        ax.axvline(
            last_cutoff.to_pydatetime(),  # type: ignore[arg-type]  # matplotlib converts dates
            color=_TEXT_SECONDARY,
            linewidth=1,
            linestyle="--",
        )
        ax.set_title(sid, loc="left", fontsize=11)
        ax.set_ylabel("lignes / jour", color=_TEXT_SECONDARY)
        ax.grid(axis="y", color=_GRID_COLOR, linewidth=0.8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="x", labelrotation=30, labelsize=8)
        if i == 0:
            handles, legend_labels = ax.get_legend_handles_labels()
            fig.legend(
                handles,
                legend_labels,
                loc="upper center",
                bbox_to_anchor=(0.5, 0.96),
                ncols=len(handles),
                frameon=False,
                fontsize=10,
            )

    ax_bar = fig.add_subplot(grid[n_rows - 1, :])
    maes = result.metrics()
    labels = [MODEL_LABELS.get(m, m) for m in models]
    values = [maes[m]["mae"] for m in models]
    bars = ax_bar.barh(labels, values, color=[colors[m] for m in models], height=0.55)
    for bar, value in zip(bars, values, strict=True):
        ax_bar.text(
            bar.get_width(),
            bar.get_y() + bar.get_height() / 2,
            f"  {value:.0f}",
            va="center",
            fontsize=10,
        )
    ax_bar.invert_yaxis()
    ax_bar.set_xlabel(
        f"MAE (lignes / jour) sur {len(result.cutoffs)} coupures de {result.horizon} jours",
        color=_TEXT_SECONDARY,
    )
    ax_bar.set_title("Erreur moyenne par modèle (plus bas = meilleur)", loc="left", fontsize=11)
    ax_bar.spines[["top", "right"]].set_visible(False)
    ax_bar.grid(axis="x", color=_GRID_COLOR, linewidth=0.8)
    ax_bar.set_axisbelow(True)

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path
