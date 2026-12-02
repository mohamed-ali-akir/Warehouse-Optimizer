from pathlib import Path

import pytest

from warehouse_optimizer.warehouse.layout import Point, Warehouse
from warehouse_optimizer.warehouse.orders import OrderGenerator
from warehouse_optimizer.warehouse.visualize import RouteDrawing, plot_plan


def test_png_plan_with_picks_and_routes(small_warehouse: Warehouse, tmp_path: Path) -> None:
    order = OrderGenerator(small_warehouse, seed=1).generate(1)[0]
    picks = order.locations(small_warehouse)
    path = [small_warehouse.depot, *(Point(p.x, p.y) for p in picks), small_warehouse.depot]
    out = plot_plan(
        small_warehouse,
        tmp_path / "sub" / "plan.png",
        picks=picks,
        routes=[RouteDrawing("naïf", path, "#f47230"), RouteDrawing("optimisé", path)],
    )
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_svg_plan_without_picks(small_warehouse: Warehouse, tmp_path: Path) -> None:
    out = plot_plan(small_warehouse, tmp_path / "plan.svg", title="Plan")
    content = out.read_text(encoding="utf-8")
    assert "<svg" in content


def test_unsupported_format(small_warehouse: Warehouse, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="format"):
        plot_plan(small_warehouse, tmp_path / "plan.jpg")
