"""Tests de l'exercice J4 (échouent tant que smape n'est pas implémentée : c'est normal)."""

import pytest

from exercises.ex4_smape import smape


def test_hand_computed_example() -> None:
    # termes : 2×10/210, 2×20/380, 2×10/10 (= 2, réel nul), 0 (prévision parfaite)
    expected = 100 * (20 / 210 + 40 / 380 + 2.0 + 0.0) / 4
    assert smape([100.0, 200.0, 0.0, 50.0], [110.0, 180.0, 10.0, 50.0]) == pytest.approx(expected)


def test_perfect_forecast_is_zero() -> None:
    assert smape([5.0, 10.0], [5.0, 10.0]) == 0.0


def test_both_zero_counts_as_no_error() -> None:
    assert smape([0.0, 0.0, 100.0], [0.0, 0.0, 100.0]) == 0.0
    assert smape([0.0, 100.0], [0.0, 50.0]) == pytest.approx(100 * (0 + 100 / 150) / 2)


def test_symmetric_and_bounded() -> None:
    a, b = [10.0, 0.0, 3.0], [0.0, 7.0, 4.0]
    assert smape(a, b) == pytest.approx(smape(b, a))
    assert 0.0 <= smape(a, b) <= 200.0
    assert smape([0.0], [42.0]) == pytest.approx(200.0)


@pytest.mark.parametrize(("y_true", "y_pred"), [([1.0, 2.0], [1.0]), ([], [])])
def test_invalid_inputs(y_true: list[float], y_pred: list[float]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        smape(y_true, y_pred)
