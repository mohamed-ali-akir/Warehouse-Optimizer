"""Forecasting models sharing one interface: ``fit(history)`` then ``predict(horizon)``.

- ``history`` is a long frame (see :mod:`warehouse_optimizer.forecast.data`) with at
  least ``date``, ``series_id`` and ``y``; all series must end on the same day.
- ``predict(horizon, future=None)`` returns one row per series and per day for the
  ``horizon`` days that follow the last observed day, with columns ``date``,
  ``series_id`` and ``y_pred`` (always >= 0). ``future`` optionally gives the
  calendar columns of those days (holidays, promotions, events: known in
  advance); any ``y`` column in it is dropped before use.

Models
------
``naive_last_week``
    Seasonal naive: each future day repeats the value observed on the same
    weekday of the last observed week (valid for any horizon).
``seasonal_mean``
    Mean of the same weekday over the last ``weeks`` weeks.
``lightgbm``
    One global gradient-boosting model for all series. Features: calendar
    (weekday, month, day of month, ISO week, day of year, open/holiday/promo
    flags, event) and past values whose lag is at least the maximum horizon
    (``min_lag = 7 × ceil(max_horizon / 7)``), so a forecast never relies on a
    value observed after the cutoff. The target is divided by the series level
    (mean of the 28 days ending ``min_lag`` days earlier) so a single model fits
    series of different sizes and follows their trend.
"""

import math
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Self, cast

import lightgbm as lgb
import numpy as np
import numpy.typing as npt
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from warehouse_optimizer.forecast.data import CALENDAR_COLUMNS

MODEL_NAMES: tuple[str, ...] = ("naive_last_week", "seasonal_mean", "lightgbm")
PREDICTION_COLUMNS: tuple[str, ...] = ("date", "series_id", "y_pred")


def _check_history(history: pd.DataFrame) -> pd.DataFrame:
    missing = {"date", "series_id", "y"} - set(history.columns)
    if missing:
        raise ValueError(f"history is missing columns: {sorted(missing)}")
    if history.empty:
        raise ValueError("history is empty")
    if history["y"].isna().any():
        raise ValueError("history contains missing values in y")
    last_dates = history.groupby("series_id")["date"].max()
    if last_dates.nunique() != 1:
        raise ValueError("all series must end on the same date")
    return history.sort_values(["series_id", "date"]).reset_index(drop=True)


class Forecaster(ABC):
    """Common interface of every model."""

    name: str = "base"

    def __init__(self) -> None:
        self._last_date: pd.Timestamp | None = None
        self._series_ids: list[str] = []

    @property
    def is_fitted(self) -> bool:
        """True once :meth:`fit` has been called."""
        return self._last_date is not None

    def fit(self, history: pd.DataFrame) -> Self:
        """Learn from ``history`` (all rows must be before the cutoff)."""
        clean = _check_history(history)
        self._last_date = pd.Timestamp(clean["date"].max())
        self._series_ids = sorted(clean["series_id"].unique().tolist())
        self._fit(clean)
        return self

    def future_dates(self, horizon: int) -> pd.DatetimeIndex:
        """The ``horizon`` days following the last observed day."""
        if self._last_date is None:
            raise RuntimeError("call fit() before predict()")
        if horizon < 1:
            raise ValueError("horizon must be >= 1")
        return pd.date_range(self._last_date + pd.Timedelta(days=1), periods=horizon, freq="D")

    def _future_grid(self, horizon: int, future: pd.DataFrame | None) -> pd.DataFrame:
        dates = self.future_dates(horizon)
        grid = pd.DataFrame(
            {
                "date": np.tile(dates.to_numpy(), len(self._series_ids)),
                "series_id": np.repeat(self._series_ids, len(dates)),
            }
        )
        if future is None:
            return grid
        known = future.drop(columns=["y"], errors="ignore")
        merged = grid.merge(known, on=["date", "series_id"], how="left")
        if len(merged) != len(grid):
            raise ValueError("future must have at most one row per (date, series_id)")
        return merged

    def predict(self, horizon: int, future: pd.DataFrame | None = None) -> pd.DataFrame:
        """Forecast the ``horizon`` days after the last observed day."""
        grid = self._future_grid(horizon, future)
        values = np.clip(self._predict(grid), 0.0, None)
        if "is_open" in grid:
            # A closed day (Sunday, public holiday) is known in advance: nothing to pick.
            values = np.where(grid["is_open"].fillna(1).to_numpy() == 0, 0.0, values)
        out = grid.loc[:, ["date", "series_id"]].copy()
        out["y_pred"] = values
        return out

    @abstractmethod
    def _fit(self, history: pd.DataFrame) -> None: ...

    @abstractmethod
    def _predict(self, grid: pd.DataFrame) -> npt.NDArray[np.float64]: ...


