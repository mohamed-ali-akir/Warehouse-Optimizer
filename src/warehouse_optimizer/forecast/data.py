"""Daily demand datasets: a deterministic synthetic generator and the M5 loader.

Both sources produce the same long format, one row per (date, series):

=============  ==========================================================
column         meaning
=============  ==========================================================
``date``       day (``datetime64``, midnight)
``series_id``  name of the series (product category or store)
``y``          volume of the day (order lines to pick / units sold)
``is_open``    1 if the warehouse (or store) works that day, else 0
``is_holiday`` 1 on a public holiday
``is_promo``   planned promotion intensity in [0, 1] (SNAP days for M5)
``event``      name of a commercial event (``""`` when none)
=============  ==========================================================

Calendar columns are *known in advance* (public holidays, planned promotions,
sales periods), so models may use them for future dates. ``y`` is never known
in advance.

Synthetic source (default, no download needed)
    About three years of "order lines to prepare per day" for four product
    categories of a fictitious e-commerce warehouse. Ingredients: growth
    trend, weekly profile (Monday backlog, small Saturday, closed on Sunday),
    yearly seasonality, French public holidays (closed), Black Friday / Cyber
    Monday, winter and summer sales, Christmas and New Year's eves, a few
    random planned promotions per category and year, multiplicative noise.
    Fully determined by the seed.

M5 source (optional, ``scripts/download_m5.py``)
    The public Walmart M5 dataset (Kaggle competition ``m5-forecasting-accuracy``).
    Item-level unit sales are summed **per store** by default (10 series):
    a store is the closest analogue of a picking site, and units sold are a
    proxy for order lines. ``level="category"`` sums per product category
    (3 series) instead. The aggregation is cached as a gzip CSV.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

CALENDAR_COLUMNS: tuple[str, ...] = ("is_open", "is_holiday", "is_promo", "event")
DATASET_COLUMNS: tuple[str, ...] = ("date", "series_id", "y", *CALENDAR_COLUMNS)

type Source = Literal["synthetic", "m5"]
type M5Level = Literal["store", "category"]

# ---------------------------------------------------------------------------
# French calendar (hard-coded on purpose: no extra dependency)
# ---------------------------------------------------------------------------

_FIXED_HOLIDAYS: tuple[tuple[int, int], ...] = (
    (1, 1),  # Jour de l'an
    (5, 1),  # Fête du travail
    (5, 8),  # Victoire 1945
    (7, 14),  # Fête nationale
    (8, 15),  # Assomption
    (11, 1),  # Toussaint
    (11, 11),  # Armistice
    (12, 25),  # Noël
)
# Easter-based holidays: (Easter Monday, Ascension Thursday, Whit Monday).
_MOVABLE_HOLIDAYS: dict[int, tuple[date, date, date]] = {
    2020: (date(2020, 4, 13), date(2020, 5, 21), date(2020, 6, 1)),
    2021: (date(2021, 4, 5), date(2021, 5, 13), date(2021, 5, 24)),
    2022: (date(2022, 4, 18), date(2022, 5, 26), date(2022, 6, 6)),
    2023: (date(2023, 4, 10), date(2023, 5, 18), date(2023, 5, 29)),
    2024: (date(2024, 4, 1), date(2024, 5, 9), date(2024, 5, 20)),
    2025: (date(2025, 4, 21), date(2025, 5, 29), date(2025, 6, 9)),
    2026: (date(2026, 4, 6), date(2026, 5, 14), date(2026, 5, 25)),
    2027: (date(2027, 3, 29), date(2027, 5, 6), date(2027, 5, 17)),
    2028: (date(2028, 4, 17), date(2028, 5, 25), date(2028, 6, 5)),
}
HOLIDAY_YEARS: tuple[int, int] = (min(_MOVABLE_HOLIDAYS), max(_MOVABLE_HOLIDAYS))


def french_public_holidays(year: int) -> frozenset[date]:
    """Return the 11 French public holidays (metropolitan France) of ``year``.

    Raises:
        ValueError: if the year is outside the hard-coded range.
    """
    if year not in _MOVABLE_HOLIDAYS:
        msg = f"French holidays are only known for {HOLIDAY_YEARS[0]}-{HOLIDAY_YEARS[1]}"
        raise ValueError(msg)
    fixed = {date(year, m, d) for m, d in _FIXED_HOLIDAYS}
    return frozenset(fixed | set(_MOVABLE_HOLIDAYS[year]))


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th ``weekday`` (Monday=0) of a month; ``n=-1`` for the last one."""
    if n > 0:
        first = date(year, month, 1)
        offset = (weekday - first.weekday()) % 7
        return first + timedelta(days=offset + 7 * (n - 1))
    next_month = date(year + month // 12, month % 12 + 1, 1)
    last = next_month - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def black_friday(year: int) -> date:
    """Day after the fourth Thursday of November (US Thanksgiving)."""
    return _nth_weekday(year, 11, 3, 4) + timedelta(days=1)


def commercial_events(year: int) -> dict[date, str]:
    """Commercial events of a year that drive e-commerce volumes in France.

    Winter sales start on the second Wednesday of January and summer sales on
    the last Wednesday of June (4 weeks each); the first week is the busiest.
    """
    events: dict[date, str] = {}
    for start, name in (
        (_nth_weekday(year, 1, 2, 2), "winter_sales"),
        (_nth_weekday(year, 6, 2, -1), "summer_sales"),
    ):
        for k in range(28):
            events[start + timedelta(days=k)] = f"{name}_start" if k < 7 else name
    bf = black_friday(year)
    for k in range(1, 5):
        events[bf - timedelta(days=k)] = "black_week"
    events[bf] = "black_friday"
    events[bf + timedelta(days=3)] = "cyber_monday"
    events[date(year, 12, 24)] = "christmas_eve"
    events[date(year, 12, 31)] = "new_years_eve"
    return events


# ---------------------------------------------------------------------------
# Synthetic generator
# ---------------------------------------------------------------------------

# Monday → Sunday. Orders received over the weekend are picked on Monday.
_DEFAULT_WEEKLY = (1.28, 1.06, 1.00, 0.97, 0.93, 0.62, 0.0)


@dataclass(frozen=True)
class SyntheticSeriesSpec:
    """Shape of one synthetic series (lines per day before noise)."""

    series_id: str
    base_level: float
    growth_per_year: float
    yearly_amplitude: float
    yearly_peak_day: int  # day of year of the seasonal maximum
    weekly_profile: tuple[float, ...] = _DEFAULT_WEEKLY
    event_lifts: dict[str, float] = field(default_factory=dict)
    promo_lift: float = 0.35
    promos_per_year: int = 6
    noise_sd: float = 0.06


_COMMON_LIFTS: dict[str, float] = {
    "winter_sales_start": 1.25,
    "winter_sales": 1.08,
    "summer_sales_start": 1.25,
    "summer_sales": 1.08,
    "black_week": 1.30,
    "black_friday": 2.10,
    "cyber_monday": 1.70,
    "christmas_eve": 0.60,
    "new_years_eve": 0.55,
}

DEFAULT_SYNTHETIC_SERIES: tuple[SyntheticSeriesSpec, ...] = (
    SyntheticSeriesSpec(
        "electronics",
        base_level=2400,
        growth_per_year=0.08,
        yearly_amplitude=0.18,
        yearly_peak_day=340,
        event_lifts={**_COMMON_LIFTS, "black_friday": 2.6, "cyber_monday": 2.1},
    ),
    SyntheticSeriesSpec(
        "fashion",
        base_level=3100,
        growth_per_year=0.04,
        yearly_amplitude=0.10,
        yearly_peak_day=100,
        event_lifts={
            **_COMMON_LIFTS,
            "winter_sales_start": 1.65,
            "winter_sales": 1.20,
            "summer_sales_start": 1.60,
            "summer_sales": 1.18,
        },
        promo_lift=0.45,
    ),
    SyntheticSeriesSpec(
        "home",
        base_level=1700,
        growth_per_year=0.06,
        yearly_amplitude=0.15,
        yearly_peak_day=120,
        event_lifts=_COMMON_LIFTS,
        promos_per_year=8,
    ),
    SyntheticSeriesSpec(
        "toys",
        base_level=800,
        growth_per_year=0.03,
        yearly_amplitude=0.55,
        yearly_peak_day=350,
        event_lifts={**_COMMON_LIFTS, "christmas_eve": 0.8},
        noise_sd=0.08,
    ),
)

SYNTHETIC_START = date(2023, 1, 1)
SYNTHETIC_DAYS = 1096  # 2023-01-01 → 2025-12-31
SYNTHETIC_SEED = 42
# Calendar rows generated after the last observed day (known future).
_FUTURE_CALENDAR_DAYS = 366


def _promo_days(spec_index: int, spec: SyntheticSeriesSpec, year: int, seed: int) -> set[date]:
    """Planned 2-day promotions of one series for one year (deterministic)."""
    rng = np.random.default_rng([seed, spec_index, year])
    first = date(year, 1, 1)
    n_days = (date(year + 1, 1, 1) - first).days
    starts = rng.choice(n_days - 1, size=spec.promos_per_year, replace=False)
    days: set[date] = set()
    for s in starts:
        days.update({first + timedelta(days=int(s)), first + timedelta(days=int(s) + 1)})
    return days


def synthetic_calendar(
    dates: Sequence[date],
    series: Sequence[SyntheticSeriesSpec] = DEFAULT_SYNTHETIC_SERIES,
    seed: int = SYNTHETIC_SEED,
) -> pd.DataFrame:
    """Calendar columns (no ``y``) of the synthetic warehouse for the given days."""
    years = sorted({d.year for d in dates})
    holidays: set[date] = set()
    events: dict[date, str] = {}
    for year in years:
        holidays |= french_public_holidays(year)
        events |= commercial_events(year)
    frames = []
    for idx, spec in enumerate(series):
        promos: set[date] = set()
        for year in years:
            promos |= _promo_days(idx, spec, year, seed)
        is_holiday = [d in holidays for d in dates]
        is_open = [d.weekday() != 6 and not h for d, h in zip(dates, is_holiday, strict=True)]
        frames.append(
            pd.DataFrame(
                {
                    "date": pd.to_datetime(list(dates)).astype("datetime64[ns]"),
                    "series_id": spec.series_id,
                    "is_open": np.array(is_open, dtype=np.int64),
                    "is_holiday": np.array(is_holiday, dtype=np.int64),
                    "is_promo": np.array([float(d in promos) for d in dates]),
                    "event": [events.get(d, "") for d in dates],
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def generate_synthetic(
    start: date = SYNTHETIC_START,
    days: int = SYNTHETIC_DAYS,
    seed: int = SYNTHETIC_SEED,
    series: Sequence[SyntheticSeriesSpec] = DEFAULT_SYNTHETIC_SERIES,
) -> pd.DataFrame:
    """Generate the synthetic daily order lines (same seed → same data).

    Returns a frame with :data:`DATASET_COLUMNS`, sorted by series then date.
    """
    if days < 1:
        raise ValueError("days must be >= 1")
    dates = [start + timedelta(days=k) for k in range(days)]
    calendar = synthetic_calendar(dates, series, seed)
    rng = np.random.default_rng(seed)
    t_years = np.arange(days) / 365.25
    day_of_year = np.array([d.timetuple().tm_yday for d in dates])
    weekday = np.array([d.weekday() for d in dates])
    values = []
    for spec in series:
        cal = calendar[calendar["series_id"] == spec.series_id]
        trend = (1.0 + spec.growth_per_year) ** t_years
        yearly = 1.0 + spec.yearly_amplitude * np.cos(
            2 * math.pi * (day_of_year - spec.yearly_peak_day) / 365.25
        )
        weekly = np.asarray(spec.weekly_profile)[weekday]
        event_mult = np.array([spec.event_lifts.get(e, 1.0) for e in cal["event"]])
        promo_mult = 1.0 + spec.promo_lift * cal["is_promo"].to_numpy()
        noise = rng.lognormal(mean=0.0, sigma=spec.noise_sd, size=days)
        level = spec.base_level * trend * yearly * weekly * event_mult * promo_mult * noise
        values.append(np.round(level * cal["is_open"].to_numpy()))
    frame = calendar.copy()
    frame.insert(2, "y", np.concatenate(values).astype(np.float64))
    return frame.loc[:, list(DATASET_COLUMNS)].reset_index(drop=True)


# ---------------------------------------------------------------------------
# M5 loader
# ---------------------------------------------------------------------------

M5_SALES_FILES: tuple[str, ...] = ("sales_train_evaluation.csv", "sales_train_validation.csv")
M5_CALENDAR_FILE = "calendar.csv"
DEFAULT_M5_DIR = Path("data/raw/m5")
DEFAULT_CACHE_DIR = Path("data/processed")
_M5_GROUP_COLUMN: dict[str, str] = {"store": "store_id", "category": "cat_id"}
_M5_STATES = ("CA", "TX", "WI")


def find_m5_sales_file(raw_dir: Path = DEFAULT_M5_DIR) -> Path | None:
    """Return the M5 sales file to use, or ``None`` if M5 is not downloaded."""
    if not (raw_dir / M5_CALENDAR_FILE).is_file():
        return None
    for name in M5_SALES_FILES:
        if (raw_dir / name).is_file():
            return raw_dir / name
    return None


def m5_available(raw_dir: Path = DEFAULT_M5_DIR) -> bool:
    """True if the M5 files needed by :func:`load_m5` are present."""
    return find_m5_sales_file(raw_dir) is not None


def _aggregate_m5_sales(sales_path: Path, group_col: str, chunksize: int) -> pd.DataFrame:
    """Sum item-level sales per group, reading the wide file by chunks (low memory)."""
    header = pd.read_csv(sales_path, nrows=0).columns
    day_cols = [c for c in header if c.startswith("d_")]
    total: pd.DataFrame | None = None
    reader = pd.read_csv(
        sales_path,
        usecols=[group_col, *day_cols],
        dtype=dict.fromkeys(day_cols, "int32"),
        chunksize=chunksize,
    )
    for chunk in reader:
        part = chunk.groupby(group_col)[day_cols].sum()
        total = part if total is None else total.add(part, fill_value=0)
    if total is None:
        raise ValueError(f"empty M5 sales file: {sales_path}")
    long = total.reset_index().melt(id_vars=group_col, var_name="d", value_name="y")
    return long.rename(columns={group_col: "series_id"})


def _m5_calendar(raw_dir: Path, series_ids: Iterable[str], level: M5Level) -> pd.DataFrame:
    text_cols = ("event_name_1", "event_type_1", "event_name_2", "event_type_2")
    cal = pd.read_csv(
        raw_dir / M5_CALENDAR_FILE, parse_dates=["date"], dtype=dict.fromkeys(text_cols, "str")
    )
    for col in text_cols:
        cal[col] = cal[col].fillna("") if col in cal else ""
    is_holiday = (cal["event_type_1"] == "National") | (cal["event_type_2"] == "National")
    christmas = (cal["date"].dt.month == 12) & (cal["date"].dt.day == 25)
    frames = []
    for sid in sorted(series_ids):
        if level == "store":
            snap_col = f"snap_{sid.split('_')[0]}"
            promo = cal[snap_col].astype(float) if snap_col in cal else pd.Series(0.0, cal.index)
        else:
            snap_cols = [f"snap_{s}" for s in _M5_STATES if f"snap_{s}" in cal]
            promo = cal[snap_cols].mean(axis=1) if snap_cols else pd.Series(0.0, cal.index)
        frames.append(
            pd.DataFrame(
                {
                    "d": cal["d"],
                    "date": cal["date"].astype("datetime64[ns]"),
                    "series_id": sid,
                    "is_open": (~christmas).astype(np.int64),
                    "is_holiday": is_holiday.astype(np.int64),
                    "is_promo": promo.to_numpy(dtype=np.float64),
                    "event": cal["event_name_1"].astype(str),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


@dataclass(frozen=True)
class Dataset:
    """Observed history plus the calendar known in advance.

    ``history`` has :data:`DATASET_COLUMNS`; ``calendar`` has ``date``,
    ``series_id`` and :data:`CALENDAR_COLUMNS` and may extend after the last
    observed day (future holidays, planned promotions, events).
    """

    source: str
    history: pd.DataFrame
    calendar: pd.DataFrame

    @property
    def series_ids(self) -> list[str]:
        """Sorted list of series names."""
        return sorted(self.history["series_id"].unique().tolist())

    @property
    def last_date(self) -> pd.Timestamp:
        """Last observed day."""
        return pd.Timestamp(self.history["date"].max())


def load_m5(
    raw_dir: Path = DEFAULT_M5_DIR,
    level: M5Level = "store",
    cache_dir: Path | None = DEFAULT_CACHE_DIR,
    chunksize: int = 5000,
) -> Dataset:
    """Load M5 aggregated per store (default) or per category.

    Raises:
        FileNotFoundError: with a French hint if the files are not downloaded.
    """
    if level not in _M5_GROUP_COLUMN:
        raise ValueError(f"unknown M5 level: {level!r} (expected 'store' or 'category')")
    cache_file = cache_dir / f"m5_{level}.csv.gz" if cache_dir is not None else None
    if cache_file is not None and cache_file.is_file():
        full = pd.read_csv(
            cache_file, parse_dates=["date"], keep_default_na=False, na_values={"y": [""]}
        )
    else:
        sales_path = find_m5_sales_file(raw_dir)
        if sales_path is None:
            msg = (
                f"Données M5 absentes de {raw_dir} : lancez "
                "`uv run --extra m5 python scripts/download_m5.py` ou utilisez --source synthetic."
            )
            raise FileNotFoundError(msg)
        sales = _aggregate_m5_sales(sales_path, _M5_GROUP_COLUMN[level], chunksize)
        calendar = _m5_calendar(raw_dir, sales["series_id"].unique(), level)
        full = calendar.merge(sales, on=["series_id", "d"], how="left")
        full = full.loc[:, list(DATASET_COLUMNS)].sort_values(["series_id", "date"])
        if cache_file is not None:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            full.to_csv(cache_file, index=False, compression="gzip")
    full["event"] = full["event"].astype(str)
    full["date"] = full["date"].astype("datetime64[ns]")
    full["y"] = full["y"].astype(np.float64)
    history = full[full["y"].notna()].reset_index(drop=True)
    calendar_cols = ["date", "series_id", *CALENDAR_COLUMNS]
    return Dataset("m5", history, full.loc[:, calendar_cols].reset_index(drop=True))


def load_synthetic(
    start: date = SYNTHETIC_START, days: int = SYNTHETIC_DAYS, seed: int = SYNTHETIC_SEED
) -> Dataset:
    """Synthetic history plus one year of known future calendar."""
    history = generate_synthetic(start, days, seed)
    all_days = [start + timedelta(days=k) for k in range(days + _FUTURE_CALENDAR_DAYS)]
    calendar = synthetic_calendar(all_days, DEFAULT_SYNTHETIC_SERIES, seed)
    return Dataset("synthetic", history, calendar)


def load_dataset(
    source: Source = "synthetic",
    *,
    seed: int = SYNTHETIC_SEED,
    start: date = SYNTHETIC_START,
    days: int = SYNTHETIC_DAYS,
    m5_dir: Path = DEFAULT_M5_DIR,
    m5_level: M5Level = "store",
    cache_dir: Path | None = DEFAULT_CACHE_DIR,
) -> Dataset:
    """Load a dataset by source name (``"synthetic"`` by default, or ``"m5"``)."""
    if source == "synthetic":
        return load_synthetic(start, days, seed)
    if source == "m5":
        return load_m5(m5_dir, m5_level, cache_dir)
    raise ValueError(f"unknown source: {source!r} (expected 'synthetic' or 'm5')")


def future_frame(
    dataset: Dataset, horizon: int, series_ids: Sequence[str] | None = None
) -> pd.DataFrame:
    """Calendar rows for the ``horizon`` days after the last observed day.

    Days missing from the known calendar get neutral values (open, no holiday,
    no promotion, no event). The frame has no ``y`` column.
    """
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    ids = list(series_ids) if series_ids is not None else dataset.series_ids
    dates = pd.date_range(dataset.last_date + pd.Timedelta(days=1), periods=horizon, freq="D")
    grid = pd.DataFrame({"date": np.tile(dates, len(ids)), "series_id": np.repeat(ids, len(dates))})
    frame = grid.merge(dataset.calendar, on=["date", "series_id"], how="left")
    frame = frame.fillna({"is_open": 1, "is_holiday": 0, "is_promo": 0.0, "event": ""})
    frame["is_open"] = frame["is_open"].astype(np.int64)
    frame["is_holiday"] = frame["is_holiday"].astype(np.int64)
    frame["event"] = frame["event"].astype(str)
    return frame.loc[:, ["date", "series_id", *CALENDAR_COLUMNS]]
