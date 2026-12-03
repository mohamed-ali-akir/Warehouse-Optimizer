import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from warehouse_optimizer.forecast.data import (
    DATASET_COLUMNS,
    DEFAULT_SYNTHETIC_SERIES,
    black_friday,
    commercial_events,
    easter_sunday,
    french_public_holidays,
    future_frame,
    generate_synthetic,
    load_dataset,
    load_m5,
    load_synthetic,
    m5_available,
)


def _easter(year: int) -> date:
    """Anonymous Gregorian algorithm (independent check of the hard-coded dates)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    day = (h + m - 7 * n + 114) % 31 + 1
    return date(year, month, day)


@pytest.mark.parametrize("year", range(2000, 2041))
def test_french_holidays_match_easter_rule(year: int) -> None:
    holidays = french_public_holidays(year)
    easter = _easter(year)
    # 11 holidays, or 10 when two coincide (e.g. Ascension on 1 May 2008).
    assert len(holidays) == 11 or (year == 2008 and len(holidays) == 10)
    for offset in (1, 39, 50):  # Easter Monday, Ascension, Whit Monday
        assert easter + timedelta(days=offset) in holidays
    assert {date(year, 1, 1), date(year, 7, 14), date(year, 12, 25)} <= holidays


def test_easter_known_dates() -> None:
    assert easter_sunday(2024) == date(2024, 3, 31)
    assert easter_sunday(2025) == date(2025, 4, 20)
    assert easter_sunday(2030) == date(2030, 4, 21)


def test_french_holidays_reject_pre_gregorian_years() -> None:
    with pytest.raises(ValueError, match="grégorien"):
        french_public_holidays(1500)


def test_black_friday_dates() -> None:
    assert black_friday(2023) == date(2023, 11, 24)
    assert black_friday(2024) == date(2024, 11, 29)
    assert black_friday(2025) == date(2025, 11, 28)


def test_commercial_events_calendar() -> None:
    events = commercial_events(2024)
    assert events[date(2024, 1, 10)] == "winter_sales_start"  # second Wednesday
    assert events[date(2024, 1, 17)] == "winter_sales"
    assert events[date(2024, 6, 26)] == "summer_sales_start"  # last Wednesday of June
    assert events[date(2024, 11, 29)] == "black_friday"
    assert events[date(2024, 12, 2)] == "cyber_monday"
    assert events[date(2024, 12, 24)] == "christmas_eve"


@pytest.fixture(scope="module")
def synthetic() -> pd.DataFrame:
    return generate_synthetic(start=date(2024, 1, 1), days=400, seed=7)


def test_synthetic_columns_and_shape(synthetic: pd.DataFrame) -> None:
    assert tuple(synthetic.columns) == DATASET_COLUMNS
    assert len(synthetic) == 400 * len(DEFAULT_SYNTHETIC_SERIES)
    assert synthetic.groupby("series_id")["date"].nunique().eq(400).all()
    assert (synthetic["y"] >= 0).all()
    assert synthetic["y"].notna().all()


def test_synthetic_is_deterministic(synthetic: pd.DataFrame) -> None:
    again = generate_synthetic(start=date(2024, 1, 1), days=400, seed=7)
    pd.testing.assert_frame_equal(synthetic, again)
    other = generate_synthetic(start=date(2024, 1, 1), days=400, seed=8)
    assert not np.array_equal(synthetic["y"].to_numpy(), other["y"].to_numpy())


def test_synthetic_closed_on_sundays_and_holidays(synthetic: pd.DataFrame) -> None:
    closed = synthetic[synthetic["is_open"] == 0]
    assert (closed["y"] == 0).all()
    assert (synthetic[synthetic["date"].dt.day_of_week == 6]["is_open"] == 0).all()
    july_14 = synthetic[synthetic["date"] == pd.Timestamp("2024-07-14")]
    assert (july_14["is_holiday"] == 1).all()
    assert (synthetic[synthetic["is_open"] == 1]["y"] > 0).all()


def test_synthetic_has_weekly_and_event_effects(synthetic: pd.DataFrame) -> None:
    open_days = synthetic[synthetic["is_open"] == 1]
    by_weekday = open_days.groupby(open_days["date"].dt.day_of_week)["y"].mean()
    assert by_weekday[0] > by_weekday[5]  # Monday backlog > Saturday
    for sid, group in open_days.groupby("series_id"):
        bf = group[group["event"] == "black_friday"]["y"].iloc[0]
        other_fridays = group[
            (group["date"].dt.month == 11)
            & (group["date"].dt.day_of_week == 4)
            & (group["event"] == "")
        ]["y"]
        # Lift of at least 2.1 in the generator; noise is ~6 %.
        assert bf > 1.8 * other_fridays.mean(), sid
        promo = group[group["is_promo"] == 1]["y"].mean()
        assert promo > group[group["is_promo"] == 0]["y"].mean(), sid


def test_synthetic_rejects_empty() -> None:
    with pytest.raises(ValueError, match="days"):
        generate_synthetic(days=0)


def test_load_synthetic_has_known_future_calendar() -> None:
    ds = load_synthetic(start=date(2024, 1, 1), days=200)
    assert ds.source == "synthetic"
    assert ds.series_ids == sorted(s.series_id for s in DEFAULT_SYNTHETIC_SERIES)
    assert ds.calendar["date"].max() > ds.last_date
    fut = future_frame(ds, 10)
    assert "y" not in fut
    assert len(fut) == 10 * len(ds.series_ids)
    assert fut["date"].min() == ds.last_date + pd.Timedelta(days=1)
    # The calendar of the future comes from the generator (same rules as the past).
    sundays = fut[fut["date"].dt.day_of_week == 6]
    assert (sundays["is_open"] == 0).all()


def test_future_frame_defaults_beyond_known_calendar() -> None:
    ds = load_synthetic(start=date(2024, 1, 1), days=200)
    short = type(ds)(ds.source, ds.history, ds.calendar[ds.calendar["date"] <= ds.last_date])
    fut = future_frame(short, 3, series_ids=["toys"])
    assert fut["is_open"].tolist() == [1, 1, 1]
    assert fut["event"].tolist() == ["", "", ""]
    with pytest.raises(ValueError, match="horizon"):
        future_frame(ds, 0)


def test_load_dataset_rejects_unknown_source() -> None:
    with pytest.raises(ValueError, match="unknown source"):
        load_dataset("kaggle")  # type: ignore[arg-type]  # invalid on purpose


# --- M5 loader on a tiny fake extract -------------------------------------------------


def _write_fake_m5(raw: Path, n_days: int = 10, n_calendar_days: int = 12) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    cal = pd.DataFrame(
        {
            "date": pd.date_range("2016-01-01", periods=n_calendar_days).strftime("%Y-%m-%d"),
            "d": [f"d_{i + 1}" for i in range(n_calendar_days)],
            "event_name_1": ["NewYear"] + [""] * (n_calendar_days - 1),
            "event_type_1": ["National"] + [""] * (n_calendar_days - 1),
            "event_name_2": [""] * n_calendar_days,
            "event_type_2": [""] * n_calendar_days,
            "snap_CA": [1, 0] * (n_calendar_days // 2),
            "snap_TX": [0] * n_calendar_days,
            "snap_WI": [1] * n_calendar_days,
        }
    )
    cal.to_csv(raw / "calendar.csv", index=False)
    rows = []
    for item, store, cat, base in [
        ("A", "CA_1", "FOODS", 1),
        ("B", "CA_1", "HOBBIES", 2),
        ("C", "WI_1", "FOODS", 3),
    ]:
        row: dict[str, object] = {
            "id": f"{item}_{store}",
            "item_id": item,
            "dept_id": f"{cat}_1",
            "cat_id": cat,
            "store_id": store,
            "state_id": store[:2],
        }
        row.update({f"d_{i + 1}": base * (i + 1) for i in range(n_days)})
        rows.append(row)
    pd.DataFrame(rows).to_csv(raw / "sales_train_evaluation.csv", index=False)


def test_m5_store_level(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    assert not m5_available(raw)
    _write_fake_m5(raw)
    assert m5_available(raw)
    ds = load_m5(raw, level="store", cache_dir=tmp_path / "cache", chunksize=2)
    assert ds.source == "m5"
    assert ds.series_ids == ["CA_1", "WI_1"]
    ca = ds.history[ds.history["series_id"] == "CA_1"]
    # day i: item A sells i, item B sells 2i → 3i
    assert ca["y"].tolist() == [3.0 * i for i in range(1, 11)]
    assert ca["is_holiday"].iloc[0] == 1
    assert ca["event"].iloc[0] == "NewYear"
    assert ca["is_promo"].tolist()[:2] == [1.0, 0.0]  # SNAP of California
    # calendar.csv knows 2 more days than the sales: they form the known future.
    assert len(ds.calendar) == 2 * 12
    cache_file = tmp_path / "cache" / "m5_store_sales_train_evaluation.csv.gz"
    assert cache_file.is_file()
    cached = load_m5(raw, level="store", cache_dir=tmp_path / "cache")
    pd.testing.assert_frame_equal(cached.history, ds.history)


def test_m5_cache_is_rebuilt_after_a_new_download(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    _write_fake_m5(raw, n_days=8)
    first = load_m5(raw, level="store", cache_dir=tmp_path / "cache")
    _write_fake_m5(raw, n_days=10)  # new download: more days
    sales = raw / "sales_train_evaluation.csv"
    later = (tmp_path / "cache" / "m5_store_sales_train_evaluation.csv.gz").stat().st_mtime + 10
    os.utime(sales, (later, later))
    second = load_m5(raw, level="store", cache_dir=tmp_path / "cache")
    assert second.last_date > first.last_date


def test_m5_category_level(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    _write_fake_m5(raw)
    ds = load_m5(raw, level="category", cache_dir=None)
    assert ds.series_ids == ["FOODS", "HOBBIES"]
    foods = ds.history[ds.history["series_id"] == "FOODS"]
    assert foods["y"].iloc[1] == 2 * 1 + 2 * 3  # day 2: A sells 2, C sells 6
    assert foods["is_promo"].iloc[0] == pytest.approx(2 / 3)  # mean SNAP over 3 states


def test_m5_missing_files_message(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="download_m5"):
        load_m5(tmp_path, cache_dir=None)
    with pytest.raises(ValueError, match="level"):
        load_m5(tmp_path, level="dept", cache_dir=None)  # type: ignore[arg-type]  # invalid on purpose