class _WeekdayProfileForecaster(Forecaster):
    """Base of the two seasonal baselines: one value per (series, weekday)."""

    def __init__(self) -> None:
        super().__init__()
        self._profile: dict[tuple[str, int], float] = {}

    @abstractmethod
    def _aggregate(self, values: pd.Series) -> float: ...

    def _fit(self, history: pd.DataFrame) -> None:
        keyed = history.assign(weekday=history["date"].dt.day_of_week)
        self._profile = {}
        for sid, wd in keyed[["series_id", "weekday"]].drop_duplicates().itertuples(index=False):
            mask = (keyed["series_id"] == sid) & (keyed["weekday"] == wd)
            self._profile[(str(sid), int(wd))] = self._aggregate(keyed.loc[mask, "y"])
        if len({wd for _, wd in self._profile}) < 7:
            raise ValueError("history must contain at least one full week")

    def _predict(self, grid: pd.DataFrame) -> npt.NDArray[np.float64]:
        keys = zip(grid["series_id"], grid["date"].dt.day_of_week, strict=True)
        return np.array([self._profile[(str(s), int(w))] for s, w in keys], dtype=np.float64)


class NaiveLastWeek(_WeekdayProfileForecaster):
    """Repeat the last observed week (seasonal naive, period 7)."""

    name = "naive_last_week"

    def _aggregate(self, values: pd.Series) -> float:
        return float(values.iloc[-1])


class SeasonalMean(_WeekdayProfileForecaster):
    """Mean of the same weekday over the last ``weeks`` weeks."""

    name = "seasonal_mean"

    def __init__(self, weeks: int = 4) -> None:
        if weeks < 1:
            raise ValueError("weeks must be >= 1")
        super().__init__()
        self.weeks = weeks

    def _aggregate(self, values: pd.Series) -> float:
        return float(values.iloc[-self.weeks :].mean())


