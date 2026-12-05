"""API settings, read from environment variables prefixed with ``WO_`` (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from warehouse_optimizer.paths import DEFAULT_WAREHOUSE_CONFIG, RESULTS_DIR


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WO_", env_file=".env", extra="ignore")

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"
    warehouse_config: Path = DEFAULT_WAREHOUSE_CONFIG
    results_dir: Path = RESULTS_DIR
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    default_time_limit_ms: int = Field(default=200, ge=1, le=5000)
    max_locations: int = Field(default=200, ge=1)
    max_order_index: int = Field(default=2_000, ge=1)
    #: CPU-bound requests (OR-Tools, LightGBM) running at the same time; beyond, 503 at once.
    max_concurrent_computations: int = Field(default=2, ge=1, le=64)

    @field_validator("log_level", "log_format", mode="before")
    @classmethod
    def _normalise_case(cls, value: object, info: object) -> object:
        if not isinstance(value, str):
            return value
        field = getattr(info, "field_name", "")
        return value.upper() if field == "log_level" else value.lower()

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
