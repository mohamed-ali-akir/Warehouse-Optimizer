from datetime import date

import numpy as np
import pandas as pd
import pytest

from warehouse_optimizer.forecast.data import DEFAULT_SYNTHETIC_SERIES, generate_synthetic
from warehouse_optimizer.forecast.models import (
    MODEL_NAMES,
    LightGBMForecaster,
    LightGBMParams,
    NaiveLastWeek,
    SeasonalMean,
    make_model,
)

FAST_LGBM = LightGBMParams(n_estimators=30, num_leaves=15)


def _toy_history(weeks: int = 3) -> pd.DataFrame:
    """One series starting on Monday 2024-01-01; week w has value 10*w + weekday."""
    dates = pd.date_range("2024-01-01", periods=7 * weeks, freq="D")
    y = [10.0 * (i // 7) + d.day_of_week for i, d in enumerate(dates)]
    return pd.DataFrame({"date": dates, "series_id": "s", "y": y})


def test_naive_repeats_last_week() -> None:
    model = NaiveLastWeek().fit(_toy_history(weeks=3))
    pred = model.predict(10)
    # last week is week 2 → values 20..26, repeated by weekday
    assert pred["y_pred"].tolist() == [20, 21, 22, 23, 24, 25, 26, 20, 21, 22]
    assert pred["date"].iloc[0] == pd.Timestamp("2024-01-22")
    assert list(pred.columns) == ["date", "series_id", "y_pred"]


def test_seasonal_mean_hand_computed() -> None:
    model = SeasonalMean(weeks=2).fit(_toy_history(weeks=3))
    pred = model.predict(7)
    # mean of weeks 1 and 2 → 15 + weekday
    assert pred["y_pred"].tolist() == [15, 16, 17, 18, 19, 20, 21]
    all_weeks = SeasonalMean(weeks=10).fit(_toy_history(weeks=3)).predict(1)
    assert all_weeks["y_pred"].iloc[0] == pytest.approx(10.0)  # mean of 0, 10, 20


def test_baselines_handle_several_series() -> None:
    a = _toy_history(2)
    b = a.assign(series_id="t", y=a["y"] * 2)
    pred = NaiveLastWeek().fit(pd.concat([b, a])).predict(2)
    assert pred["series_id"].tolist() == ["s", "s", "t", "t"]
    assert pred["y_pred"].tolist() == [10, 11, 20, 22]


def test_predict_requires_fit_and_valid_horizon() -> None:
    with pytest.raises(RuntimeError, match="fit"):
        NaiveLastWeek().predict(3)
    model = NaiveLastWeek().fit(_toy_history())
    assert model.is_fitted
    with pytest.raises(ValueError, match="horizon"):
        model.predict(0)


def test_history_validation() -> None:
    h = _toy_history()
    with pytest.raises(ValueError, match="missing columns"):
        NaiveLastWeek().fit(h.drop(columns=["y"]))
    with pytest.raises(ValueError, match="empty"):
        NaiveLastWeek().fit(h.iloc[:0])
    with pytest.raises(ValueError, match="missing values"):
        NaiveLastWeek().fit(h.assign(y=np.nan))
    other = h.iloc[:-1].assign(series_id="t")
    with pytest.raises(ValueError, match="same date"):
        NaiveLastWeek().fit(pd.concat([h, other]))
    with pytest.raises(ValueError, match="full week"):
        NaiveLastWeek().fit(h.iloc[:5])
    with pytest.raises(ValueError, match="weeks"):
        SeasonalMean(weeks=0)


def test_future_frame_must_be_unique() -> None:
    model = NaiveLastWeek().fit(_toy_history())
    dup = pd.DataFrame({"date": [pd.Timestamp("2024-01-22")] * 2, "series_id": ["s", "s"]})
    with pytest.raises(ValueError, match="at most one row"):
        model.predict(1, future=dup)


def test_make_model() -> None:
    assert [make_model(n).name for n in MODEL_NAMES] == list(MODEL_NAMES)
    assert isinstance(make_model("seasonal_mean", seasonal_mean_weeks=3), SeasonalMean)
    with pytest.raises(ValueError, match="unknown model"):
        make_model("prophet")


# --- LightGBM --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def small_history() -> pd.DataFrame:
    return generate_synthetic(
        start=date(2024, 1, 1), days=180, seed=3, series=DEFAULT_SYNTHETIC_SERIES[:2]
    )


def test_lightgbm_min_lag_covers_horizon() -> None:
    for horizon in (1, 7, 8, 14, 30):
        model = LightGBMForecaster(max_horizon=horizon)
        assert model.min_lag >= horizon
        assert model.min_lag % 7 == 0
    with pytest.raises(ValueError, match="max_horizon"):
        LightGBMForecaster(max_horizon=0)


def test_lightgbm_refuses_horizon_beyond_its_lags(small_history: pd.DataFrame) -> None:
    model = LightGBMForecaster(max_horizon=7, params=FAST_LGBM).fit(small_history)
    with pytest.raises(ValueError, match="max_horizon"):
        model.predict(8)


def test_lightgbm_is_deterministic_and_sane(small_history: pd.DataFrame) -> None:
    train = small_history[small_history["date"] < pd.Timestamp("2024-06-15")]
    future = small_history[small_history["date"] >= pd.Timestamp("2024-06-15")].head(0)
    cal = small_history[
        (small_history["date"] >= pd.Timestamp("2024-06-15"))
        & (small_history["date"] < pd.Timestamp("2024-06-29"))
    ].drop(columns=["y"])
    p1 = LightGBMForecaster(14, FAST_LGBM).fit(train).predict(14, future=cal)
    p2 = LightGBMForecaster(14, FAST_LGBM).fit(train).predict(14, future=cal)
    pd.testing.assert_frame_equal(p1, p2)
    assert future.empty
    assert (p1["y_pred"] >= 0).all()
    closed = cal.merge(p1, on=["date", "series_id"])
    assert (closed.loc[closed["is_open"] == 0, "y_pred"] == 0).all()
    assert (closed.loc[closed["is_open"] == 1, "y_pred"] > 0).all()
    assert "lag_14_ratio" in LightGBMForecaster(14, FAST_LGBM).fit(train).feature_names


def test_lightgbm_without_future_calendar(small_history: pd.DataFrame) -> None:
    pred = LightGBMForecaster(7, FAST_LGBM).fit(small_history).predict(7)
    assert len(pred) == 14
    assert pred["y_pred"].notna().all()


def test_lightgbm_needs_enough_history(small_history: pd.DataFrame) -> None:
    short = small_history[small_history["date"] < pd.Timestamp("2024-02-10")]
    with pytest.raises(ValueError, match="not enough history"):
        LightGBMForecaster(14, FAST_LGBM).fit(short)


def test_lightgbm_predict_requires_fit() -> None:
    model = LightGBMForecaster(7)
    with pytest.raises(RuntimeError, match="fit"):
        model._predict(pd.DataFrame({"date": [], "series_id": []}))


def test_baselines_forecast_zero_on_known_closed_days() -> None:
    model = NaiveLastWeek().fit(_toy_history(weeks=3))
    dates = pd.date_range("2024-01-22", periods=3, freq="D")
    calendar = pd.DataFrame({"date": dates, "series_id": "s", "is_open": [1, 0, 1]})
    pred = model.predict(3, future=calendar)
    assert pred["y_pred"].tolist() == [20, 0, 22]


def test_lightgbm_refuses_series_without_recent_level(small_history: pd.DataFrame) -> None:
    train = small_history[small_history["date"] < pd.Timestamp("2024-06-15")]
    ids = sorted(train["series_id"].unique())
    # The second series only has 20 days of history: its level cannot be computed.
    late = train[train["series_id"] == ids[1]].tail(20)
    mixed = pd.concat([train[train["series_id"] == ids[0]], late])
    model = LightGBMForecaster(14, FAST_LGBM).fit(mixed)
    with pytest.raises(ValueError, match="recent history"):
        model.predict(14)