class LightGBMParams(BaseModel):
    """Hyper-parameters of the global LightGBM model (deterministic by default)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    n_estimators: int = Field(default=400, ge=1)
    learning_rate: float = Field(default=0.05, gt=0)
    num_leaves: int = Field(default=31, ge=2)
    min_child_samples: int = Field(default=20, ge=1)
    feature_fraction: float = Field(default=0.9, gt=0, le=1)
    seed: int = 42
    num_threads: int = Field(default=1, ge=1)


_LEVEL_WINDOW = 28
_LAG_WEEKS = 4  # same weekday at min_lag, min_lag + 7, …, min_lag + 21
_CATEGORICAL = ("series_code", "event_code")


class LightGBMForecaster(Forecaster):
    """Global LightGBM model with calendar features and leak-free lags."""

    name = "lightgbm"

    def __init__(self, max_horizon: int = 14, params: LightGBMParams | None = None) -> None:
        if max_horizon < 1:
            raise ValueError("max_horizon must be >= 1")
        super().__init__()
        self.max_horizon = max_horizon
        self.min_lag = 7 * math.ceil(max_horizon / 7)
        self.params = params or LightGBMParams()
        self._booster: lgb.Booster | None = None
        self._history: pd.DataFrame | None = None
        self._events: list[str] = []
        self.feature_names: list[str] = []

    # -- features ---------------------------------------------------------
    def _features(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Feature matrix; lag features only look ``min_lag`` days or more back."""
        dates = frame["date"].dt
        feats = pd.DataFrame(index=frame.index)
        # Integer codes; -1 (unknown series or event) is read as "missing" by LightGBM.
        series_codes = {sid: i for i, sid in enumerate(self._series_ids)}
        feats["series_code"] = frame["series_id"].map(series_codes).fillna(-1).astype(np.int64)
        feats["dayofweek"] = dates.day_of_week
        feats["month"] = dates.month
        feats["day"] = dates.day
        feats["weekofyear"] = dates.isocalendar().week.astype(np.int64).to_numpy()
        feats["dayofyear"] = dates.day_of_year
        for col in ("is_open", "is_holiday", "is_promo"):
            feats[col] = frame[col].astype(np.float64) if col in frame else 0.0
        event = frame["event"] if "event" in frame else pd.Series("", index=frame.index)
        event_codes = {name: i for i, name in enumerate(self._events)}
        feats["event_code"] = (
            event.fillna("").astype(str).map(event_codes).fillna(-1).astype(np.int64)
        )

        grouped = frame.groupby("series_id")["y"]
        level = grouped.transform(
            lambda s: s.shift(self.min_lag).rolling(_LEVEL_WINDOW, min_periods=_LEVEL_WINDOW).mean()
        )
        feats["level"] = level
        safe_level = level.where(level > 0)
        lags = []
        for k in range(_LAG_WEEKS):
            lag = grouped.shift(self.min_lag + 7 * k)
            feats[f"lag_{self.min_lag + 7 * k}_ratio"] = lag / safe_level
            lags.append(lag)
        feats["same_weekday_mean_ratio"] = pd.concat(lags, axis=1).mean(axis=1) / safe_level
        return feats

    def _fit(self, history: pd.DataFrame) -> None:
        self._history = history.copy()
        events: list[str] = (
            history["event"].fillna("").astype(str).tolist() if "event" in history else []
        )
        self._events = sorted({e for e in events if e})
        feats = self._features(history)
        target = history["y"] / feats["level"].where(feats["level"] > 0)
        usable = target.notna() & feats.notna().all(axis=1)
        if usable.sum() < 50:
            msg = (
                "not enough history for LightGBM: at least 50 usable rows are needed "
                f"(> {self.min_lag + _LEVEL_WINDOW + 7 * _LAG_WEEKS} days per series)"
            )
            raise ValueError(msg)
        features = feats.drop(columns=["level"])
        self.feature_names = list(features.columns)
        train_set = lgb.Dataset(
            features[usable],
            label=target[usable],
            categorical_feature=list(_CATEGORICAL),
            free_raw_data=False,
        )
        p = self.params
        lgb_params: dict[str, object] = {
            "objective": "regression",
            "learning_rate": p.learning_rate,
            "num_leaves": p.num_leaves,
            "min_child_samples": p.min_child_samples,
            "feature_fraction": p.feature_fraction,
            "seed": p.seed,
            "num_threads": p.num_threads,
            "deterministic": True,
            "force_col_wise": True,
            "verbosity": -1,
        }
        self._booster = lgb.train(lgb_params, train_set, num_boost_round=p.n_estimators)

    def predict(self, horizon: int, future: pd.DataFrame | None = None) -> pd.DataFrame:
        """Forecast; ``horizon`` may not exceed ``max_horizon`` (no leakage)."""
        if horizon > self.max_horizon:
            msg = f"horizon {horizon} > max_horizon {self.max_horizon}: refit with a larger one"
            raise ValueError(msg)
        return super().predict(horizon, future)

    def _predict(self, grid: pd.DataFrame) -> npt.NDArray[np.float64]:
        if self._booster is None or self._history is None:
            raise RuntimeError("call fit() before predict()")
        future = grid.copy()
        future["y"] = np.nan
        for col in CALENDAR_COLUMNS:
            if col not in future:
                future[col] = "" if col == "event" else (1 if col == "is_open" else 0)
        future = future.fillna({"is_open": 1, "is_holiday": 0, "is_promo": 0.0, "event": ""})
        # Concatenate so that shifts reach back into the history; y of future rows is NaN.
        history = self._history.loc[:, [c for c in future.columns if c in self._history]]
        combined = pd.concat([history, future], ignore_index=True)
        combined = combined.sort_values(["series_id", "date"], kind="stable")
        feats = self._features(combined)
        is_future = combined["y"].isna()
        future_feats = feats[is_future]
        future_rows = combined[is_future]
        raw = self._booster.predict(future_feats.drop(columns=["level"]))
        ratio = np.asarray(raw, dtype=np.float64)
        level = future_feats["level"]
        missing = future_rows.loc[level.isna().to_numpy() | (level <= 0).to_numpy(), "series_id"]
        if not missing.empty:
            ids = ", ".join(sorted({str(x) for x in missing}))
            msg = f"not enough recent history to forecast series: {ids}"
            raise ValueError(msg)
        values = ratio * level.to_numpy(dtype=np.float64)
        values = np.where(future_rows["is_open"].to_numpy() == 0, 0.0, values)
        # Back to the order of the grid.
        ordered = pd.Series(values, index=future_rows.index)
        key = pd.MultiIndex.from_frame(future_rows.loc[:, ["series_id", "date"]])
        lookup = pd.Series(ordered.to_numpy(), index=key)
        wanted = pd.MultiIndex.from_frame(grid.loc[:, ["series_id", "date"]])
        return cast("npt.NDArray[np.float64]", lookup.reindex(wanted).to_numpy(dtype=np.float64))


type ModelFactory = Callable[[], Forecaster]


def make_model(
    name: str,
    *,
    horizon: int = 14,
    seasonal_mean_weeks: int = 4,
    lightgbm_params: LightGBMParams | None = None,
) -> Forecaster:
    """Build an unfitted model from its name (see :data:`MODEL_NAMES`)."""
    if name == "naive_last_week":
        return NaiveLastWeek()
    if name == "seasonal_mean":
        return SeasonalMean(weeks=seasonal_mean_weeks)
    if name == "lightgbm":
        return LightGBMForecaster(max_horizon=horizon, params=lightgbm_params)
    raise ValueError(f"unknown model: {name!r} (expected one of {', '.join(MODEL_NAMES)})")
