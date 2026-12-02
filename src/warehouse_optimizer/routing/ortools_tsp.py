"""Travelling salesman tour with Google OR-Tools.

The order is a TSP on ``n + 1`` nodes (depot + picks) with the aisle-aware distance
matrix. OR-Tools builds a first solution (*path cheapest arc*: greedy nearest extension)
and then improves it with *guided local search* until the time limit. Distances are given
to the solver in centimetres (integers); the reported distance is recomputed in metres
from the real path.
"""

from __future__ import annotations

import time

import numpy as np
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from warehouse_optimizer.routing.base import Route, RoutingProblem

DEFAULT_TIME_LIMIT_MS = 100


def _solve_sequence(matrix: np.ndarray, time_limit_ms: int) -> list[int]:
    n = len(matrix)
    if n <= 3:  # depot + up to 2 picks: every order has the same length
        return list(range(1, n))
    scaled = np.rint(matrix * 100).astype(np.int64).tolist()
    manager = pywrapcp.RoutingIndexManager(n, 1, 0)
    routing = pywrapcp.RoutingModel(manager)

    def transit(from_index: int, to_index: int) -> int:
        cost: int = scaled[manager.IndexToNode(from_index)][manager.IndexToNode(to_index)]
        return cost

    callback = routing.RegisterTransitCallback(transit)
    routing.SetArcCostEvaluatorOfAllVehicles(callback)
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromMilliseconds(max(1, time_limit_ms))
    solution = routing.SolveWithParameters(params)
    if solution is None:  # pragma: no cover - OR-Tools always finds a TSP solution
        raise RuntimeError("OR-Tools n'a pas trouvé de solution")
    sequence: list[int] = []
    index = solution.Value(routing.NextVar(routing.Start(0)))
    while not routing.IsEnd(index):
        sequence.append(manager.IndexToNode(index))
        index = solution.Value(routing.NextVar(index))
    return sequence


def solve_ortools(problem: RoutingProblem, time_limit_ms: int = DEFAULT_TIME_LIMIT_MS) -> Route:
    t0 = time.perf_counter()
    stop_sequence = _solve_sequence(problem.matrix, time_limit_ms)
    return problem.route_from_sequence("ortools", [i - 1 for i in stop_sequence], t0)
