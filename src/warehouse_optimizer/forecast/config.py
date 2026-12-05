"""Validated forecast configuration (``configs/forecast.yaml``).

Every field has a default, so an empty file (or no file) is a valid configuration.
"""

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from warehouse_optimizer.forecast.data import (
    DEFAULT_CACHE_DIR,
    DEFAULT_M5_DIR,
    SYNTHETIC_DAYS,
    SYNTHETIC_SEED,
    SYNTHETIC_START,
)
from warehouse_optimizer.forecast.models import LightGBMParams
from warehouse_optimizer.forecast.staffing import StaffingParams
from warehouse_optimizer.paths import CONFIG_DIR, PROJECT_ROOT

DEFAULT_CONFIG_PATH = CONFIG_DIR / "forecast.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SyntheticConfig(_Strict):
    """Synthetic data generator."""

    seed: int = SYNTHETIC_SEED
    start: date = Field(default=SYNTHETIC_START, ge=date(1990, 1, 1), le=date(2100, 1, 1))
    days: int = Field(default=SYNTHETIC_DAYS, ge=120, le=20 * 366)


class M5Config(_Strict):
    """Location and aggregation of the M5 dataset."""

    raw_dir: Path = DEFAULT_M5_DIR
    cache_dir: Path = DEFAULT_CACHE_DIR
    level: Literal["store", "category"] = "store"

    @field_validator("raw_dir", "cache_dir")
    @classmethod
    def _from_project_root(cls, value: Path) -> Path:
        """Relative paths are relative to the project root, not to the working directory."""
        return value if value.is_absolute() else PROJECT_ROOT / value


class BacktestConfig(_Strict):
    """Rolling-origin backtest."""

    horizon_days: int = Field(default=14, ge=1, le=90)
    folds: int = Field(default=12, ge=1)
    step_days: int | None = Field(default=None, ge=1)
    min_train_days: int = Field(default=365, ge=28)


class ModelsConfig(_Strict):
    """Model hyper-parameters."""

    seasonal_mean_weeks: int = Field(default=4, ge=1)
    lightgbm: LightGBMParams = LightGBMParams()


class ForecastConfig(_Strict):
    """Root of ``configs/forecast.yaml``."""

    source: Literal["online_retail", "synthetic", "m5"] = "online_retail"
    synthetic: SyntheticConfig = SyntheticConfig()
    m5: M5Config = M5Config()
    backtest: BacktestConfig = BacktestConfig()
    models: ModelsConfig = ModelsConfig()
    staffing: StaffingParams = StaffingParams()


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> ForecastConfig:
    """Read and validate a YAML configuration file.

    Raises:
        FileNotFoundError: if the file does not exist.
        ValueError: if the YAML is malformed or a value is invalid (French message).
    """
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML invalide dans {path} : {exc}") from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path} doit contenir un dictionnaire YAML")
    try:
        return ForecastConfig.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Configuration invalide dans {path} :\n{exc}") from exc


def default_config() -> ForecastConfig:
    """Configuration of ``configs/forecast.yaml`` if present, else the code defaults."""
    if DEFAULT_CONFIG_PATH.is_file():
        return load_config(DEFAULT_CONFIG_PATH)
    return ForecastConfig()
