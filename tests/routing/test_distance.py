"""Distances on the small warehouse of conftest.make_config (hand-checkable).

Aisle centre lines x = 2, 6, 10; front cross-aisle y = 1; back cross-aisle y = 13;
bays at y = 3, 5, 7, 9, 11; depot at (0, 1).
"""

import itertools

import numpy as np
import pytest

from warehouse_optimizer.routing.distance import (
    Stop,
    compact,
    depot_stop,
    distance,
    distance_matrix,
    location_stop,
    path_length,
    sequence_path,
    shortest_path,
    tour_length,
)
from warehouse_optimizer.warehouse.layout import Point, Warehouse


def s(wh: Warehouse, loc_id: str) -> Stop:
    return location_stop(wh.location(loc_id))


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("A01-L-01-1", "A01-R-05-2", 8),  # same aisle: straight line, side/level ignored
        ("A01-L-01-1", "A02-L-01-1", 8),  # low picks: via front (2 + 4 + 2)
        ("A01-L-05-1", "A03-R-05-1", 12),  # high picks: via back (2 + 8 + 2)
        ("A01-L-01-1", "A02-L-05-1", 16),  # mixed: both cross-aisles tie (12 + 4)
        ("A02-L-03-1", "A02-L-03-2", 0),  # same bay, other level
    ],
)
def test_hand_computed_distances(
    small_warehouse: Warehouse, a: str, b: str, expected: float
) -> None:
    sa, sb = s(small_warehouse, a), s(small_warehouse, b)
    assert distance(small_warehouse, sa, sb) == pytest.approx(expected)
    assert distance(small_warehouse, sb, sa) == pytest.approx(expected)


def test_depot_distance(small_warehouse: Warehouse) -> None:
    depot = depot_stop(small_warehouse)
    assert distance(small_warehouse, depot, s(small_warehouse, "A02-L-03-1")) == 6 + 6
    assert distance(small_warehouse, depot, depot) == 0


def test_racks_are_never_crossed(small_warehouse: Warehouse) -> None:
    # Two picks facing each other across a rack (A01 right side / A02 left side, same bay)
    # are 4 m apart as the crow flies but the picker must walk around the rack.
    a, b = s(small_warehouse, "A01-R-03-1"), s(small_warehouse, "A02-L-03-1")
    assert distance(small_warehouse, a, b) == 4 + 2 * (7 - 1)


def _all_stops(wh: Warehouse) -> list[Stop]:
    unique = {(loc.x, loc.y, loc.aisle) for loc in wh.locations}
    return [depot_stop(wh), *(Stop(x, y, a) for x, y, a in sorted(unique))]


def test_matrix_properties(small_warehouse: Warehouse) -> None:
    stops = _all_stops(small_warehouse)
    m = distance_matrix(small_warehouse, stops)
    assert np.allclose(m, m.T), "symmetric"
    assert np.allclose(np.diag(m), 0), "zero diagonal"
    xs = np.array([st.x for st in stops])
    ys = np.array([st.y for st in stops])
    manhattan = np.abs(xs[:, None] - xs) + np.abs(ys[:, None] - ys)
    assert np.all(m >= manhattan - 1e-9), "never shorter than Manhattan distance"
    # Triangle inequality: m[i, k] <= m[i, j] + m[j, k] for all i, j, k.
    assert np.all(m[:, None, :] <= m[:, :, None] + m[None, :, :] + 1e-9)


def test_matrix_matches_scalar_distance(small_warehouse: Warehouse) -> None:
    stops = _all_stops(small_warehouse)
    m = distance_matrix(small_warehouse, stops)
    for i, j in itertools.product(range(len(stops)), repeat=2):
        assert m[i, j] == pytest.approx(distance(small_warehouse, stops[i], stops[j]))


def test_shortest_path_walks_only_on_aisles(small_warehouse: Warehouse) -> None:
    wh = small_warehouse
    stops = _all_stops(wh)
    aisle_xs = {wh.aisle_x(i) for i in range(wh.aisle_count)}
    for a, b in itertools.combinations(stops, 2):
        path = shortest_path(wh, a, b)
        assert path_length(path) == pytest.approx(distance(wh, a, b))
        for p, q in itertools.pairwise(path):
            if p.y != q.y:  # vertical move: only inside an aisle
                assert p.x in aisle_xs
            elif p.x != q.x:  # horizontal move: only along a cross-aisle
                assert p.y in {wh.y_front, wh.y_back}


def test_path_length_rejects_oblique_segments() -> None:
    with pytest.raises(ValueError, match="oblique"):
        path_length([Point(0, 0), Point(1, 1)])


def test_compact_keeps_length_and_turns() -> None:
    path = [Point(0, 0), Point(0, 2), Point(0, 2), Point(0, 5), Point(0, 1), Point(3, 1)]
    out = compact(path)
    assert out == [Point(0, 0), Point(0, 5), Point(0, 1), Point(3, 1)]
    assert path_length(out) == path_length(path)


def test_sequence_path_and_tour_length(small_warehouse: Warehouse) -> None:
    wh = small_warehouse
    stops = [depot_stop(wh), s(wh, "A01-L-01-1"), s(wh, "A02-L-05-1")]
    m = distance_matrix(wh, stops)
    assert tour_length(m, [1, 2]) == pytest.approx(4 + 16 + 16)
    path = sequence_path(wh, stops, [1, 2])
    assert path[0] == path[-1] == wh.depot
    assert path_length(path) == pytest.approx(36)
