"""Exact TSP by dynamic programming (Held-Karp), O(n² · 2ⁿ).

Only usable for small orders (n ≤ 12 picks); it serves as a ground truth to measure how
far OR-Tools and the heuristics are from the optimum.
"""

from __future__ import annotations

import time

import numpy as np

from warehouse_optimizer.routing.base import Route, RoutingProblem

MAX_EXACT_SIZE = 12


def held_karp(matrix: np.ndarray) -> tuple[float, list[int]]:
    """Optimal closed tour from node 0; returns (length, visiting order of nodes 1..n-1)."""
    n = len(matrix)
    if n > MAX_EXACT_SIZE + 1:
        raise ValueError(f"Held-Karp limité à {MAX_EXACT_SIZE} prélèvements (reçu {n - 1})")
    if n <= 1:
        return 0.0, []
    m = n - 1  # nodes 1..m, encoded as bits 0..m-1
    full = 1 << m
    cost = np.full((full, m), np.inf)
    parent = np.full((full, m), -1, dtype=np.int64)
    for j in range(m):
        cost[1 << j, j] = matrix[0, j + 1]
    bits = 1 << np.arange(m)
    for subset in range(1, full):
        outside = (subset & bits) == 0
        if not outside.any():
            continue
        ks = np.nonzero(outside)[0]
        nxt = subset | bits[ks]
        for j in np.nonzero(~outside)[0]:
            base = cost[subset, j]
            if not np.isfinite(base):
                continue
            candidate = base + matrix[j + 1, ks + 1]
            better = candidate < cost[nxt, ks]
            cost[nxt[better], ks[better]] = candidate[better]
            parent[nxt[better], ks[better]] = j
    last_costs = cost[full - 1] + matrix[1:, 0]
    j = int(np.argmin(last_costs))
    best = float(last_costs[j])
    order: list[int] = []
    subset = full - 1
    while j != -1:
        order.append(j + 1)
        prev = int(parent[subset, j])
        subset &= ~(1 << j)
        j = prev
    return best, order[::-1]


def solve_exact(problem: RoutingProblem) -> Route:
    t0 = time.perf_counter()
    _, nodes = held_karp(problem.matrix)
    return problem.route_from_sequence("exact", [i - 1 for i in nodes], t0)
