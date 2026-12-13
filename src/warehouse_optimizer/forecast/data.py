"""Daily demand datasets: real Online Retail II data, a synthetic generator, the M5 loader.

All sources produce the same long format, one row per (date, series):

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

Online Retail II source (default, real data shipped with the package)
    Real invoice lines of a UK online retailer of gifts and homeware (UCI
    Machine Learning Repository, dataset 502, CC BY 4.0, Chen 2019,
    https://doi.org/10.24432/C5CG6D), aggregated by
    ``scripts/build_online_retail.py`` into the number of product lines
    invoiced per day, split in two series: ``united_kingdom`` (about 92 % of
    the lines) and ``international`` (every other country). An invoice line is
    one line a picker prepares. 2009-12-01 → 2011-12-08 (the extract stops at
    noon on 2011-12-09, a partial day that is dropped). The aggregate weighs
    about 40 kB, so it is included instead of downloaded. The calendar
    (England and Wales bank holidays, closed on Saturdays, Easter Sunday and
    the year-end break) is rebuilt in code: it is known in advance.

Synthetic source (option, no download needed)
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
from typing import Literal, cast

import numpy as np
import pandas as pd

from warehouse_optimizer.paths import PROJECT_ROOT

CALENDAR_COLUMNS: tuple[str, ...] = ("is_open", "is_holiday", "is_promo", "event")
DATASET_COLUMNS: tuple[str, ...] = ("date", "series_id", "y", *CALENDAR_COLUMNS)

type Source = Literal["online_retail", "synthetic", "m5"]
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


def easter_sunday(year: int) -> date:
    """Easter Sunday (Gregorian calendar, anonymous "Meeus/Jones/Butcher" algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


def french_public_holidays(year: int) -> frozenset[date]:
    """Return the 11 French public holidays (metropolitan France) of ``year``."""
    if year < 1583:
        raise ValueError("calendrier grégorien uniquement (année >= 1583)")
    easter = easter_sunday(year)
    movable = {easter + timedelta(days=offset) for offset in (1, 39, 50)}
    fixed = {date(year, m, d) for m, d in _FIXED_HOLIDAYS}
    return frozenset(fixed | movable)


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
DEFAULT_M5_DIR = PROJECT_ROOT / "data" / "raw" / "m5"
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "processed"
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
        return cast(pd.Timestamp, pd.Timestamp(self.history["date"].max()))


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
    sales_file = find_m5_sales_file(raw_dir)
    cache_file = None
    if cache_dir is not None and sales_file is not None:
        # The cache name contains the source file: a new download never reuses a stale cache.
        cache_file = cache_dir / f"m5_{level}_{sales_file.stem}.csv.gz"
    if (
        cache_file is not None
        and sales_file is not None
        and cache_file.is_file()
        and cache_file.stat().st_mtime >= sales_file.stat().st_mtime
    ):
        full = pd.read_csv(
            cache_file, parse_dates=["date"], keep_default_na=False, na_values={"y": [""]}
        )
    else:
        sales_path = sales_file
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


# ---------------------------------------------------------------------------
# Online Retail II (real data, default source)
# ---------------------------------------------------------------------------

ONLINE_RETAIL_FILE = Path(__file__).resolve().parent / "datasets" / "online_retail_ii_daily.csv"
ONLINE_RETAIL_HOME_SERIES = "united_kingdom"
ONLINE_RETAIL_EXPORT_SERIES = "international"
_ONLINE_RETAIL_HOME_COUNTRY = "United Kingdom"
_ONLINE_RETAIL_COLUMNS = ("Invoice", "StockCode", "Quantity", "InvoiceDate", "Price", "Country")
# Invoices are 6 digits; "C…" are cancellations and "A…" bad-debt adjustments.
_INVOICE_PATTERN = r"^\d{6}$"
# Products start with 5 digits; POST, DOT, M, BANK CHARGES… are not picked.
_PRODUCT_PATTERN = r"^\d{5}"

# England and Wales bank holidays (source: gov.uk), including the substitute days
# and the one-off holidays of 2011 (royal wedding) and 2012 (Diamond Jubilee).
ENGLAND_BANK_HOLIDAYS: frozenset[date] = frozenset(
    date.fromisoformat(d)
    for d in (
        "2009-01-01", "2009-04-10", "2009-04-13", "2009-05-04", "2009-05-25", "2009-08-31",
        "2009-12-25", "2009-12-28",
        "2010-01-01", "2010-04-02", "2010-04-05", "2010-05-03", "2010-05-31", "2010-08-30",
        "2010-12-27", "2010-12-28",
        "2011-01-03", "2011-04-22", "2011-04-25", "2011-04-29", "2011-05-02", "2011-05-30",
        "2011-08-29", "2011-12-26", "2011-12-27",
        "2012-01-02", "2012-04-06", "2012-04-09", "2012-05-07", "2012-06-04", "2012-06-05",
        "2012-08-27", "2012-12-25", "2012-12-26",
    )
)  # fmt: skip
ONLINE_RETAIL_CALENDAR_YEARS = range(2009, 2013)


def _year_end_reopening(year: int) -> date:
    """First weekday after 1 January that is not a bank holiday (the break ends the day before)."""
    day = date(year, 1, 2)
    while day.weekday() >= 5 or day in ENGLAND_BANK_HOLIDAYS:
        day += timedelta(days=1)
    return day


def online_retail_is_open(day: date) -> bool:
    """Working days of the Online Retail II warehouse, as observed in its history.

    Closed on Saturdays, bank holidays, Easter Sunday and during the year-end break
    (24 December until the first working weekday of January). Open on Sundays.
    """
    if day.year not in ONLINE_RETAIL_CALENDAR_YEARS:
        raise ValueError(f"calendrier Online Retail connu de 2009 à 2012 seulement : {day}")
    if day.weekday() == 5 or day in ENGLAND_BANK_HOLIDAYS or day == easter_sunday(day.year):
        return False
    in_break = (day.month == 12 and day.day >= 24) or (
        day.month == 1 and day < _year_end_reopening(day.year)
    )
    return not in_break


def online_retail_calendar(dates: Sequence[date], series_ids: Sequence[str]) -> pd.DataFrame:
    """Calendar columns (no ``y``) of the Online Retail II warehouse for the given days."""
    is_open = np.array([online_retail_is_open(d) for d in dates], dtype=np.int64)
    is_holiday = np.array([d in ENGLAND_BANK_HOLIDAYS for d in dates], dtype=np.int64)
    frames = [
        pd.DataFrame(
            {
                "date": pd.to_datetime(list(dates)).astype("datetime64[ns]"),
                "series_id": sid,
                "is_open": is_open,
                "is_holiday": is_holiday,
                "is_promo": 0.0,  # no promotion data in the source
                "event": "",
            }
        )
        for sid in sorted(series_ids)
    ]
    return pd.concat(frames, ignore_index=True)


def aggregate_online_retail(transactions: pd.DataFrame) -> pd.DataFrame:
    """Daily product lines to pick per series, from the raw Online Retail II transactions.

    Keeps the invoice lines of real sales (6-digit invoice, positive quantity and
    price, product stock code) and counts them per day: ``united_kingdom`` or
    ``international``. Every day between the first and the last *complete* day is
    present (0 when nothing was invoiced). The last day of the extract is partial,
    so it is dropped.

    Returns a frame with ``date`` (``YYYY-MM-DD`` strings), ``series_id`` and ``y``
    (int), sorted by series then date.
    """
    missing = set(_ONLINE_RETAIL_COLUMNS) - set(transactions.columns)
    if missing:
        raise ValueError(f"colonnes manquantes : {', '.join(sorted(missing))}")
    invoice = transactions["Invoice"].astype(str)
    stock = transactions["StockCode"].astype(str)
    keep = (
        invoice.str.match(_INVOICE_PATTERN)
        & stock.str.match(_PRODUCT_PATTERN)
        & (transactions["Quantity"] > 0)
        & (transactions["Price"] > 0)
    )
    lines = transactions.loc[keep]
    if lines.empty:
        raise ValueError("aucune ligne de vente exploitable")
    day = pd.to_datetime(lines["InvoiceDate"]).dt.normalize()
    is_home = lines["Country"].astype(str) == _ONLINE_RETAIL_HOME_COUNTRY
    series = np.where(is_home, ONLINE_RETAIL_HOME_SERIES, ONLINE_RETAIL_EXPORT_SERIES)
    counts = pd.DataFrame({"date": day, "series_id": series}).value_counts()
    days = pd.date_range(day.min(), day.max() - pd.Timedelta(days=1), freq="D")
    ids = sorted([ONLINE_RETAIL_HOME_SERIES, ONLINE_RETAIL_EXPORT_SERIES])
    grid = pd.MultiIndex.from_product([days, ids], names=["date", "series_id"])
    y = counts.reindex(grid, fill_value=0).astype(np.int64)
    out = y.rename("y").reset_index().sort_values(["series_id", "date"], ignore_index=True)
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return out.loc[:, ["date", "series_id", "y"]]


def load_online_retail(path: Path = ONLINE_RETAIL_FILE) -> Dataset:
    """Load the daily Online Retail II aggregate plus its calendar until the end of 2012.

    Raises:
        FileNotFoundError: if the aggregate is missing (French hint).
        ValueError: if the file does not have the expected columns.
    """
    if not path.is_file():
        msg = (
            f"Agrégat Online Retail II absent ({path}) : lancez "
            "`uv run --extra retail python scripts/build_online_retail.py`."
        )
        raise FileNotFoundError(msg)
    raw = pd.read_csv(path, parse_dates=["date"], dtype={"series_id": "str"})
    if set(raw.columns) != {"date", "series_id", "y"}:
        raise ValueError(f"{path} doit contenir les colonnes date, series_id, y")
    first = pd.Timestamp(raw["date"].min()).date()
    last_year = ONLINE_RETAIL_CALENDAR_YEARS[-1]
    all_days = [
        first + timedelta(days=k) for k in range((date(last_year, 12, 31) - first).days + 1)
    ]
    calendar = online_retail_calendar(all_days, raw["series_id"].unique().tolist())
    raw["date"] = raw["date"].astype("datetime64[ns]")
    raw["y"] = raw["y"].astype(np.float64)
    history = calendar.merge(raw, on=["date", "series_id"], how="inner")
    history = history.loc[:, list(DATASET_COLUMNS)].sort_values(["series_id", "date"])
    return Dataset("online_retail", history.reset_index(drop=True), calendar)


def load_dataset(
    source: Source = "online_retail",
    *,
    seed: int = SYNTHETIC_SEED,
    start: date = SYNTHETIC_START,
    days: int = SYNTHETIC_DAYS,
    m5_dir: Path = DEFAULT_M5_DIR,
    m5_level: M5Level = "store",
    cache_dir: Path | None = DEFAULT_CACHE_DIR,
    online_retail_file: Path = ONLINE_RETAIL_FILE,
) -> Dataset:
    """Load a dataset by source name (``"online_retail"`` by default, ``"synthetic"``, ``"m5"``)."""
    if source == "online_retail":
        return load_online_retail(online_retail_file)
    if source == "synthetic":
        return load_synthetic(start, days, seed)
    if source == "m5":
        return load_m5(m5_dir, m5_level, cache_dir)
    raise ValueError(f"unknown source: {source!r} (expected 'online_retail', 'synthetic' or 'm5')")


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
