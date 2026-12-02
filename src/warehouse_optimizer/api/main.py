"""ASGI entry point: ``uvicorn warehouse_optimizer.api.main:app``.

Interactive documentation: ``/docs`` (Swagger UI) and ``/redoc``; schema: ``/openapi.json``.
Settings come from ``WO_*`` environment variables (see ``.env.example``).
"""

from warehouse_optimizer.api.app import create_app

app = create_app()
