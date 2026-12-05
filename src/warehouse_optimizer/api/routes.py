"""HTTP endpoints. The settings come from ``app.state.settings`` (see :func:`create_app`)."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from warehouse_optimizer import __version__
from warehouse_optimizer.api.schemas import (
    BenchmarksResponse,
    ErrorResponse,
    ForecastOptions,
    ForecastRequest,
    HealthResponse,
    MethodName,
    OptimizeRouteRequest,
    OptimizeRouteResponse,
    OrderLineOut,
    OrderOut,
    PickOut,
    PointOut,
    RouteOut,
    SourceName,
    WarehouseLayout,
)
from warehouse_optimizer.api.settings import Settings
from warehouse_optimizer.forecast import service as forecast_service
from warehouse_optimizer.forecast.config import default_config
from warehouse_optimizer.forecast.service import ForecastResult, UnknownSeriesError
from warehouse_optimizer.paths import resolve
from warehouse_optimizer.routing import METHOD_LABELS, Route, RoutingProblem
from warehouse_optimizer.routing.naive import solve_naive
from warehouse_optimizer.routing.ortools_tsp import solve_ortools
from warehouse_optimizer.routing.sshape import solve_sshape
from warehouse_optimizer.warehouse.layout import Location, Warehouse
from warehouse_optimizer.warehouse.orders import Order, OrderGenerator

router = APIRouter()
logger = logging.getLogger("warehouse_optimizer.api")

#: Models are trained for a few horizon tiers only, so that the forecast cache stays small
#: (3 models x 3 sources x 5 tiers) and a client cannot force a retraining per request.
HORIZON_TIERS: tuple[int, ...] = (7, 14, 28, 42, 60)
M5_MISSING = "Jeu M5 non disponible sur ce serveur : utilisez source=online_retail."
BUSY = "Serveur occupé : trop de calculs en cours, réessayez dans quelques secondes."
BUSY_RETRY_AFTER_S = 5


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


def compute_slot(request: Request) -> Iterator[None]:
    """Hold one of the ``max_concurrent_computations`` slots for a CPU-bound request.

    Without a free slot the request is refused at once (503 + ``Retry-After``) instead of
    queuing in the thread pool, where it would also delay ``/health`` (OWASP A06 / A10).
    """
    slots: threading.BoundedSemaphore = request.app.state.compute_slots
    if not slots.acquire(blocking=False):
        logger.warning("compute slots busy", extra={"path": request.url.path})
        raise HTTPException(503, BUSY, headers={"Retry-After": str(BUSY_RETRY_AFTER_S)})
    try:
        yield
    finally:
        slots.release()


ComputeSlot = Depends(compute_slot)


@lru_cache(maxsize=4)
def load_warehouse(path: str) -> Warehouse:
    return Warehouse.from_yaml(resolve(path))


@lru_cache(maxsize=512)
def _order(path: str, seed: int, index: int) -> Order:
    return OrderGenerator(load_warehouse(path), seed=seed).generate(index)[-1]


def _read_json(path: Path) -> dict[str, Any] | None:
    """Parsed JSON object, or None if the file is missing, unreadable or not an object."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _order_out(order: Order, wh: Warehouse) -> OrderOut:
    return OrderOut(
        id=order.id,
        n_lines=len(order.lines),
        n_aisles=len({loc.aisle for loc in order.locations(wh)}),
        lines=[
            OrderLineOut(sku=li.sku, location_id=li.location_id, quantity=li.quantity)
            for li in order.lines
        ],
    )


def _route_out(route: Route, naive: float | None) -> RouteOut:
    gain = None if naive is None else (0.0 if naive == 0 else 100 * (1 - route.distance_m / naive))
    return RouteOut(
        method=cast("MethodName", route.method),
        label=METHOD_LABELS[route.method],
        distance_m=round(route.distance_m, 2),
        compute_time_ms=round(route.compute_time_ms, 3),
        gain_vs_naive_pct=None if gain is None else round(gain, 2),
        sequence=list(route.sequence),
        path=[PointOut(x_m=p.x, y_m=p.y) for p in route.path],
    )


def wh(settings: Settings) -> Warehouse:
    return load_warehouse(str(settings.warehouse_config))


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Système"],
    summary="Sonde de santé",
    description="Utilisée par Docker et Azure Container Apps (liveness / readiness).",
)
def health(request: Request, settings: SettingsDep) -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(
        version=__version__,
        uptime_s=round(time.monotonic() - request.app.state.started, 1),
        warehouse=wh(settings).config.name,
    )


@router.get(
    "/warehouse",
    response_model=WarehouseLayout,
    tags=["Entrepôt"],
    summary="Plan de l'entrepôt",
    description="Géométrie de l'entrepôt simulé, pour dessiner le plan.",
)
def warehouse_layout(settings: SettingsDep) -> WarehouseLayout:
    """Warehouse geometry."""
    return WarehouseLayout.model_validate(wh(settings).to_dict())


@router.get(
    "/orders/sample",
    response_model=list[OrderOut],
    tags=["Entrepôt"],
    summary="Commandes d'exemple",
    description="Les `count` premières commandes simulées pour une graine donnée.",
)
def sample_orders(
    settings: SettingsDep,
    count: Annotated[int, Query(ge=1, le=100)] = 20,
    seed: Annotated[int, Query(ge=0, le=10_000)] = 42,
) -> list[OrderOut]:
    """First ``count`` simulated orders."""
    warehouse = wh(settings)
    return [_order_out(o, warehouse) for o in OrderGenerator(warehouse, seed).generate(count)]


