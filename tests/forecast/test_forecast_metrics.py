import math

import numpy as np
import pytest

from warehouse_optimizer.forecast.metrics import compute_metrics, mae, mape, rmse, wape

# Hand-computed example: y = [100, 200, 0, 50], ŷ = [110, 180, 10, 50]
# errors = [10, -20, 10, 0] → |e| = [10, 20, 10, 0]
Y_TRUE = [100.0, 200.0, 0.0, 50.0]
Y_PRED = [110.0, 180.0, 10.0, 50.0]


def test_mae_hand_computed() -> None:
    # (10 + 20 + 10 + 0) / 4 = 10
    assert mae(Y_TRUE, Y_PRED) == pytest.approx(10.0)


def test_rmse_hand_computed() -> None:
    # sqrt((100 + 400 + 100 + 0) / 4) = sqrt(150)
    assert rmse(Y_TRUE, Y_PRED) == pytest.approx(math.sqrt(150.0))


def test_mape_ignores_zero_actuals() -> None:
    # day with y = 0 is ignored: (10/100 + 20/200 + 0/50) / 3 = 0.2 / 3 → 6.666… %
    assert mape(Y_TRUE, Y_PRED) == pytest.approx(100.0 * 0.2 / 3)


def test_wape_hand_computed() -> None:
    # (10 + 20 + 10 + 0) / (100 + 200 + 0 + 50) = 40 / 350
    assert wape(Y_TRUE, Y_PRED) == pytest.approx(100.0 * 40.0 / 350.0)


def test_perfect_forecast_gives_zero() -> None:
    metrics = compute_metrics([1.0, 2.0, 3.0], np.array([1.0, 2.0, 3.0]))
    assert metrics == {"mae": 0.0, "rmse": 0.0, "mape": 0.0, "wape": 0.0}


def test_all_zero_actuals_give_nan_percentages() -> None:
    assert math.isnan(mape([0.0, 0.0], [1.0, 2.0]))
    assert math.isnan(wape([0.0, 0.0], [1.0, 2.0]))
    assert mae([0.0, 0.0], [1.0, 3.0]) == pytest.approx(2.0)


def test_rmse_is_at_least_mae() -> None:
    rng = np.random.default_rng(0)
    y = rng.uniform(0, 100, 50)
    p = rng.uniform(0, 100, 50)
    assert rmse(y, p) >= mae(y, p)


def test_integer_arrays_accepted() -> None:
    assert mae(np.array([1, 2]), np.array([2, 4])) == pytest.approx(1.5)


@pytest.mark.parametrize(
    ("y_true", "y_pred"),
    [([1.0, 2.0], [1.0]), ([], []), ([1.0, float("nan")], [1.0, 2.0])],
)
def test_invalid_inputs_rejected(y_true: list[float], y_pred: list[float]) -> None:
    with pytest.raises(ValueError, match=r"metrics|length"):
        mae(y_true, y_pred)
