import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from warehouse_optimizer.forecast import service
from warehouse_optimizer.forecast.service import (
    MAX_HORIZON_DAYS,
    ForecastResult,
    UnknownSeriesError,
    list_models,
    list_series,
    run_forecast,
)
from warehouse_optimizer.forecast.staffing import StaffingParams, pickers_needed


@pytest.fixture(scope="module")
def lightgbm_result() -> ForecastResult:
    service.clear_cache()
    start = time.perf_counter()
    result = run_forecast("toys", horizon_days=14, model_name="lightgbm", source="synthetic")
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0, f"cold run_forecast took {elapsed:.2f} s"
    return result


def test_list_series_and_models() -> None:
    assert list_series() == ["international", "united_kingdom"]
    assert list_series("synthetic") == ["electronics", "fashion", "home", "toys"]
    assert list_models() == ["naive_last_week", "seasonal_mean", "lightgbm"]


def test_forecast_result_content(lightgbm_result: ForecastResult) -> None:
    r = lightgbm_result
    assert (r.source, r.series_id, r.model_name, r.horizon_days) == (
        "synthetic",
        "toys",
        "lightgbm",
        14,
    )
    assert len(r.history) == 56
    assert len(r.forecast) == 14
    assert r.forecast[0].date > r.history[-1].date
    assert all(p.value >= 0 for p in r.forecast)
    for point in r.forecast:
        assert point.pickers == pickers_needed(point.value, r.staffing, is_open=point.is_open)
    assert r.backtest is not None
    assert r.backtest.folds == service.SERVICE_BACKTEST_FOLDS
    assert r.backtest.mae > 0
    dumped = r.model_dump(mode="json")
    assert isinstance(dumped["forecast"][0]["date"], str)


def test_warm_call_is_fast(lightgbm_result: ForecastResult) -> None:
    start = time.perf_counter()
    other = run_forecast("fashion", horizon_days=14, model_name="lightgbm", source="synthetic")
    assert time.perf_counter() - start < 0.5
    assert other.series_id == "fashion"
    assert lightgbm_result.forecast[0].date == other.forecast[0].date


def test_custom_staffing_and_baseline_model() -> None:
    params = StaffingParams(lines_per_hour=60, hours_per_shift=7, safety_margin=0.0)
    r = run_forecast(
        "electronics",
        horizon_days=7,
        model_name="naive_last_week",
        staffing_params=params,
        history_days=10,
        with_backtest=False,
        source="synthetic",
    )
    assert r.backtest is None
    assert r.staffing == params
    assert len(r.history) == 10
    for point in r.forecast:
        assert point.pickers == pickers_needed(point.value, params, is_open=point.is_open)
    # Sundays are closed in the synthetic warehouse: nobody is scheduled.
    sundays = [p for p in r.forecast if p.date.weekday() == 6]
    assert sundays
    assert all(p.pickers == 0 and not p.is_open for p in sundays)


def test_default_source_is_online_retail() -> None:
    r = run_forecast("united_kingdom", horizon_days=21, model_name="seasonal_mean")
    assert r.source == "online_retail"
    assert r.history[-1].date.isoformat() == "2011-12-08"
    assert r.forecast[0].date.isoformat() == "2011-12-09"
    assert r.backtest is not None
    assert r.backtest.mae > 0
    closed = {p.date.isoformat() for p in r.forecast if not p.is_open}
    # Saturdays, bank holidays (26-27 Dec 2011) and the year-end break are not staffed.
    assert {"2011-12-10", "2011-12-24", "2011-12-26", "2011-12-27"} <= closed
    assert "2011-12-11" not in closed  # the site works on Sundays
    assert all(p.pickers == 0 for p in r.forecast if not p.is_open)
    assert all(p.pickers > 0 for p in r.forecast if p.is_open)


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"series_id": "unknown"}, UnknownSeriesError),
        ({"series_id": "toys"}, UnknownSeriesError),  # synthetic series, default source
        ({"series_id": "toys", "horizon_days": 0}, ValueError),
        ({"series_id": "toys", "horizon_days": MAX_HORIZON_DAYS + 1}, ValueError),
        ({"series_id": "toys", "model_name": "prophet"}, ValueError),
        ({"series_id": "toys", "source": "kaggle"}, ValueError),
        ({"series_id": "toys", "history_days": 0}, ValueError),
    ],
)
def test_invalid_arguments(kwargs: dict[str, object], error: type[Exception]) -> None:
    with pytest.raises(error):
        run_forecast(**kwargs)  # type: ignore[arg-type]  # kwargs checked at runtime


@pytest.fixture
def empty_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.chdir(tmp_path)
    service.clear_cache()
    yield tmp_path
    service.clear_cache()


def test_m5_not_downloaded(empty_cwd: Path) -> None:
    with pytest.raises(FileNotFoundError, match="download_m5"):
        list_series("m5")
