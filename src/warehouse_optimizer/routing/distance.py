"""Walking distances in a single-block warehouse (racks cannot be crossed).

Two pick points in the **same aisle** are joined straight along the aisle. Otherwise the
picker must leave the aisle through the front or the back cross-aisle:

    d(a, b) = |x_a - x_b| + min(|y_a - y_f| + |y_b - y_f|,   # via the front cross-aisle
                                |y_a - y_b'| + |y_b - y_b'|)   # via the back cross-aisle

where ``y_f`` / ``y_b'`` are the centre lines of the front / back cross-aisles. Using two
different cross-aisles is never shorter (it only adds vertical distance), so this closed
form is the exact shortest path. The depot lies on the front cross-aisle.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from warehouse_optimizer.warehouse.layout import Location, Point, Warehouse

DEPOT_AISLE = -1


@dataclass(frozen=True, slots=True)
class Stop:
    """A point of the route: a pick location or the depot (``aisle == DEPOT_AISLE``)."""

    x: float
    y: float
    aisle: int

    @property
    def point(self) -> Point:
        return Point(self.x, self.y)


def depot_stop(wh: Warehouse) -> Stop:
    return Stop(wh.depot.x, wh.depot.y, DEPOT_AISLE)


def location_stop(loc: Location) -> Stop:
    return Stop(loc.x, loc.y, loc.aisle)


def stops_for(wh: Warehouse, locations: Sequence[Location]) -> list[Stop]:
    """Depot first (index 0), then the locations in the given order."""
    return [depot_stop(wh), *(location_stop(loc) for loc in locations)]


def distance(wh: Warehouse, a: Stop, b: Stop) -> float:
    """Shortest walking distance between two stops (metres)."""
    if a.aisle == b.aisle and a.aisle != DEPOT_AISLE:
        return abs(a.y - b.y)
    via_front = abs(a.y - wh.y_front) + abs(b.y - wh.y_front)
    via_back = abs(a.y - wh.y_back) + abs(b.y - wh.y_back)
    return abs(a.x - b.x) + min(via_front, via_back)


def distance_matrix(wh: Warehouse, stops: Sequence[Stop]) -> np.ndarray:
    """Symmetric matrix of shortest walking distances (vectorised version of :func:`distance`)."""
    x = np.array([s.x for s in stops], dtype=float)
    y = np.array([s.y for s in stops], dtype=float)
    aisle = np.array([s.aisle for s in stops])
    dx = np.abs(x[:, None] - x[None, :])
    dy = np.abs(y[:, None] - y[None, :])
    front = np.abs(y - wh.y_front)
    back = np.abs(y - wh.y_back)
    around = dx + np.minimum(front[:, None] + front[None, :], back[:, None] + back[None, :])
    same_aisle = (aisle[:, None] == aisle[None, :]) & (aisle[:, None] != DEPOT_AISLE)
    matrix: np.ndarray = np.where(same_aisle, dy, around)
    return matrix


def shortest_path(wh: Warehouse, a: Stop, b: Stop) -> list[Point]:
    """Waypoints of a shortest path from ``a`` to ``b`` (axis-aligned segments)."""
    if a.aisle == b.aisle and a.aisle != DEPOT_AISLE:
        return [a.point, b.point]
    via_front = abs(a.y - wh.y_front) + abs(b.y - wh.y_front)
    via_back = abs(a.y - wh.y_back) + abs(b.y - wh.y_back)
    cross_y = wh.y_front if via_front <= via_back else wh.y_back
    return [a.point, Point(a.x, cross_y), Point(b.x, cross_y), b.point]


def path_length(path: Sequence[Point]) -> float:
    """Length of a polyline made of horizontal/vertical segments."""
    total = 0.0
    for p, q in itertools.pairwise(path):
        if p.x != q.x and p.y != q.y:
            raise ValueError(f"segment oblique {p} -> {q} : un trajet ne traverse pas les racks")
        total += abs(p.x - q.x) + abs(p.y - q.y)
    return total


def compact(path: Sequence[Point]) -> list[Point]:
    """Remove consecutive duplicates and collinear intermediate points."""
    out: list[Point] = []
    for p in path:
        if out and out[-1] == p:
            continue
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if (a.x == b.x == p.x) and (a.y - b.y) * (b.y - p.y) >= 0:
                out[-1] = p
                continue
            if (a.y == b.y == p.y) and (a.x - b.x) * (b.x - p.x) >= 0:
                out[-1] = p
                continue
        out.append(p)
    return out


def sequence_path(wh: Warehouse, stops: Sequence[Stop], sequence: Sequence[int]) -> list[Point]:
    """Full path depot -> stops[sequence...] -> depot (``sequence`` indexes ``stops``)."""
    tour = [0, *sequence, 0]
    path: list[Point] = [stops[0].point]
    for i, j in itertools.pairwise(tour):
        path.extend(shortest_path(wh, stops[i], stops[j])[1:])
    return compact(path)


def tour_length(matrix: np.ndarray, sequence: Sequence[int]) -> float:
    """Length of the closed tour 0 -> sequence -> 0 according to ``matrix``."""
    tour = [0, *sequence, 0]
    return float(sum(matrix[i, j] for i, j in itertools.pairwise(tour)))
