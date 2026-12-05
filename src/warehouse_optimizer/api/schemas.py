"""Request / response models of the HTTP API (they define the OpenAPI documentation)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from warehouse_optimizer.forecast.service import MAX_HORIZON_DAYS
from warehouse_optimizer.forecast.staffing import StaffingParams

MethodName = Literal["naive", "sshape", "ortools"]
ModelName = Literal["naive_last_week", "seasonal_mean", "lightgbm"]
SourceName = Literal["online_retail", "synthetic", "m5"]
ALL_METHODS: tuple[MethodName, ...] = ("naive", "sshape", "ortools")


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    uptime_s: float
    warehouse: str


class PointOut(BaseModel):
    x_m: float
    y_m: float


class DepotOut(BaseModel):
    x_m: float
    y_m: float
    label: str


class WarehouseLayout(BaseModel):
    name: str
    width_m: float
    depth_m: float
    aisle_count: int
    aisle_width_m: float
    aisle_length_m: float
    rack_depth_m: float
    bays_per_side: int
    levels: int
    aisle_x_m: list[float]
    y_front_m: float
    y_back_m: float
    y_storage_start_m: float
    y_storage_end_m: float
    depot: DepotOut


class OrderLineOut(BaseModel):
    sku: str
    location_id: str
    quantity: int


class OrderOut(BaseModel):
    id: str
    n_lines: int
    n_aisles: int
    lines: list[OrderLineOut]


class OptimizeRouteRequest(BaseModel):
    """Either an ``order_id`` of the simulated orders, or an explicit list of locations."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"order_id": "CMD-000001", "seed": 42},
                {"location_ids": ["A01-L-03-1", "A05-R-12-2", "A09-L-18-4"]},
            ]
        }
    )

    order_id: str | None = Field(default=None, pattern=r"^CMD-\d{6}$")
    seed: int = Field(default=42, ge=0, le=10_000, description="Graine du générateur de commandes")
    location_ids: list[Annotated[str, Field(max_length=32)]] | None = Field(
        default=None, min_length=1, max_length=500
    )
    methods: list[MethodName] = Field(
        default_factory=lambda: list(ALL_METHODS), min_length=1, max_length=3
    )
    time_limit_ms: int | None = Field(
        default=None, ge=1, le=5000, description="Temps alloué à OR-Tools"
    )

    @model_validator(mode="after")
    def _exactly_one_source(self) -> OptimizeRouteRequest:
        if (self.order_id is None) == (self.location_ids is None):
            raise ValueError("fournir soit order_id, soit location_ids (exactement un des deux)")
        if not self.methods:
            raise ValueError("au moins une méthode est nécessaire")
        return self


class PickOut(BaseModel):
    location_id: str
    aisle: int
    side: Literal["L", "R"]
    x_m: float
    y_m: float


class RouteOut(BaseModel):
    method: MethodName
    label: str
    distance_m: float
    compute_time_ms: float
    gain_vs_naive_pct: float | None = Field(
        description="Gain par rapport au trajet naïf (null si le naïf n'est pas demandé)"
    )
    sequence: list[int] = Field(description="Indices des prélèvements dans l'ordre de visite")
    path: list[PointOut]


class OptimizeRouteResponse(BaseModel):
    order_id: str | None
    picks: list[PickOut]
    routes: dict[str, RouteOut]
    best_method: MethodName


class ForecastRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "series_id": "united_kingdom",
                    "horizon_days": 14,
                    "model": "lightgbm",
                    "staffing": {"lines_per_hour": 120, "hours_per_shift": 7},
                }
            ]
        }
    )

    series_id: str = Field(default="united_kingdom", min_length=1, max_length=64)
    horizon_days: int = Field(default=14, ge=1, le=MAX_HORIZON_DAYS)
    model: ModelName = "lightgbm"
    source: SourceName = "online_retail"
    history_days: int = Field(default=56, ge=7, le=730)
    staffing: StaffingParams | None = Field(
        default=None, description="Hypothèses de productivité (défaut : configs/forecast.yaml)"
    )


class ForecastOptions(BaseModel):
    source: SourceName
    series: list[str]
    models: list[str]
    max_horizon_days: int
    default_staffing: StaffingParams


class BenchmarksResponse(BaseModel):
    routing: dict[str, Any] | None
    forecast: dict[str, Any] | None


class ErrorResponse(BaseModel):
    detail: str
