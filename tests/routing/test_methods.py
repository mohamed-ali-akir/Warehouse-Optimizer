import itertools

import numpy as np
import pytest

from warehouse_optimizer.routing import METHODS, RoutingProblem, solve
from warehouse_optimizer.routing.distance import path_length, tour_length
from warehouse_optimizer.routing.exact import MAX_EXACT_SIZE, held_karp, solve_exact
from warehouse_optimizer.routing.naive import solve_naive
from warehouse_optimizer.routing.ortools_tsp import solve_ortools
from warehouse_optimizer.warehouse.layout import Location, Warehouse
from warehouse_optimizer.warehouse.orders import OrderGenerator


def locs(wh: Warehouse, *ids: str) -> list[Location]:
    return [wh.location(i) for i in ids]


def brute_force(matrix: np.ndarray) -> float:
    n = len(matrix)
    return (
        min(tour_length(matrix, list(p)) for p in itertools.permutations(range(1, n)))
        if n > 1
        else 0.0
    )


# --- naive ------------------------------------------------------------------


def test_naive_follows_order_sequence(small_warehouse: Warehouse) -> None:
    problem = RoutingProblem(small_warehouse, locs(small_warehouse, "A02-L-05-1", "A01-L-01-1"))
    route = solve_naive(problem)
    assert route.sequence == (0, 1)
    assert route.distance_m == pytest.approx(tour_length(problem.matrix, [1, 2]))


# --- S-shape ----------------------------------------------------------------


def test_sshape_single_aisle_goes_and_returns(small_warehouse: Warehouse) -> None:
    route = solve(  # one aisle (odd): front -> farthest pick -> front
        "sshape", small_warehouse, locs(small_warehouse, "A02-L-04-1", "A02-R-02-1")
    )
    assert route.distance_m == pytest.approx(6 + 8 + 8 + 6)
    assert route.sequence == (1, 0)  # picked from front to back


def test_sshape_even_number_of_aisles_traverses_them(small_warehouse: Warehouse) -> None:
    route = solve("sshape", small_warehouse, locs(small_warehouse, "A01-L-01-1", "A02-L-05-1"))
    # depot -> A01 front (2) -> back (12) -> A02 back (4) -> front (12) -> depot (6)
    assert route.distance_m == pytest.approx(36)


def test_sshape_odd_number_of_aisles_is_worse_than_optimum(small_warehouse: Warehouse) -> None:
    picks = locs(small_warehouse, "A01-L-01-1", "A02-L-01-1", "A03-L-01-1")
    route = solve("sshape", small_warehouse, picks)
    # 2 + 12 + 4 + 12 (A01 up, A02 down) + 4 + 2 + 2 (A03 return) + 10 back to depot
    assert route.distance_m == pytest.approx(48)
    optimum = solve_exact(RoutingProblem(small_warehouse, picks)).distance_m
    assert optimum == pytest.approx(32)  # S-shape traverses whole aisles needlessly


def test_sshape_picks_aisles_in_alternating_direction(default_warehouse: Warehouse) -> None:
    order = OrderGenerator(default_warehouse, seed=11).generate(1)[0]
    picks = order.locations(default_warehouse)
    route = solve("sshape", default_warehouse, picks)
    assert sorted(route.sequence) == list(range(len(picks)))
    # Aisles are visited in monotonic order (left->right or right->left).
    aisles = [picks[i].aisle for i in route.sequence]
    assert aisles in (sorted(aisles), sorted(aisles, reverse=True))


def test_empty_order_has_zero_distance(small_warehouse: Warehouse) -> None:
    for method in METHODS:
        route = solve(method, small_warehouse, [])
        assert route.distance_m == 0
        assert route.sequence == ()


# --- OR-Tools and exact -------------------------------------------------------


def test_held_karp_matches_brute_force() -> None:
    rng = np.random.default_rng(0)
    for n in range(1, 8):
        pts = rng.random((n, 2)) * 20
        m = np.abs(pts[:, None] - pts[None]).sum(-1)
        length, order = held_karp(m)
        assert length == pytest.approx(brute_force(m))
        assert sorted(order) == list(range(1, n))
        assert tour_length(m, order) == pytest.approx(length)


def test_held_karp_size_limit() -> None:
    with pytest.raises(ValueError, match="limité"):
        held_karp(np.zeros((MAX_EXACT_SIZE + 2, MAX_EXACT_SIZE + 2)))


@pytest.mark.parametrize("seed", range(6))
def test_ortools_finds_the_optimum_on_small_orders(default_warehouse: Warehouse, seed: int) -> None:
    order = OrderGenerator(default_warehouse, seed=seed).generate(1)[0]
    picks = order.locations(default_warehouse)[:8]
    problem = RoutingProblem(default_warehouse, picks)
    route = solve_ortools(problem, time_limit_ms=50)
    assert sorted(route.sequence) == list(range(len(picks)))
    assert route.distance_m == pytest.approx(solve_exact(problem).distance_m, abs=0.01)


def test_ortools_beats_or_ties_heuristics(default_warehouse: Warehouse) -> None:
    for order in OrderGenerator(default_warehouse, seed=21).generate(15):
        picks = order.locations(default_warehouse)
        routes = {m: solve(m, default_warehouse, picks, time_limit_ms=30) for m in METHODS}
        assert routes["ortools"].distance_m <= routes["sshape"].distance_m + 1e-6
        assert routes["ortools"].distance_m <= routes["naive"].distance_m + 1e-6
        for r in routes.values():
            assert r.path[0] == r.path[-1] == default_warehouse.depot
            assert path_length(r.path) == pytest.approx(r.distance_m)


@pytest.mark.parametrize("n", [1, 2])
def test_ortools_trivial_orders(small_warehouse: Warehouse, n: int) -> None:
    picks = locs(small_warehouse, "A01-L-01-1", "A03-L-05-1")[:n]
    route = solve("ortools", small_warehouse, picks)
    assert sorted(route.sequence) == list(range(n))


def test_unknown_method(small_warehouse: Warehouse) -> None:
    with pytest.raises(ValueError, match="inconnue"):
        solve("dijkstra", small_warehouse, [])  # type: ignore[arg-type]  # invalid on purpose
