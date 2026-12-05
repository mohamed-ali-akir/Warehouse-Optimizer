"""Forecast service: the single entry point used by the API (and the front end).

Interface
---------
``list_series(source="online_retail") -> list[str]``
    Sorted names of the available series (online_retail: ``international``,
    ``united_kingdom``; synthetic: ``electronics``, ``fashion``, ``home``,
    ``toys``; M5: one per store, e.g. ``CA_1``).

``list_models() -> list[str]``
    ``["naive_last_week", "seasonal_mean", "lightgbm"]``.

``run_forecast(series_id, horizon_days=14, model_name="lightgbm", *,
staffing_params=None, source="online_retail", history_days=56,
with_backtest=True) -> ForecastResult``
    Fits the model on the whole history (all series, global model), forecasts
    the ``horizon_days`` days after the last observed day for ``series_id``,
    converts the forecast into pickers per day and, if ``with_backtest``,
    attaches the error of that model on that series measured by a short
    rolling-origin backtest (:data:`SERVICE_BACKTEST_FOLDS` folds of
    ``horizon_days`` days).

``ForecastResult`` (Pydantic model, JSON-serialisable with ``model_dump(mode="json")``)
    ``source``, ``series_id``, ``model_name``, ``horizon_days``,
    ``history`` (recent observed days: list of ``{date, value}``),
    ``forecast`` (list of ``{date, value, is_open, pickers}``),
    ``staffing`` (parameters used), ``backtest`` (``None`` or
    ``{folds, horizon_days, mae, rmse, mape, wape}``; a percentage metric is
    ``None`` when undefined, e.g. only zero actuals).

Errors (to map to HTTP codes)
    ``ValueError`` invalid argument (unknown model or source, horizon outside
    1-:data:`MAX_HORIZON_DAYS`, ``history_days`` < 1) → 422;
    :class:`UnknownSeriesError` (a ``LookupError``) → 404;
    ``FileNotFoundError`` M5 requested but not downloaded → 503 or 404.

Performance
    Datasets, fitted models and backtests are cached in memory (keyed by source,
    model and horizon), so only the first call for a given combination pays the
    training cost (well under 2 s on the default data); later calls for any
    series reuse the global model. :func:`clear_cache` empties the caches.
    The service uses the default configuration of
    :class:`~warehouse_optimizer.forecast.config.ForecastConfig`.
"""

import math
from datetime import date
from functools import lru_cache, partial
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict

from warehouse_optimizer.forecast.config import ForecastConfig, default_config
from warehouse_optimizer.forecast.data import Dataset, future_frame, load_dataset
from warehouse_optimizer.forecast.models import MODEL_NAMES, Forecaster, make_model
from warehouse_optimizer.forecast.staffing import StaffingParams, staffing_plan
from warehouse_optimizer.forecast.validation import backtest

MAX_HORIZON_DAYS = 60
SERVICE_BACKTEST_FOLDS = 3
SOURCES: tuple[str, ...] = ("online_retail", "synthetic", "m5")

type SourceName = Literal["online_retail", "synthetic", "m5"]


class UnknownSeriesError(LookupError):
    """The requested series does not exist in the source."""


class HistoryPoint(BaseModel):
    """One observed day."""

    model_config = ConfigDict(frozen=True)

    date: date
    value: float


class ForecastPoint(BaseModel):
    """One forecast day with the resulting staffing."""

    model_config = ConfigDict(frozen=True)

    date: date
    value: float
    is_open: bool
    pickers: int


class BacktestMetrics(BaseModel):
    """Error of the model on this series in a short rolling-origin backtest."""

    model_config = ConfigDict(frozen=True)

    folds: int
    horizon_days: int
    mae: float
    rmse: float
    mape: float | None
    wape: float | None


class ForecastResult(BaseModel):
    """Everything the API returns for ``POST /forecast``."""

    model_config = ConfigDict(frozen=True, protected_namespaces=())

    source: str
    series_id: str
    model_name: str
    horizon_days: int
    history: list[HistoryPoint]
    forecast: list[ForecastPoint]
    staffing: StaffingParams
    backtest: BacktestMetrics | None


@lru_cache(maxsize=1)
def _config() -> ForecastConfig:
    return default_config()


def _check_source(source: str) -> SourceName:
    if source == "online_retail":
        return "online_retail"
    if source == "synthetic":
        return "synthetic"
    if source == "m5":
        return "m5"
    raise ValueError(f"unknown source: {source!r} (expected one of {', '.join(SOURCES)})")


