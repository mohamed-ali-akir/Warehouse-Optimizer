import pytest

from tests.conftest import make_config
from warehouse_optimizer.warehouse.layout import OrdersConfig, Warehouse
from warehouse_optimizer.warehouse.orders import (
    OrderGenerator,
    observed_top_share,
    sku_line_counts,
)


def test_same_seed_same_orders(default_warehouse: Warehouse) -> None:
    a = OrderGenerator(default_warehouse, seed=3).generate(50)
    b = OrderGenerator(default_warehouse, seed=3).generate(50)
    assert a == b


def test_different_seed_different_orders(default_warehouse: Warehouse) -> None:
    a = OrderGenerator(default_warehouse, seed=3).generate(20)
    b = OrderGenerator(default_warehouse, seed=4).generate(20)
    assert a != b


def test_generation_is_prefix_stable(default_warehouse: Warehouse) -> None:
    gen = OrderGenerator(default_warehouse, seed=9)
    assert gen.generate(10) == gen.generate(30)[:10]


def test_orders_respect_bounds_and_slotting(default_warehouse: Warehouse) -> None:
    cfg = default_warehouse.config.orders
    for order in OrderGenerator(default_warehouse, seed=1).generate(300):
        assert cfg.min_lines <= len(order.lines) <= cfg.max_lines
        skus = [line.sku for line in order.lines]
        assert len(skus) == len(set(skus)), "an order never repeats a SKU"
        for line in order.lines:
            assert line.quantity >= 1
            assert default_warehouse.slotting[line.sku].id == line.location_id


def test_mean_line_count_is_close_to_config(default_warehouse: Warehouse) -> None:
    orders = OrderGenerator(default_warehouse, seed=5).generate(2000)
    mean = sum(len(o.lines) for o in orders) / len(orders)
    assert mean == pytest.approx(default_warehouse.config.orders.mean_lines, rel=0.1)


def test_pareto_effect_is_visible_in_orders(default_warehouse: Warehouse) -> None:
    orders = OrderGenerator(default_warehouse, seed=5).generate(1000)
    share = observed_top_share(orders, default_warehouse.config.products.count)
    assert share >= 0.6


def test_order_ids_and_locations(small_warehouse: Warehouse) -> None:
    orders = OrderGenerator(small_warehouse, seed=0).generate(3)
    assert [o.id for o in orders] == ["CMD-000001", "CMD-000002", "CMD-000003"]
    locs = orders[0].locations(small_warehouse)
    assert [loc.id for loc in locs] == orders[0].location_ids


def test_fixed_line_count_when_mean_equals_min() -> None:
    wh = Warehouse(make_config(orders=OrdersConfig(min_lines=3, mean_lines=3, max_lines=5)))
    assert {len(o.lines) for o in OrderGenerator(wh).generate(20)} == {3}


def test_negative_count_rejected(small_warehouse: Warehouse) -> None:
    with pytest.raises(ValueError, match="positif"):
        OrderGenerator(small_warehouse).generate(-1)


def test_helpers_on_empty_input() -> None:
    assert sku_line_counts([]) == {}
    assert observed_top_share([], total_skus=10) == 0.0
