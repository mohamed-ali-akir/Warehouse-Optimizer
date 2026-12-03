"""S-shape (traversal) heuristic, a classic of manual picking.

The picker enters **every aisle that contains at least one pick and walks it entirely**,
alternating directions (front -> back, then back -> front, ...), visiting the aisles from
one side of the warehouse to the other. When the number of aisles to visit is odd, the
last aisle is entered from the front: the picker walks up to the farthest pick and comes
back. Finally the picker returns to the depot along the front cross-aisle.

This is a *policy*: the walked distance is computed from the S-shaped path itself (full
aisle traversals), not by evaluating the visiting order with shortest paths, which would
underestimate the real S-shape distance.

Both sweeping directions (left -> right and right -> left) are evaluated and the shorter
one is kept, which is what a picker would naturally do given the depot position.
"""

from __future__ import annotations

import time
from collections import defaultdict

from warehouse_optimizer.routing.base import Route, RoutingProblem
from warehouse_optimizer.routing.distance import compact, path_length
from warehouse_optimizer.warehouse.layout import Point


def _sweep(problem: RoutingProblem, aisles: list[int]) -> tuple[list[int], list[Point]]:
    wh = problem.warehouse
    by_aisle: dict[int, list[int]] = defaultdict(list)
    for idx, loc in enumerate(problem.locations):
        by_aisle[loc.aisle].append(idx)

    path: list[Point] = [wh.depot]
    sequence: list[int] = []
    last = len(aisles) - 1
    for k, aisle in enumerate(aisles):
        x = wh.aisle_x(aisle)
        picks = sorted(by_aisle[aisle], key=lambda i: (problem.locations[i].y, i))
        if k % 2 == 0 and k == last:
            # Odd number of aisles: enter from the front, go to the farthest pick, return.
            far = problem.locations[picks[-1]].y
            path += [Point(x, wh.y_front), Point(x, far), Point(x, wh.y_front)]
            sequence += picks
        elif k % 2 == 0:
            path += [Point(x, wh.y_front), Point(x, wh.y_back)]
            sequence += picks
        else:
            path += [Point(x, wh.y_back), Point(x, wh.y_front)]
            sequence += list(reversed(picks))
    path.append(wh.depot)
    return sequence, compact(path)


def solve_sshape(problem: RoutingProblem) -> Route:
    t0 = time.perf_counter()
    if problem.size == 0:
        depot = problem.warehouse.depot
        return Route("sshape", (), (depot,), 0.0, (time.perf_counter() - t0) * 1000)
    aisles = sorted({loc.aisle for loc in problem.locations})
    candidates = [_sweep(problem, aisles), _sweep(problem, aisles[::-1])]
    sequence, path = min(candidates, key=lambda c: path_length(c[1]))
    elapsed = (time.perf_counter() - t0) * 1000
    return Route("sshape", tuple(sequence), tuple(path), path_length(path), elapsed)
