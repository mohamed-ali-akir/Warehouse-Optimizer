"""Realistic order generator.

* The number of lines of an order follows a shifted geometric law (many small orders,
  a long tail of large ones), clipped to ``[min_lines, max_lines]``.
* Each line is a distinct SKU drawn according to its popularity (rank-size Pareto law),
  so a few best sellers appear in most orders.
* Lines are shuffled: the "order sequence" is the order in which the customer entered
  the lines, which is the naive picking sequence.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from warehouse_optimizer.warehouse.layout import Location, Warehouse

#: Fixed width of order ids, so that ids never depend on how many orders are generated.
ORDER_ID_DIGITS = 6


@dataclass(frozen=True, slots=True)
class OrderLine:
    sku: str
    location_id: str
    quantity: int


@dataclass(frozen=True, slots=True)
class Order:
    id: str
    lines: tuple[OrderLine, ...]

    @property
    def location_ids(self) -> list[str]:
        """Location ids in the order sequence (naive picking sequence)."""
        return [line.location_id for line in self.lines]

    def locations(self, warehouse: Warehouse) -> list[Location]:
        return [warehouse.location(loc_id) for loc_id in self.location_ids]


class OrderGenerator:
    """Deterministic generator: the same seed always yields the same orders.

    Orders are drawn one after the other from a single random stream, so the first
    ``n`` orders of ``generate(m)`` (m > n) are identical to ``generate(n)``.
    """

    def __init__(self, warehouse: Warehouse, seed: int = 42) -> None:
        self.warehouse = warehouse
        self.seed = seed

    def _line_count(self, rng: np.random.Generator) -> int:
        cfg = self.warehouse.config.orders
        if cfg.mean_lines <= cfg.min_lines:
            return cfg.min_lines
        # Shifted geometric law: min_lines + Geom(p) - 1 has mean min_lines - 1 + 1/p.
        p = 1.0 / (cfg.mean_lines - cfg.min_lines + 1.0)
        n = cfg.min_lines + int(rng.geometric(p)) - 1
        return int(np.clip(n, cfg.min_lines, cfg.max_lines))

    def iter_orders(self, count: int) -> Iterator[Order]:
        if count < 0:
            raise ValueError("count doit être positif")
        wh = self.warehouse
        rng = np.random.default_rng(self.seed)
        skus = wh.sku_ids
        slotting = wh.slotting
        mean_q = wh.config.orders.mean_quantity
        for i in range(count):
            n_lines = self._line_count(rng)
            picked = rng.choice(len(skus), size=n_lines, replace=False, p=wh.popularity)
            rng.shuffle(picked)
            quantities = rng.geometric(1.0 / mean_q, size=n_lines)
            lines = tuple(
                OrderLine(skus[k], slotting[skus[k]].id, int(q))
                for k, q in zip(picked, quantities, strict=True)
            )
            yield Order(f"CMD-{i + 1:0{ORDER_ID_DIGITS}d}", lines)

    def generate(self, count: int) -> list[Order]:
        return list(self.iter_orders(count))


def sku_line_counts(orders: list[Order]) -> dict[str, int]:
    """Number of order lines per SKU (used to check the Pareto effect)."""
    counts: dict[str, int] = {}
    for order in orders:
        for line in order.lines:
            counts[line.sku] = counts.get(line.sku, 0) + 1
    return counts


def observed_top_share(orders: list[Order], total_skus: int, fraction: float = 0.2) -> float:
    """Share of the order lines carried by the top ``fraction`` of the SKU catalogue."""
    counts = sorted(sku_line_counts(orders).values(), reverse=True)
    total = sum(counts)
    if total == 0:
        return 0.0
    k = max(1, round(fraction * total_skus))
    return sum(counts[:k]) / total
