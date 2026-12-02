import pydantic
import pytest

from warehouse_optimizer.forecast.staffing import StaffingParams, pickers_needed, staffing_plan

NO_MARGIN = StaffingParams(safety_margin=0.0)  # 120 lines/h × 7 h = 840 lines per picker


def test_default_params_are_realistic() -> None:
    p = StaffingParams()
    assert p.lines_per_hour == 120
    assert p.hours_per_shift == 7
    assert p.lines_per_picker == 840
    assert p.safety_margin == pytest.approx(0.10)


def test_exact_multiple_is_not_rounded_up() -> None:
    assert pickers_needed(840.0, NO_MARGIN) == 1
    assert pickers_needed(1680.0, NO_MARGIN) == 2


def test_exact_multiple_with_margin_and_float_noise() -> None:
    # 700 × 1.2 = 840 exactly in maths, 840.0000000000001 in floating point
    assert pickers_needed(700.0, StaffingParams(safety_margin=0.2)) == 1


def test_any_excess_rounds_up() -> None:
    assert pickers_needed(841.0, NO_MARGIN) == 2
    # 1000 × 1.1 / 840 = 1.31 → 2
    assert pickers_needed(1000.0) == 2


def test_zero_lines_gives_minimum_when_open() -> None:
    assert pickers_needed(0.0) == 1
    assert pickers_needed(0.0, StaffingParams(min_pickers_when_open=0)) == 0


def test_closed_day_needs_nobody() -> None:
    assert pickers_needed(5000.0, is_open=False) == 0


@pytest.mark.parametrize("lines", [-1.0, float("nan"), float("inf")])
def test_invalid_lines_rejected(lines: float) -> None:
    with pytest.raises(ValueError, match="lines"):
        pickers_needed(lines)


def test_invalid_params_rejected() -> None:
    with pytest.raises(pydantic.ValidationError):
        StaffingParams(lines_per_hour=0)
    with pytest.raises(pydantic.ValidationError):
        StaffingParams(safety_margin=-0.1)
    with pytest.raises(pydantic.ValidationError):
        StaffingParams(min_pickers_when_open=-1)


def test_staffing_plan_vectorised() -> None:
    plan = staffing_plan([0.0, 840.0, 2000.0], NO_MARGIN, is_open=[False, True, True])
    assert plan == [0, 1, 3]
    assert staffing_plan([10.0], NO_MARGIN) == [1]


def test_staffing_plan_length_mismatch() -> None:
    with pytest.raises(ValueError, match="same length"):
        staffing_plan([1.0, 2.0], is_open=[True])
