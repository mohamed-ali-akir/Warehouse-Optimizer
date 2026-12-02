"""Order batching: several orders picked in a single tour.

* ``fcfs`` (first come, first served): consecutive orders are grouped.
* ``seed``: the oldest waiting order is the seed; it is completed with the orders of a
  look-ahead window that share the most aisles with the batch (Jaccard similarity), so
  the tour visits fewer aisles.

The picking cart capacity is modelled as a maximum number of orders per batch.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from warehouse_optimizer.warehouse.layout import Location, Warehouse
from warehouse_optimizer.warehouse.orders import Order

Strategy = Literal["fcfs", "seed"]


def _aisles(order: Order, wh: Warehouse) -> set[int]:
    return {wh.location(loc_id).aisle for loc_id in order.location_ids}


def batch_orders(
    warehouse: Warehouse,
    orders: Sequence[Order],
    max_orders: int = 4,
    strategy: Strategy = "seed",
    window: int = 20,
) -> list[list[Order]]:
    """Group orders into batches of at most ``max_orders`` orders (order of arrival kept)."""
    if max_orders < 1:
        raise ValueError("max_orders doit être >= 1")
    if strategy == "fcfs":
        return [list(orders[i : i + max_orders]) for i in range(0, len(orders), max_orders)]
    if strategy != "seed":
        raise ValueError(f"stratégie inconnue : {strategy}")

    remaining = list(orders)
    aisles = {o.id: _aisles(o, warehouse) for o in orders}
    batches: list[list[Order]] = []
    while remaining:
        seed = remaining.pop(0)
        batch = [seed]
        batch_aisles = set(aisles[seed.id])
        while len(batch) < max_orders and remaining:
            candidates = remaining[:window]

            def score(o: Order, current: set[int] = batch_aisles) -> tuple[float, int]:
                a = aisles[o.id]
                return (-len(a & current) / len(a | current), len(a - current))

            best = min(candidates, key=score)
            remaining.remove(best)
            batch.append(best)
            batch_aisles |= aisles[best.id]
        batches.append(batch)
    return batches


def batch_locations(warehouse: Warehouse, batch: Sequence[Order]) -> list[Location]:
    """Distinct locations to visit for a batch (a location shared by two orders is visited once)."""
    seen: dict[str, Location] = {}
    for order in batch:
        for loc_id in order.location_ids:
            seen.setdefault(loc_id, warehouse.location(loc_id))
    return list(seen.values())
