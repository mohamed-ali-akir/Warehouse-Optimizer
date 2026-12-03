from datetime import date
from functools import partial
from typing import ClassVar

import numpy as np
import numpy.typing as npt
import pandas as pd
import pytest

from warehouse_optimizer.forecast.data import DEFAULT_SYNTHETIC_SERIES, generate_synthetic
from warehouse_optimizer.forecast.models import (
    MODEL_NAMES,
    Forecaster,
    LightGBMParams,
    NaiveLastWeek,
    make_model,
)
from warehouse_optimizer.forecast.validation import backtest, make_cutoffs, split_at_cutoff

FAST_LGBM = LightGBMParams(n_estimators=30, num_leaves=15)
HORIZON = 7


@pytest.fixture(scope="module")
def data() -> pd.DataFrame:
    return generate_synthetic(
        start=date(2024, 1, 1), days=200, seed=11, series=DEFAULT_SYNTHETIC_SERIES[:2]
    )


def _factories() -> dict[str, partial[Forecaster]]:
    return {
        name: partial(make_model, name, horizon=HORIZON, lightgbm_params=FAST_LGBM)
        for name in MODEL_NAMES
    }


def test_make_cutoffs_hand_computed() -> None:
    dates = pd.Series(pd.date_range("2024-01-01", "2024-03-31"))
    cutoffs = make_cutoffs(dates, horizon=7, n_folds=3)
    # last test window = 25..31 March; previous ones every 7 days
    assert cutoffs == [pd.Timestamp(d) for d in ("2024-03-11", "2024-03-18", "2024-03-25")]
    stepped = make_cutoffs(dates, horizon=7, n_folds=2, step=14)
    assert stepped == [pd.Timestamp("2024-03-11"), pd.Timestamp("2024-03-25")]


@pytest.mark.parametrize(
    ("horizon", "n_folds", "step"), [(0, 1, None), (7, 0, None), (7, 1, 0), (7, 20, None)]
)
def test_make_cutoffs_rejects_bad_parameters(horizon: int, n_folds: int, step: int | None) -> None:
    dates = pd.Series(pd.date_range("2024-01-01", "2024-03-31"))
    with pytest.raises(ValueError, match=r"must be|too short"):
        make_cutoffs(dates, horizon=horizon, n_folds=n_folds, step=step)


def test_split_is_strictly_before_cutoff(data: pd.DataFrame) -> None:
    cutoff = pd.Timestamp("2024-05-01")
    train, test = split_at_cutoff(data, cutoff, 7)
    assert train["date"].max() == cutoff - pd.Timedelta(days=1)
    assert test["date"].min() == cutoff
    assert test["date"].max() == cutoff + pd.Timedelta(days=6)
    assert len(test) == 7 * 2


class _SpyModel(NaiveLastWeek):
    """Records what the backtest hands to the model."""

    seen: ClassVar[list[tuple[pd.Timestamp, list[str]]]] = []

    def predict(self, horizon: int, future: pd.DataFrame | None = None) -> pd.DataFrame:
        assert self._last_date is not None
        _SpyModel.seen.append((self._last_date, [] if future is None else list(future.columns)))
        return super().predict(horizon, future)


def test_backtest_trains_only_on_the_past(data: pd.DataFrame) -> None:
    _SpyModel.seen = []
    result = backtest(data, {"spy": _SpyModel}, horizon=HORIZON, n_folds=3)
    assert len(_SpyModel.seen) == 3
    for (last_train_day, future_cols), cutoff in zip(_SpyModel.seen, result.cutoffs, strict=True):
        assert last_train_day < cutoff
        assert "y" not in future_cols  # only calendar columns are given for test days
    preds = result.predictions
    assert (preds["date"] >= preds["cutoff"]).all()
    assert (preds["date"] < preds["cutoff"] + pd.Timedelta(days=HORIZON)).all()


def test_no_leakage_future_values_do_not_change_forecasts(data: pd.DataFrame) -> None:
    """Scrambling every value after the cutoff must not change any forecast."""
    cutoff_last = make_cutoffs(data["date"], HORIZON, n_folds=1)[0]
    cutoff = cutoff_last - pd.Timedelta(days=HORIZON)  # leave a week after the test window
    train, test = split_at_cutoff(data, cutoff, HORIZON)
    rng = np.random.default_rng(0)
    tampered = data.copy()
    after = tampered["date"] >= cutoff
    tampered.loc[after, "y"] = rng.uniform(0, 1e6, int(after.sum()))
    _, tampered_test = split_at_cutoff(tampered, cutoff, HORIZON)
    for name, factory in _factories().items():
        # Even if the model were (wrongly) handed the test rows with y, it must ignore y.
        p_clean = factory().fit(train).predict(HORIZON, future=test)
        p_tampered = factory().fit(train).predict(HORIZON, future=tampered_test)
        pd.testing.assert_frame_equal(p_clean, p_tampered, obj=name)


def test_no_leakage_in_full_backtest(data: pd.DataFrame) -> None:
    """Same check through the backtest: fold k ignores values after its cutoff."""
    factories = _factories()
    base = backtest(data, factories, horizon=HORIZON, n_folds=2)
    first_cutoff, second_cutoff = base.cutoffs
    tampered = data.copy()
    after = tampered["date"] >= second_cutoff
    tampered.loc[after, "y"] = tampered.loc[after, "y"] * 10 + 5
    other = backtest(tampered, factories, horizon=HORIZON, n_folds=2)
    first = base.predictions["cutoff"] == first_cutoff
    pd.testing.assert_series_equal(
        base.predictions.loc[first, "y_pred"], other.predictions.loc[first, "y_pred"]
    )
    second = base.predictions["cutoff"] == second_cutoff
    pd.testing.assert_series_equal(
        base.predictions.loc[second, "y_pred"], other.predictions.loc[second, "y_pred"]
    )


def test_backtest_metrics_structure(data: pd.DataFrame) -> None:
    result = backtest(data, _factories(), horizon=HORIZON, n_folds=3)
    assert result.model_names == list(MODEL_NAMES)
    assert len(result.predictions) == 3 * len(MODEL_NAMES) * 2 * HORIZON
    overall = result.metrics()
    assert set(overall) == set(MODEL_NAMES)
    assert set(overall["lightgbm"]) == {"mae", "rmse", "mape", "wape"}
    by_series = result.metrics_by_series()
    assert set(by_series["seasonal_mean"]) == {"electronics", "fashion"}
    by_fold = result.metrics_by_fold()
    assert [row["cutoff"] for row in by_fold["naive_last_week"]] == [
        c.date().isoformat() for c in result.cutoffs
    ]


def test_backtest_needs_a_model(data: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="at least one model"):
        backtest(data, {}, horizon=HORIZON, n_folds=1)


def _mae(y: npt.NDArray[np.float64], p: npt.NDArray[np.float64]) -> float:
    return float(np.mean(np.abs(y - p)))


def test_lightgbm_beats_naive_on_synthetic(data: pd.DataFrame) -> None:
    result = backtest(data, _factories(), horizon=HORIZON, n_folds=4)
    preds = result.predictions
    maes = {
        name: _mae(g["y"].to_numpy(), g["y_pred"].to_numpy()) for name, g in preds.groupby("model")
    }
    assert maes["lightgbm"] < maes["naive_last_week"]
