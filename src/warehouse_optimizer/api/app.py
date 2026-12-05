"""Application factory (importing this module has no side effect)."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse

from warehouse_optimizer import __version__
from warehouse_optimizer.api.logging import configure_logging
from warehouse_optimizer.api.routes import load_warehouse, router
from warehouse_optimizer.api.settings import Settings, get_settings

logger = logging.getLogger("warehouse_optimizer.api")

TAGS = [
    {"name": "Système", "description": "Santé du service."},
    {"name": "Entrepôt", "description": "Plan de l'entrepôt simulé et commandes d'exemple."},
    {"name": "Routage", "description": "Optimisation des trajets de préparation."},
    {"name": "Prévision", "description": "Prévision de la demande et besoin en préparateurs."},
    {"name": "Résultats", "description": "Résultats des benchmarks (routage et prévision)."},
]


_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
_PREFIX = re.compile(r"/[A-Za-z0-9_-]{1,32}")


def public_prefix(request: Request) -> str:
    """Path prefix under which a reverse proxy serves the API (``X-Forwarded-Prefix``), or ""."""
    prefix = request.headers.get("x-forwarded-prefix", "")
    return prefix if _PREFIX.fullmatch(prefix) else ""


def add_docs_routes(app: FastAPI) -> None:
    """Swagger UI / ReDoc / schema that work both directly and behind the /api proxy."""

    @app.get("/openapi.json", include_in_schema=False)
    def openapi_schema(request: Request) -> JSONResponse:
        schema: dict[str, Any] = dict(app.openapi())  # cached by FastAPI, copied here
        prefix = public_prefix(request)
        if prefix:
            # "Try it out" must call /api/<endpoint> through the proxy.
            schema["servers"] = [{"url": prefix}]
        return JSONResponse(schema)

    @app.get("/docs", include_in_schema=False)
    def swagger_ui(request: Request) -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url=f"{public_prefix(request)}/openapi.json", title=f"{app.title} — docs"
        )

    @app.get("/redoc", include_in_schema=False)
    def redoc(request: Request) -> HTMLResponse:
        return get_redoc_html(
            openapi_url=f"{public_prefix(request)}/openapi.json", title=f"{app.title} — ReDoc"
        )


async def access_log(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """One structured log line per request, with a request id propagated in ``X-Request-ID``."""
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
    t0 = time.perf_counter()
    context = {"request_id": request_id, "method": request.method, "path": request.url.path}
    try:
        response = await call_next(request)
    except Exception:
        # Never leak internals: generic message, details in the logs (same request id).
        logger.exception("request failed", extra=context)
        response = JSONResponse({"detail": "erreur interne", "request_id": request_id}, 500)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request",
        extra={
            **context,
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - t0) * 1000, 2),
        },
    )
    return response


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Fail fast if the warehouse configuration is invalid.
        wh = load_warehouse(str(settings.warehouse_config))
        logger.info("startup", extra={"warehouse": wh.config.name, "version": __version__})
        yield

    app = FastAPI(
        title="Warehouse Optimizer API",
        version=__version__,
        description=(
            "Optimisation de la préparation de commandes dans un entrepôt **simulé** : "
            "comparaison de trajets (ordre de la commande, S-shape, OR-Tools) et prévision "
            "de la demande traduite en nombre de préparateurs."
        ),
        openapi_tags=TAGS,
        lifespan=lifespan,
        # Served by add_docs_routes so that they also work behind the /api reverse proxy.
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.started = time.monotonic()
    # Bounds CPU-bound work so that a burst of requests cannot starve /health (see routes).
    app.state.compute_slots = threading.BoundedSemaphore(settings.max_concurrent_computations)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
        )
    app.middleware("http")(access_log)
    app.include_router(router)
    add_docs_routes(app)
    return app
