"""Online Retail II source: calendar rules, aggregation of raw transactions, bundled data."""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from warehouse_optimizer.forecast.data import (
    DATASET_COLUMNS,
    ENGLAND_BANK_HOLIDAYS,
    ONLINE_RETAIL_FILE,
    aggregate_online_retail,
    future_frame,
    load_dataset,
    load_online_retail,
    online_retail_is_open,
)

# --- calendar ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "is_open"),
    [
        (date(2011, 6, 15), True),  # ordinary Wednesday
        (date(2011, 6, 18), False),  # Saturday
        (date(2011, 6, 19), True),  # Sunday: the site works
        (date(2011, 4, 24), False),  # Easter Sunday
        (date(2011, 4, 29), False),  # royal wedding bank holiday
        (date(2012, 6, 5), False),  # Diamond Jubilee
        (date(2010, 12, 23), True),
        (date(2010, 12, 24), False),  # year-end break starts
        (date(2010, 1, 3), False),  # Sunday inside the break
        (date(2010, 1, 4), True),  # first working weekday of 2010
        (date(2011, 1, 3), False),  # New Year substitute holiday
        (date(2011, 1, 4), True),
        (date(2012, 1, 3), True),  # 2 January 2012 is the substitute holiday
    ],
)
def test_online_retail_opening_rules(day: date, is_open: bool) -> None:
    assert online_retail_is_open(day) is is_open


def test_bank_holidays_cover_each_year() -> None:
    per_year = pd.Series([d.year for d in ENGLAND_BANK_HOLIDAYS]).value_counts()
    assert per_year.to_dict() == {2009: 8, 2010: 8, 2011: 9, 2012: 9}


def test_calendar_refuses_unknown_years() -> None:
    with pytest.raises(ValueError, match="2009 à 2012"):
        online_retail_is_open(date(2013, 1, 7))


# --- bundled aggregate --------------------------------------------------------------------


@pytest.fixture(scope="module")
def dataset() -> pd.DataFrame:
    return load_online_retail().history


def test_bundled_file_is_small() -> None:
    assert ONLINE_RETAIL_FILE.stat().st_size < 1_000_000


def test_default_source_is_online_retail() -> None:
    ds = load_dataset()
    assert ds.source == "online_retail"
    assert ds.series_ids == ["international", "united_kingdom"]
    assert ds.last_date == pd.Timestamp("2011-12-08")
    assert ds.calendar["date"].max() == pd.Timestamp("2012-12-31")


def test_bundled_history_shape(dataset: pd.DataFrame) -> None:
    assert tuple(dataset.columns) == DATASET_COLUMNS
    assert len(dataset) == 2 * 738  # 2009-12-01 → 2011-12-08, two series
    assert dataset["y"].notna().all()
    assert (dataset["y"] >= 0).all()
    totals = dataset.groupby("series_id")["y"].sum()
    assert totals["united_kingdom"] > 10 * totals["international"]


def test_calendar_matches_observed_activity(dataset: pd.DataFrame) -> None:
    """The opening rules explain every day of the real history but one."""
    daily = dataset.groupby(["date", "is_open"], as_index=False)["y"].sum()
    assert (daily.loc[daily["is_open"] == 1, "y"] > 0).all()
    busy_closed_days = daily.loc[(daily["is_open"] == 0) & (daily["y"] > 0), "date"]
    assert busy_closed_days.dt.date.tolist() == [date(2009, 12, 5)]  # one Saturday


def test_future_frame_uses_the_known_calendar() -> None:
    ds = load_online_retail()
    fut = future_frame(ds, 30)
    assert len(fut) == 60
    uk = fut[fut["series_id"] == "united_kingdom"].set_index("date")
    assert uk.loc["2011-12-10", "is_open"] == 0  # Saturday
    assert uk.loc["2011-12-26", "is_holiday"] == 1
    assert uk.loc["2012-01-03", "is_open"] == 1


def test_missing_file_gives_a_hint(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="build_online_retail"):
        load_online_retail(tmp_path / "absent.csv")


def test_bad_columns_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("date,series_id,lines\n2010-01-04,uk,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="colonnes"):
        load_online_retail(path)


def test_load_dataset_reads_another_file(tmp_path: Path) -> None:
    path = tmp_path / "small.csv"
    path.write_text(
        "date,series_id,y\n2011-01-04,a,5\n2011-01-05,a,7\n2011-01-04,b,1\n2011-01-05,b,0\n",
        encoding="utf-8",
    )
    ds = load_dataset("online_retail", online_retail_file=path)
    assert ds.series_ids == ["a", "b"]
    assert ds.history["y"].tolist() == [5.0, 7.0, 1.0, 0.0]


# --- aggregation of the raw transactions ----------------------------------------------------


def _transactions() -> pd.DataFrame:
    rows = [
        # Invoice, StockCode, Quantity, InvoiceDate, Price, Country
        ("536365", "85123A", 6, "2010-12-01 08:26", 2.55, "United Kingdom"),
        ("536365", "71053", 6, "2010-12-01 08:26", 3.39, "United Kingdom"),
        ("536366", "22633", 2, "2010-12-01 09:00", 1.85, "France"),
        ("C536379", "22633", -1, "2010-12-01 09:41", 1.85, "France"),  # cancellation
        ("536367", "POST", 1, "2010-12-01 10:00", 18.0, "France"),  # postage, not picked
        ("536368", "84879", 0, "2010-12-01 10:30", 1.69, "United Kingdom"),  # no quantity
        ("536369", "84879", 3, "2010-12-01 11:00", 0.0, "United Kingdom"),  # free sample
        ("A563185", "B", 1, "2010-12-01 14:00", 11062.06, "United Kingdom"),  # bad debt
        # 2 December: nothing. 3 December: one line abroad.
        ("536370", "22728", 24, "2010-12-03 08:45", 3.75, "EIRE"),
        # 4 December is the partial last day of the extract: dropped.
        ("536371", "22727", 1, "2010-12-04 12:00", 3.75, "United Kingdom"),
    ]
    columns = ["Invoice", "StockCode", "Quantity", "InvoiceDate", "Price", "Country"]
    frame = pd.DataFrame(rows, columns=columns)
    frame["InvoiceDate"] = pd.to_datetime(frame["InvoiceDate"])
    return frame


def test_aggregate_counts_picked_lines_per_day_and_series() -> None:
    daily = aggregate_online_retail(_transactions())
    assert list(daily.columns) == ["date", "series_id", "y"]
    assert daily.to_dict("records") == [
        {"date": "2010-12-01", "series_id": "international", "y": 1},
        {"date": "2010-12-02", "series_id": "international", "y": 0},
        {"date": "2010-12-03", "series_id": "international", "y": 1},
        {"date": "2010-12-01", "series_id": "united_kingdom", "y": 2},
        {"date": "2010-12-02", "series_id": "united_kingdom", "y": 0},
        {"date": "2010-12-03", "series_id": "united_kingdom", "y": 0},
    ]


def test_aggregate_rejects_missing_columns() -> None:
    with pytest.raises(ValueError, match="Country"):
        aggregate_online_retail(_transactions().drop(columns="Country"))


def test_aggregate_rejects_data_without_sales() -> None:
    only_cancellations = _transactions().iloc[[3]]
    with pytest.raises(ValueError, match="aucune ligne"):
        aggregate_online_retail(only_cancellations)
