"""Benchmark of the routing methods on simulated orders.

For every order: distance and compute time of the naive, S-shape and OR-Tools tours.
For small orders (``exact_max_lines``), the exact optimum (Held-Karp) is also computed to
measure the optimality gap. Batching strategies are evaluated with OR-Tools tours.
Orders are processed in parallel (one process per CPU core).
"""

from __future__ import annotations

import multiprocessing
import os
import statistics
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np

from warehouse_optimizer import __version__
from warehouse_optimizer.routing.base import METHOD_LABELS, METHODS, RoutingProblem
from warehouse_optimizer.routing.batching import Strategy, batch_locations, batch_orders
from warehouse_optimizer.routing.exact import MAX_EXACT_SIZE, solve_exact
from warehouse_optimizer.routing.naive import solve_naive
from warehouse_optimizer.routing.ortools_tsp import solve_ortools
from warehouse_optimizer.routing.sshape import solve_sshape
from warehouse_optimizer.warehouse.layout import Warehouse, WarehouseConfig
from warehouse_optimizer.warehouse.orders import Order, OrderGenerator

SIZE_BINS: tuple[tuple[int, int], ...] = (
    (1, 5),
    (6, 10),
    (11, 15),
    (16, 20),
    (21, 30),
    (31, sys.maxsize),
)
#: Tolerance per arc when deciding that a tour is optimal (OR-Tools works in centimetres).
OPTIMAL_TOLERANCE_M = 0.01


@dataclass(frozen=True, slots=True)
class OrderResult:
    order_id: str
    n_lines: int
    n_aisles: int
    distance_m: dict[str, float]
    time_ms: dict[str, float]
    exact_m: float | None = None


@dataclass(slots=True)
class BenchmarkParams:
    orders: int = 1000
    seed: int = 42
    time_limit_ms: int = 100
    exact_max_lines: int = 10
    batch_size: int = 4
    workers: int = field(default_factory=lambda: os.cpu_count() or 1)


_WORKER_WH: Warehouse | None = None


def _init_worker(config: WarehouseConfig) -> None:
    global _WORKER_WH  # noqa: PLW0603 - per-process cache, set once by the pool initializer
    _WORKER_WH = Warehouse(config)


def _worker_wh() -> Warehouse:
    if _WORKER_WH is None:  # pragma: no cover - only reached if the initializer did not run
        raise RuntimeError("worker non initialisé")
    return _WORKER_WH


def route_order(
    wh: Warehouse, order: Order, time_limit_ms: int, exact_max_lines: int
) -> OrderResult:
    locations = order.locations(wh)
    problem = RoutingProblem(wh, locations)
    routes = {
        "naive": solve_naive(problem),
        "sshape": solve_sshape(problem),
        "ortools": solve_ortools(problem, time_limit_ms),
    }
    exact_limit = min(exact_max_lines, MAX_EXACT_SIZE)
    exact = solve_exact(problem).distance_m if problem.size <= exact_limit else None
    return OrderResult(
        order_id=order.id,
        n_lines=len(order.lines),
        n_aisles=len({loc.aisle for loc in locations}),
        distance_m={m: r.distance_m for m, r in routes.items()},
        time_ms={m: r.compute_time_ms for m, r in routes.items()},
        exact_m=exact,
    )


def _route_order_task(args: tuple[Order, int, int]) -> OrderResult:
    order, time_limit_ms, exact_max_lines = args
    return route_order(_worker_wh(), order, time_limit_ms, exact_max_lines)


def _route_batch_task(args: tuple[list[Order], int]) -> float:
    batch, time_limit_ms = args
    wh = _worker_wh()
    return solve_ortools(RoutingProblem(wh, batch_locations(wh, batch)), time_limit_ms).distance_m


def _pct_gain(reference: float, value: float) -> float:
    return 0.0 if reference == 0 else round(100 * (1 - value / reference), 2)


