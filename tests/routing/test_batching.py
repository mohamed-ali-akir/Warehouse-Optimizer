import pytest

from warehouse_optimizer.routing.batching import batch_locations, batch_orders
from warehouse_optimizer.warehouse.layout import Warehouse
from warehouse_optimizer.warehouse.orders import Order, OrderGenerator, OrderLine


@pytest.fixture
def orders(default_warehouse: Warehouse) -> list[Order]:
    return OrderGenerator(default_warehouse, seed=4).generate(30)


@pytest.mark.parametrize("strategy", ["fcfs", "seed"])
def test_every_order_in_exactly_one_batch(
    default_warehouse: Warehouse, orders: list[Order], strategy: str
) -> None:
    batches = batch_orders(default_warehouse, orders, 4, strategy)  # type: ignore[arg-type]
    flat = [o.id for b in batches for o in b]
    assert sorted(flat) == sorted(o.id for o in orders)
    assert all(1 <= len(b) <= 4 for b in batches)
    assert len(batches) == 8  # ceil(30 / 4)


def test_fcfs_keeps_arrival_order(default_warehouse: Warehouse, orders: list[Order]) -> None:
    batches = batch_orders(default_warehouse, orders, 3, "fcfs")
    assert [o.id for o in batches[0]] == [o.id for o in orders[:3]]


def test_seed_batches_visit_fewer_aisles(default_warehouse: Warehouse) -> None:
    orders = OrderGenerator(default_warehouse, seed=8).generate(200)

    def aisles(batch: list[Order]) -> int:
        return len({loc.aisle for loc in batch_locations(default_warehouse, batch)})

    fcfs = sum(aisles(b) for b in batch_orders(default_warehouse, orders, 4, "fcfs"))
    seed = sum(aisles(b) for b in batch_orders(default_warehouse, orders, 4, "seed"))
    assert seed < fcfs


def test_shared_location_visited_once(default_warehouse: Warehouse) -> None:
    loc = default_warehouse.slotting["SKU-0001"].id
    a = Order("A", (OrderLine("SKU-0001", loc, 1),))
    b = Order("B", (OrderLine("SKU-0001", loc, 2),))
    assert len(batch_locations(default_warehouse, [a, b])) == 1


def test_invalid_parameters(default_warehouse: Warehouse, orders: list[Order]) -> None:
    with pytest.raises(ValueError, match="max_orders"):
        batch_orders(default_warehouse, orders, 0)
    with pytest.raises(ValueError, match="stratégie"):
        batch_orders(default_warehouse, orders, 2, "random")  # type: ignore[arg-type]
