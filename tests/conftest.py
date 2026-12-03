from pathlib import Path

import pytest

from warehouse_optimizer.warehouse.layout import (
    AislesConfig,
    CrossAislesConfig,
    DepotConfig,
    OrdersConfig,
    ProductsConfig,
    RacksConfig,
    Warehouse,
    WarehouseConfig,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def default_warehouse() -> Warehouse:
    return Warehouse.from_yaml(ROOT / "configs" / "warehouse.yaml")


def make_config(**overrides: object) -> WarehouseConfig:
    """Small, hand-checkable warehouse: 3 aisles of 10 m, pitch 4 m, depot at x=0."""
    base: dict[str, object] = {
        "aisles": AislesConfig(count=3, length_m=10, width_m=2),
        "racks": RacksConfig(depth_m=1, bays_per_side=5, levels=2),
        "cross_aisles": CrossAislesConfig(front_width_m=2, back_width_m=2),
        "depot": DepotConfig(x_m=0),
        "products": ProductsConfig(count=50, pareto_alpha=1.0, seed=1),
        "orders": OrdersConfig(min_lines=2, mean_lines=4, max_lines=8),
    }
    base.update(overrides)
    return WarehouseConfig.model_validate(base)


@pytest.fixture
def small_warehouse() -> Warehouse:
    return Warehouse(make_config())
