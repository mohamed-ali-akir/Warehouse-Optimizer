"""Rolling-origin backtest (time-series cross-validation).

For each cutoff ``c`` (first forecast day):

- the model is trained on rows with ``date < c`` only;
- it forecasts the ``horizon`` days ``c, c + 1, …, c + horizon - 1``;
- the forecast is compared with the actual values of those days.

Cutoffs are spaced by ``step`` days (default: ``horizon``) and the last one is
placed so that its test window ends on the last observed day. A random K-fold
split would let the model learn from the future (e.g. train on December to
predict November) and give over-optimistic scores; this procedure reproduces
what happens in production.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from warehouse_optimizer.forecast.data import CALENDAR_COLUMNS
from warehouse_optimizer.forecast.metrics import compute_metrics
from warehouse_optimizer.forecast.models import ModelFactory

PREDICTION_FRAME_COLUMNS: tuple[str, ...] = (
    "model",
    "fold",
    "cutoff",
    "date",
    "series_id",
    "y",
    "y_pred",
)


def make_cutoffs(
    dates: pd.Series | pd.DatetimeIndex,
    horizon: int,
    n_folds: int,
    step: int | None = None,
    min_train_days: int = 28,
) -> list[pd.Timestamp]:
    """Return ``n_folds`` increasing cutoffs (first forecast day of each fold).

    Raises:
        ValueError: if the parameters are invalid or the history is too short.
    """
    if horizon < 1 or n_folds < 1:
        raise ValueError("horizon and n_folds must be >= 1")
    step_days = horizon if step is None else step
    if step_days < 1:
        raise ValueError("step must be >= 1")
    first = pd.Timestamp(dates.min())
    last = pd.Timestamp(dates.max())
    last_cutoff = last - pd.Timedelta(days=horizon - 1)
    cutoffs = [last_cutoff - pd.Timedelta(days=step_days * k) for k in reversed(range(n_folds))]
    train_days = (cutoffs[0] - first).days
    if train_days < min_train_days:
        msg = (
            f"history too short: the first fold has {train_days} training days, "
            f"{min_train_days} required (reduce n_folds or horizon)"
        )
        raise ValueError(msg)
    return cutoffs


def split_at_cutoff(
    data: pd.DataFrame, cutoff: pd.Timestamp, horizon: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split into (train: ``date < cutoff``, test: the ``horizon`` days from ``cutoff``)."""
    end = cutoff + pd.Timedelta(days=horizon)
    train = data[data["date"] < cutoff]
    test = data[(data["date"] >= cutoff) & (data["date"] < end)]
    return train.reset_index(drop=True), test.reset_index(drop=True)


@dataclass(frozen=True)
class BacktestResult:
    """Every forecast of a backtest, one row per (model, fold, series, day)."""

    horizon: int
    cutoffs: list[pd.Timestamp]
    predictions: pd.DataFrame

    @property
    def model_names(self) -> list[str]:
        """Models in the order they were evaluated."""
        return list(dict.fromkeys(self.predictions["model"]))

    def metrics(self) -> dict[str, dict[str, float]]:
        """Metrics per model over all folds and series."""
        return {
            name: compute_metrics(group["y"].to_numpy(), group["y_pred"].to_numpy())
            for name, group in self._by_model()
        }

    def metrics_by_series(self) -> dict[str, dict[str, dict[str, float]]]:
        """Metrics per model, then per series."""
        return {
            name: {
                str(sid): compute_metrics(g["y"].to_numpy(), g["y_pred"].to_numpy())
                for sid, g in group.groupby("series_id", sort=True)
            }
            for name, group in self._by_model()
        }

    def metrics_by_fold(self) -> dict[str, list[dict[str, float | str]]]:
        """Metrics per model, then per fold (with the cutoff date)."""
        out: dict[str, list[dict[str, float | str]]] = {}
        for name, group in self._by_model():
            rows: list[dict[str, float | str]] = []
            for cutoff in sorted(group["cutoff"].unique()):
                g = group[group["cutoff"] == cutoff]
                row: dict[str, float | str] = {"cutoff": pd.Timestamp(cutoff).date().isoformat()}
                row.update(compute_metrics(g["y"].to_numpy(), g["y_pred"].to_numpy()))
                rows.append(row)
            out[name] = rows
        return out

    def _by_model(self) -> list[tuple[str, pd.DataFrame]]:
        return [(n, self.predictions[self.predictions["model"] == n]) for n in self.model_names]


def backtest(
    data: pd.DataFrame,
    models: Mapping[str, ModelFactory],
    horizon: int,
    n_folds: int,
    *,
    step: int | None = None,
    min_train_days: int = 28,
) -> BacktestResult:
    """Run a rolling-origin backtest of several models on the same folds.

    ``models`` maps a display name to a factory returning a *new* unfitted model,
    so that nothing learnt on one fold is reused on the next.
    """
    if not models:
        raise ValueError("at least one model is required")
    cutoffs = make_cutoffs(data["date"], horizon, n_folds, step, min_train_days)
    calendar_cols = ["date", "series_id", *[c for c in CALENDAR_COLUMNS if c in data]]
    frames: list[pd.DataFrame] = []
    for fold, cutoff in enumerate(cutoffs):
        train, test = split_at_cutoff(data, cutoff, horizon)
        # Only calendar columns (known in advance) are passed for the test days.
        future = test.loc[:, calendar_cols]
        actual = test.loc[:, ["date", "series_id", "y"]]
        for name, factory in models.items():
            model = factory().fit(train)
            pred = model.predict(horizon, future=future)
            merged = pred.merge(actual, on=["date", "series_id"], how="inner")
            merged["model"] = name
            merged["fold"] = fold
            merged["cutoff"] = cutoff
            frames.append(merged)
    predictions = pd.concat(frames, ignore_index=True).loc[:, list(PREDICTION_FRAME_COLUMNS)]
    predictions["y"] = predictions["y"].astype(np.float64)
    return BacktestResult(horizon=horizon, cutoffs=cutoffs, predictions=predictions)
