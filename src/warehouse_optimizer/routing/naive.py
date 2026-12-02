"""Naive baseline: pick the lines in the order they appear in the customer order."""

from __future__ import annotations

import time

from warehouse_optimizer.routing.base import Route, RoutingProblem


def solve_naive(problem: RoutingProblem) -> Route:
    t0 = time.perf_counter()
    return problem.route_from_sequence("naive", range(problem.size), t0)
