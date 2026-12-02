"""Forecast error metrics: MAE, RMSE, MAPE (zero-robust) and WAPE.

All functions take two array-likes of the same length (actual values first,
then predictions) and return a Python ``float``.

Conventions
-----------
- ``mae``  = mean(|y - ŷ|), in the unit of the series (order lines per day).
- ``rmse`` = sqrt(mean((y - ŷ)²)), same unit, penalises large errors more.
- ``mape`` = 100 × mean(|y - ŷ| / |y|) **computed only on days where y != 0**.
  Days with a zero actual (closed warehouse, Sundays, public holidays) are
  ignored because the ratio is undefined there. If every actual is zero the
  result is ``nan``. Expressed in percent.
- ``wape`` = 100 × sum(|y - ŷ|) / sum(|y|), in percent. It is the MAE divided
  by the mean volume, robust to zeros, and weights busy days more. ``nan`` if
  the sum of actuals is zero.
"""

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

type ArrayLike = Sequence[float] | npt.NDArray[np.floating] | npt.NDArray[np.integer]

METRIC_NAMES: tuple[str, ...] = ("mae", "rmse", "mape", "wape")


def _as_arrays(
    y_true: ArrayLike, y_pred: ArrayLike
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    actual = np.asarray(y_true, dtype=np.float64).ravel()
    predicted = np.asarray(y_pred, dtype=np.float64).ravel()
    if actual.shape != predicted.shape:
        msg = f"y_true and y_pred must have the same length ({actual.size} != {predicted.size})"
        raise ValueError(msg)
    if actual.size == 0:
        raise ValueError("metrics need at least one value")
    if not (np.isfinite(actual).all() and np.isfinite(predicted).all()):
        raise ValueError("metrics need finite values (no NaN or inf)")
    return actual, predicted


def mae(y_true: ArrayLike, y_pred: ArrayLike) -> float:
    """Mean absolute error."""
    actual, predicted = _as_arrays(y_true, y_pred)
    return float(np.mean(np.abs(actual - predicted)))


def rmse(y_true: ArrayLike, y_pred: ArrayLike) -> float:
    """Root mean squared error."""
    actual, predicted = _as_arrays(y_true, y_pred)
    return float(np.sqrt(np.mean((actual - predicted) ** 2)))


def mape(y_true: ArrayLike, y_pred: ArrayLike) -> float:
    """Mean absolute percentage error in percent, ignoring days where the actual is 0."""
    actual, predicted = _as_arrays(y_true, y_pred)
    nonzero = actual != 0
    if not nonzero.any():
        return float("nan")
    ratios = np.abs(actual[nonzero] - predicted[nonzero]) / np.abs(actual[nonzero])
    return float(100.0 * np.mean(ratios))


def wape(y_true: ArrayLike, y_pred: ArrayLike) -> float:
    """Weighted absolute percentage error in percent: sum(|error|) / sum(|actual|)."""
    actual, predicted = _as_arrays(y_true, y_pred)
    total = float(np.sum(np.abs(actual)))
    if total == 0:
        return float("nan")
    return float(100.0 * np.sum(np.abs(actual - predicted)) / total)


def compute_metrics(y_true: ArrayLike, y_pred: ArrayLike) -> dict[str, float]:
    """Return every metric of :data:`METRIC_NAMES` in a dict."""
    return {
        "mae": mae(y_true, y_pred),
        "rmse": rmse(y_true, y_pred),
        "mape": mape(y_true, y_pred),
        "wape": wape(y_true, y_pred),
    }