@router.post(
    "/optimize-route",
    response_model=OptimizeRouteResponse,
    tags=["Routage"],
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    dependencies=[ComputeSlot],
    summary="Optimise le trajet d'une commande",
    description=(
        "Calcule le trajet de chaque méthode demandée (ordre de la commande, S-shape, "
        "OR-Tools). La commande est soit une commande simulée (`order_id`, `seed`), soit une "
        "liste d'emplacements (`location_ids`). Les distances respectent les allées : un "
        "préparateur ne traverse jamais un rayonnage."
    ),
)
def optimize_route(body: OptimizeRouteRequest, settings: SettingsDep) -> OptimizeRouteResponse:
    """Route one order with every requested method."""
    warehouse = wh(settings)
    order_id: str | None = None
    locations: list[Location]
    if body.order_id is not None:
        index = int(body.order_id.split("-")[1])
        if not 1 <= index <= settings.max_order_index:
            raise HTTPException(404, f"commande inconnue : {body.order_id}")
        order = _order(str(settings.warehouse_config), body.seed, index)
        order_id = order.id
        locations = order.locations(warehouse)
    else:
        ids = list(dict.fromkeys(body.location_ids or []))  # de-duplicate, keep order
        if len(ids) > settings.max_locations:
            raise HTTPException(422, f"au plus {settings.max_locations} emplacements")
        unknown = [i for i in ids if i not in warehouse.locations_by_id]
        if unknown:
            raise HTTPException(422, f"emplacements inconnus : {', '.join(unknown[:10])}")
        locations = [warehouse.location(i) for i in ids]

    problem = RoutingProblem(warehouse, locations)
    time_limit = body.time_limit_ms or settings.default_time_limit_ms
    solvers = {
        "naive": lambda: solve_naive(problem),
        "sshape": lambda: solve_sshape(problem),
        "ortools": lambda: solve_ortools(problem, time_limit),
    }
    routes = {m: solvers[m]() for m in dict.fromkeys(body.methods)}
    naive = routes["naive"].distance_m if "naive" in routes else None
    best = min(routes.values(), key=lambda r: r.distance_m)
    return OptimizeRouteResponse(
        order_id=order_id,
        picks=[
            PickOut(location_id=loc.id, aisle=loc.aisle, side=loc.side, x_m=loc.x, y_m=loc.y)
            for loc in locations
        ],
        routes={m: _route_out(r, naive) for m, r in routes.items()},
        best_method=cast("MethodName", best.method),
    )


@router.get(
    "/forecast/options",
    response_model=ForecastOptions,
    tags=["Prévision"],
    responses={503: {"model": ErrorResponse}},
    summary="Options de prévision",
    description="Séries, modèles et paramètres disponibles pour `POST /forecast`.",
)
def forecast_options(source: SourceName = "online_retail") -> ForecastOptions:
    """Available series and models."""
    try:
        series = forecast_service.list_series(source)
    except FileNotFoundError as exc:
        logger.warning("m5 unavailable", extra={"error": str(exc)})
        raise HTTPException(503, M5_MISSING) from exc
    return ForecastOptions(
        source=source,
        series=series,
        models=forecast_service.list_models(),
        max_horizon_days=forecast_service.MAX_HORIZON_DAYS,
        default_staffing=default_config().staffing,
    )


def training_horizon(horizon_days: int) -> int:
    """Smallest horizon tier covering ``horizon_days``."""
    return next(t for t in HORIZON_TIERS if t >= horizon_days)


@router.post(
    "/forecast",
    response_model=ForecastResult,
    tags=["Prévision"],
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    dependencies=[ComputeSlot],
    summary="Prévoit la demande et l'effectif",
    description=(
        "Prévoit la demande (lignes de commande par jour) et le nombre de préparateurs "
        "nécessaires. Le modèle est entraîné sur tout l'historique disponible pour un horizon "
        "standard (7, 14, 28, 42 ou 60 jours) et la réponse est tronquée à `horizon_days` ; "
        "`backtest` donne l'erreur mesurée sur les dernières semaines (validation temporelle)."
    ),
)
def forecast(body: ForecastRequest) -> ForecastResult:
    """Forecast demand and staffing (unexpected errors are left to the 500 handler)."""
    trained = training_horizon(body.horizon_days)
    try:
        result = forecast_service.run_forecast(
            body.series_id,
            trained,
            body.model,
            staffing_params=body.staffing,
            source=body.source,
            history_days=body.history_days,
        )
    except UnknownSeriesError as exc:
        raise HTTPException(404, f"série inconnue : {body.series_id}") from exc
    except FileNotFoundError as exc:
        logger.warning("m5 unavailable", extra={"error": str(exc)})
        raise HTTPException(503, M5_MISSING) from exc
    return result.model_copy(
        update={"horizon_days": body.horizon_days, "forecast": result.forecast[: body.horizon_days]}
    )


@router.get(
    "/benchmarks",
    response_model=BenchmarksResponse,
    tags=["Résultats"],
    responses={404: {"model": ErrorResponse}},
    summary="Résultats des benchmarks",
    description="Résultats sauvegardés du benchmark de routage et de l'évaluation des prévisions.",
)
def benchmarks(settings: SettingsDep) -> BenchmarksResponse:
    """Saved benchmark results."""
    results = resolve(settings.results_dir)
    routing = _read_json(results / "benchmark.json")
    forecast = _read_json(results / "forecast_metrics.json")
    if routing is None and forecast is None:
        raise HTTPException(404, "aucun résultat : lancez `make benchmark` et `make forecast-eval`")
    return BenchmarksResponse(routing=routing, forecast=forecast)
