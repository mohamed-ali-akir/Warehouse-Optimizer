"""Common types of the routing methods."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from warehouse_optimizer.routing.distance import (
    Stop,
    distance_matrix,
    path_length,
    sequence_path,
    stops_for,
)
from warehouse_optimizer.warehouse.layout import Location, Point, Warehouse

Method = Literal["naive", "sshape", "ortools"]
METHODS: tuple[Method, ...] = ("naive", "sshape", "ortools")
METHOD_LABELS: dict[str, str] = {
    "naive": "Naïf (ordre de la commande)",
    "sshape": "S-shape (heuristique)",
    "ortools": "OR-Tools (TSP)",
    "exact": "Optimum exact (Held-Karp)",
}


@dataclass(frozen=True, slots=True)
class Route:
    """A picking tour starting and ending at the depot.

    ``sequence`` lists the indices (0-based) of the order's locations in visiting order.
    ``path`` is the polyline actually walked, ``distance_m`` its length.
    """

    method: str
    sequence: tuple[int, ...]
    path: tuple[Point, ...]
    distance_m: float
    compute_time_ms: float


class RoutingProblem:
    """Locations of one tour, with the depot at index 0 of ``stops`` and ``matrix``."""

    def __init__(self, warehouse: Warehouse, locations: Sequence[Location]) -> None:
        self.warehouse = warehouse
        self.locations = list(locations)
        self.stops: list[Stop] = stops_for(warehouse, self.locations)
        self.matrix = distance_matrix(warehouse, self.stops)

    @property
    def size(self) -> int:
        return len(self.locations)

    def route_from_sequence(self, method: str, sequence: Sequence[int], t0: float) -> Route:
        """Build a route that walks shortest paths between consecutive picks.

        ``sequence`` is 0-based over the locations; ``t0`` is the ``perf_counter`` start time.
        """
        stop_seq = [i + 1 for i in sequence]
        path = sequence_path(self.warehouse, self.stops, stop_seq)
        elapsed = (time.perf_counter() - t0) * 1000
        return Route(method, tuple(sequence), tuple(path), path_length(path), elapsed)


Solver = Callable[[RoutingProblem], Route]
