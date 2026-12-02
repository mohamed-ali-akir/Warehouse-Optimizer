from pathlib import Path

import pytest

from warehouse_optimizer.routing.benchmark import (
    BenchmarkParams,
    OrderResult,
    route_order,
    run_benchmark,
    summarize,
)
from warehouse_optimizer.routing.report import plot_by_size, spread_labels, write_charts
from warehouse_optimizer.warehouse.layout import Warehouse
from warehouse_optimizer.warehouse.orders import OrderGenerator


def test_route_order_computes_exact_only_for_small_orders(default_warehouse: Warehouse) -> None:
    for order in OrderGenerator(default_warehouse, seed=2).generate(6):
        r = route_order(default_warehouse, order, time_limit_ms=20, exact_max_lines=8)
        assert set(r.distance_m) == {"naive", "sshape", "ortools"}
        assert (r.exact_m is not None) == (r.n_lines <= 8)
        if r.exact_m is not None:
            assert r.exact_m <= r.distance_m["ortools"] + 1e-6


def _result(order_id: str, lines: int, naive: float, sshape: float, ortools: float) -> OrderResult:
    return OrderResult(
        order_id,
        lines,
        2,
        {"naive": naive, "sshape": sshape, "ortools": ortools},
        {"naive": 0.1, "sshape": 0.1, "ortools": 10.0},
        exact_m=ortools if lines <= 5 else None,
    )


def test_summarize_hand_computed() -> None:
    summary = summarize([_result("a", 4, 200, 150, 100), _result("b", 12, 400, 250, 300)])
    assert summary["methods"]["naive"]["mean_distance_m"] == 300
    assert summary["methods"]["ortools"]["mean_distance_m"] == 200
    assert summary["gains_pct"]["ortools_vs_naive"] == pytest.approx(33.33, abs=0.01)
    assert summary["gains_pct"]["ortools_vs_sshape"] == 0.0
    assert [row["bin"] for row in summary["by_size"]] == ["1-5", "11-15"]
    assert summary["by_size"][0]["mean_distance_m"] == {"naive": 200, "sshape": 150, "ortools": 100}
    gap = summary["optimality_gap"]
    assert gap["orders_checked"] == 1
    assert gap["ortools_mean_gap_pct"] == 0
    assert gap["sshape_mean_gap_pct"] == 50


def test_small_benchmark_end_to_end(default_warehouse: Warehouse, tmp_path: Path) -> None:
    params = BenchmarkParams(orders=12, seed=1, time_limit_ms=10, batch_size=3, workers=2)
    summary, results = run_benchmark(default_warehouse, params)
    assert len(results) == summary["orders"] == 12
    assert summary["gains_pct"]["ortools_vs_naive"] > 0
    assert summary["batching"]["fcfs"]["batches"] == 4
    assert summary["params"]["orders"] == 12
    charts = write_charts(summary, tmp_path / "img")
    assert all(p.stat().st_size > 1000 for p in charts)


def test_spread_labels_keeps_minimum_gap() -> None:
    placed = spread_labels({"a": 100.0, "b": 102.0, "c": 300.0}, min_gap=10)
    assert placed == {"a": 100.0, "b": 110.0, "c": 300.0}


def test_huge_orders_fall_in_open_last_bin() -> None:
    summary = summarize([_result("a", 250, 900, 500, 400)])
    assert [row["bin"] for row in summary["by_size"]] == ["31+"]


def test_exact_is_capped_to_held_karp_limit(default_warehouse: Warehouse) -> None:
    order = next(
        o for o in OrderGenerator(default_warehouse, seed=3).generate(50) if len(o.lines) > 13
    )
    r = route_order(default_warehouse, order, time_limit_ms=10, exact_max_lines=99)
    assert r.exact_m is None


def test_chart_without_rows(tmp_path: Path) -> None:
    assert plot_by_size({"by_size": [], "methods": {}}, tmp_path / "e.png").exists()