def summarize(results: Sequence[OrderResult]) -> dict[str, Any]:
    """Aggregate per-order results into the benchmark summary."""
    sizes = [r.n_lines for r in results]
    methods: dict[str, dict[str, Any]] = {}
    for m in METHODS:
        dist = np.array([r.distance_m[m] for r in results])
        times = np.array([r.time_ms[m] for r in results])
        methods[m] = {
            "label": METHOD_LABELS[m],
            "mean_distance_m": round(float(dist.mean()), 2),
            "median_distance_m": round(float(np.median(dist)), 2),
            "p95_distance_m": round(float(np.percentile(dist, 95)), 2),
            "total_distance_m": round(float(dist.sum()), 1),
            "mean_time_ms": round(float(times.mean()), 3),
            "p95_time_ms": round(float(np.percentile(times, 95)), 3),
        }
    mean = {m: methods[m]["mean_distance_m"] for m in METHODS}
    by_size = []
    for lo, hi in SIZE_BINS:
        subset = [r for r in results if lo <= r.n_lines <= hi]
        if subset:
            label = f"{lo}+" if hi >= SIZE_BINS[-1][1] else f"{lo}-{hi}"
            means = {m: round(statistics.mean(r.distance_m[m] for r in subset), 2) for m in METHODS}
            by_size.append({"bin": label, "orders": len(subset), "mean_distance_m": means})

    checked = [r for r in results if r.exact_m is not None]
    gap: dict[str, Any] = {"orders_checked": len(checked)}
    if checked:
        for m in ("ortools", "sshape"):
            gaps = [100 * (r.distance_m[m] / r.exact_m - 1) if r.exact_m else 0.0 for r in checked]
            gap[f"{m}_mean_gap_pct"] = round(statistics.mean(gaps), 3)
            gap[f"{m}_max_gap_pct"] = round(max(gaps), 3)
            gap[f"{m}_optimal_share_pct"] = round(100 * sum(g < 1e-6 for g in gaps) / len(gaps), 1)

    return {
        "orders": len(results),
        "lines_per_order": {
            "mean": round(statistics.mean(sizes), 2),
            "median": statistics.median(sizes),
            "min": min(sizes),
            "max": max(sizes),
        },
        "methods": methods,
        "gains_pct": {
            "ortools_vs_naive": _pct_gain(mean["naive"], mean["ortools"]),
            "ortools_vs_sshape": _pct_gain(mean["sshape"], mean["ortools"]),
            "sshape_vs_naive": _pct_gain(mean["naive"], mean["sshape"]),
        },
        "by_size": by_size,
        "optimality_gap": gap,
    }


def run_benchmark(
    wh: Warehouse, params: BenchmarkParams
) -> tuple[dict[str, Any], list[OrderResult]]:
    """Run the full benchmark; return (summary, per-order results)."""
    orders = OrderGenerator(wh, seed=params.seed).generate(params.orders)
    workers = max(1, params.workers)
    tasks = [(o, params.time_limit_ms, params.exact_max_lines) for o in orders]
    strategies: tuple[Strategy, ...] = ("fcfs", "seed")
    batches = {s: batch_orders(wh, orders, params.batch_size, s) for s in strategies}

    # "spawn" rather than "fork": OR-Tools and LightGBM start threads, and forking a
    # multi-threaded process can deadlock the children.
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(
        workers, mp_context=context, initializer=_init_worker, initargs=(wh.config,)
    ) as pool:
        chunk = max(1, len(tasks) // (workers * 8))
        results = list(pool.map(_route_order_task, tasks, chunksize=chunk))
        batch_distances = {
            s: list(pool.map(_route_batch_task, [(b, params.time_limit_ms) for b in bs]))
            for s, bs in batches.items()
        }

    summary = summarize(results)
    single = sum(r.distance_m["ortools"] for r in results) / len(results)
    summary["batching"] = {
        "batch_size": params.batch_size,
        "routing": "ortools",
        "single_order_distance_per_order_m": round(single, 2),
        **{
            s: {
                "batches": len(batches[s]),
                "distance_per_order_m": round(sum(d) / len(results), 2),
                "gain_vs_single_pct": _pct_gain(single, sum(d) / len(results)),
            }
            for s, d in batch_distances.items()
        },
    }
    summary["params"] = asdict(params)
    summary["warehouse"] = {
        "name": wh.config.name,
        "aisles": wh.aisle_count,
        "locations": len(wh.locations),
        "skus": wh.config.products.count,
        "storage_policy": wh.config.products.storage_policy,
    }
    summary["generated_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    summary["version"] = __version__
    return summary, results
