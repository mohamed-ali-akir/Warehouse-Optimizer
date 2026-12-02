"""Convert a forecast of order lines into a number of pickers per day.

Formula (per day)::

    pickers = ceil(lines × (1 + safety_margin) / (lines_per_hour × hours_per_shift))

then at least ``min_pickers_when_open`` if the warehouse is open that day, and
exactly 0 if it is closed. The default productivity (120 lines per hour, 7
productive hours per 8-hour shift) is a realistic order of magnitude for manual
picker-to-parts picking with a cart; it is a parameter, not a measurement.
"""

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

# Absorbs float noise such as 700 × 1.2 / 840 = 1.0000000000000002, which would
# otherwise be rounded up to 2 pickers.
_ROUNDING_TOLERANCE = 1e-9


class StaffingParams(BaseModel):
    """Productivity assumptions used to size the picking team."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lines_per_hour: float = Field(
        default=120.0, ge=1, le=10_000, description="Lines picked per hour"
    )
    hours_per_shift: float = Field(
        default=7.0, ge=0.5, le=24, description="Productive hours per picker shift"
    )
    safety_margin: float = Field(
        default=0.10, ge=0, le=2, description="Extra capacity, e.g. 0.10 for +10 %"
    )
    min_pickers_when_open: int = Field(
        default=1, ge=0, le=1000, description="Minimum pickers on an open day (0 or 1 typically)"
    )

    @property
    def lines_per_picker(self) -> float:
        """Lines one picker can prepare during a shift."""
        return self.lines_per_hour * self.hours_per_shift


def pickers_needed(
    lines: float, params: StaffingParams | None = None, *, is_open: bool = True
) -> int:
    """Return the number of pickers needed to prepare ``lines`` order lines in one day.

    Raises:
        ValueError: if ``lines`` is negative or not finite.
    """
    if not math.isfinite(lines) or lines < 0:
        msg = f"the number of lines must be a finite value >= 0 (got {lines})"
        raise ValueError(msg)
    if not is_open:
        return 0
    p = params or StaffingParams()
    workload = lines * (1.0 + p.safety_margin) / p.lines_per_picker
    pickers = math.ceil(workload - _ROUNDING_TOLERANCE) if workload > 0 else 0
    return max(pickers, p.min_pickers_when_open)


def staffing_plan(
    lines: Sequence[float],
    params: StaffingParams | None = None,
    is_open: Sequence[bool] | None = None,
) -> list[int]:
    """Vectorised :func:`pickers_needed` over several days.

    Negative forecasts are rejected: models in this package clip at 0, so a
    negative value reveals a bug upstream.
    """
    open_flags = [True] * len(lines) if is_open is None else list(is_open)
    if len(open_flags) != len(lines):
        raise ValueError("lines and is_open must have the same length")
    return [
        pickers_needed(float(v), params, is_open=bool(o))
        for v, o in zip(lines, open_flags, strict=True)
    ]
