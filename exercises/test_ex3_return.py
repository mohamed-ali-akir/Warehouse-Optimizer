import pytest

from exercises.ex3_return import return_distance
from tests.conftest import make_config
from warehouse_optimizer.routing.base import RoutingProblem
from warehouse_optimizer.routing.exact import solve_exact
from warehouse_optimizer.warehouse.layout import Warehouse


@pytest.fixture
def wh() -> Warehouse:
    return Warehouse(make_config())  # allées x = 2, 6, 10 ; y_front = 1 ; dépôt (0, 1)


def test_hand_computed(wh: Warehouse) -> None:
    picks = [wh.location("A01-L-01-1"), wh.location("A03-L-05-1")]  # y = 3 et y = 11
    # horizontal : 0->10->0 = 20 ; A01 : 2 x 2 = 4 ; A03 : 2 x 10 = 20
    assert return_distance(RoutingProblem(wh, picks)) == pytest.approx(44)


def test_never_better_than_optimum(wh: Warehouse) -> None:
    picks = [wh.location(i) for i in ("A01-L-02-1", "A02-R-04-2", "A03-L-03-1")]
    problem = RoutingProblem(wh, picks)
    assert return_distance(problem) >= solve_exact(problem).distance_m - 1e-9


def test_empty(wh: Warehouse) -> None:
    assert return_distance(RoutingProblem(wh, [])) == 0