@lru_cache(maxsize=4)
def _dataset(source: SourceName) -> Dataset:
    cfg = _config()
    return load_dataset(
        source,
        seed=cfg.synthetic.seed,
        start=cfg.synthetic.start,
        days=cfg.synthetic.days,
        m5_dir=cfg.m5.raw_dir,
        m5_level=cfg.m5.level,
        cache_dir=cfg.m5.cache_dir,
    )


def _new_model(model_name: str, horizon_days: int) -> Forecaster:
    cfg = _config().models
    return make_model(
        model_name,
        horizon=horizon_days,
        seasonal_mean_weeks=cfg.seasonal_mean_weeks,
        lightgbm_params=cfg.lightgbm,
    )


@lru_cache(maxsize=48)
def _forecast_all(source: SourceName, model_name: str, horizon_days: int) -> pd.DataFrame:
    dataset = _dataset(source)
    future = future_frame(dataset, horizon_days)
    model = _new_model(model_name, horizon_days).fit(dataset.history)
    pred = model.predict(horizon_days, future=future)
    return pred.merge(future.loc[:, ["date", "series_id", "is_open"]], on=["date", "series_id"])


@lru_cache(maxsize=48)
def _backtest_by_series(
    source: SourceName, model_name: str, horizon_days: int
) -> dict[str, dict[str, float]]:
    dataset = _dataset(source)
    result = backtest(
        dataset.history,
        {model_name: partial(_new_model, model_name, horizon_days)},
        horizon=horizon_days,
        n_folds=SERVICE_BACKTEST_FOLDS,
        min_train_days=min(365, _config().backtest.min_train_days),
    )
    return result.metrics_by_series()[model_name]


def clear_cache() -> None:
    """Forget cached datasets, models and backtests (e.g. after a new download)."""
    _config.cache_clear()
    _dataset.cache_clear()
    _forecast_all.cache_clear()
    _backtest_by_series.cache_clear()


def list_models() -> list[str]:
    """Names accepted by :func:`run_forecast`."""
    return list(MODEL_NAMES)


def list_series(source: str = "online_retail") -> list[str]:
    """Sorted series names of a source."""
    return _dataset(_check_source(source)).series_ids


def _none_if_nan(value: float) -> float | None:
    return None if math.isnan(value) else value


def run_forecast(
    series_id: str,
    horizon_days: int = 14,
    model_name: str = "lightgbm",
    *,
    staffing_params: StaffingParams | None = None,
    source: str = "online_retail",
    history_days: int = 56,
    with_backtest: bool = True,
) -> ForecastResult:
    """Forecast one series and size the picking team (see the module docstring)."""
    src = _check_source(source)
    if not 1 <= horizon_days <= MAX_HORIZON_DAYS:
        raise ValueError(f"horizon_days must be between 1 and {MAX_HORIZON_DAYS}")
    if model_name not in MODEL_NAMES:
        raise ValueError(
            f"unknown model: {model_name!r} (expected one of {', '.join(MODEL_NAMES)})"
        )
    if history_days < 1:
        raise ValueError("history_days must be >= 1")
    dataset = _dataset(src)
    if series_id not in dataset.series_ids:
        raise UnknownSeriesError(f"unknown series: {series_id!r} for source {src!r}")
    params = staffing_params or _config().staffing

    hist = dataset.history[dataset.history["series_id"] == series_id].tail(history_days)
    history = [
        HistoryPoint(date=pd.Timestamp(d).date(), value=float(v))
        for d, v in zip(hist["date"], hist["y"], strict=True)
    ]

    pred = _forecast_all(src, model_name, horizon_days)
    pred = pred[pred["series_id"] == series_id]
    values = [float(v) for v in pred["y_pred"]]
    is_open = [bool(o) for o in pred["is_open"]]
    pickers = staffing_plan(values, params, is_open)
    forecast = [
        ForecastPoint(date=pd.Timestamp(d).date(), value=v, is_open=o, pickers=p)
        for d, v, o, p in zip(pred["date"], values, is_open, pickers, strict=True)
    ]

    metrics = None
    if with_backtest:
        m = _backtest_by_series(src, model_name, horizon_days)[series_id]
        metrics = BacktestMetrics(
            folds=SERVICE_BACKTEST_FOLDS,
            horizon_days=horizon_days,
            mae=m["mae"],
            rmse=m["rmse"],
            mape=_none_if_nan(m["mape"]),
            wape=_none_if_nan(m["wape"]),
        )
    return ForecastResult(
        source=src,
        series_id=series_id,
        model_name=model_name,
        horizon_days=horizon_days,
        history=history,
        forecast=forecast,
        staffing=params,
        backtest=metrics,
    )
