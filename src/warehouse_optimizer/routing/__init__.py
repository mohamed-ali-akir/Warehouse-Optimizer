"""Picker routing: aisle-aware distances and routing methods."""

from __future__ import annotations

from collections.abc import Sequence

from warehouse_optimizer.routing.base import METHOD_LABELS, METHODS, Method, Route, RoutingProblem
from warehouse_optimizer.routing.naive import solve_naive
from warehouse_optimizer.routing.ortools_tsp import DEFAULT_TIME_LIMIT_MS, solve_ortools
from warehouse_optimizer.routing.sshape import solve_sshape
from warehouse_optimizer.warehouse.layout import Location, Warehouse

__all__ = [
    "DEFAULT_TIME_LIMIT_MS",
    "METHODS",
    "METHOD_LABELS",
    "Method",
    "Route",
    "RoutingProblem",
    "solve",
]


def solve(
    method: Method,
    warehouse: Warehouse,
    locations: Sequence[Location],
    time_limit_ms: int = DEFAULT_TIME_LIMIT_MS,
) -> Route:
    """Route one tour with the given method."""
    problem = RoutingProblem(warehouse, locations)
    if method == "naive":
        return solve_naive(problem)
    if method == "sshape":
        return solve_sshape(problem)
    if method == "ortools":
        return solve_ortools(problem, time_limit_ms)
    raise ValueError(f"méthode inconnue : {method}")
