"""Learn the power at which a heat pump delivers all it can.

The room control's integral must stop growing once a heat pump runs flat out:
a higher setpoint then gives no extra heat, and the push would only overshoot
the room later. That maximum differs per device, and for one device it moves
with the weather and the fan mode, so it is learned instead of configured.

Learning only trusts moments when the room control pushes as hard as it may
(its correction at the upper offset). Power that settles there for a while is
what the heat pump can deliver now: the ceiling moves towards it, slowly when
it is lower (a single quiet moment should not lower it), at once when power is
ever seen above the ceiling. Power at a smaller push says nothing about the
maximum: some heat pumps only scale up at a large setpoint difference, so a
low power at a small push must not count as the ceiling.

Until the heat pump has been pushed to its upper offset once, there is no
ceiling and only the offset bounds the integral. Pure logic: the caller
passes the readings and the time.
"""

from __future__ import annotations

from datetime import datetime

from .const import (
    POWER_CEILING_LOWER_TIME_CONSTANT_SECONDS,
    POWER_CEILING_SATURATION_FRACTION,
    ROOM_CONTROL_POWER_LIMIT_HOLD_SECONDS,
)


class PowerCeiling:
    """The learned maximum power of one heat pump."""

    def __init__(self, learned_w: float | None = None) -> None:
        """Start from a stored ceiling, or without one."""
        self.learned_w = learned_w if learned_w is not None and learned_w > 0 else None
        self._pushed_since: datetime | None = None
        self._last_observed: datetime | None = None

    @property
    def threshold_w(self) -> float | None:
        """Return the power from which the heat pump counts as flat out."""
        if self.learned_w is None:
            return None
        return self.learned_w * POWER_CEILING_SATURATION_FRACTION

    def observe(self, power: float | None, pushed: bool, now: datetime) -> None:
        """Learn from the power at this moment.

        Args:
            power: The heat pump's power (W); None when unknown.
            pushed: True while the room control's correction is at the upper
                offset.
            now: Current time.
        """
        last, self._last_observed = self._last_observed, now
        if power is None or power <= 0:
            self._pushed_since = None
            return

        if self.learned_w is not None and power > self.learned_w:
            # It delivers more than we knew: the ceiling was too low.
            self.learned_w = power

        if not pushed:
            self._pushed_since = None
            return
        if self._pushed_since is None:
            self._pushed_since = now
        if (now - self._pushed_since).total_seconds() < ROOM_CONTROL_POWER_LIMIT_HOLD_SECONDS:
            return

        if self.learned_w is None:
            self.learned_w = power
            return
        # Pushed hard for a while and still below the ceiling: it delivers less
        # than before (milder weather, quieter fan). Follow slowly.
        dt = (now - last).total_seconds() if last is not None else 0.0
        step = min(1.0, max(0.0, dt) / POWER_CEILING_LOWER_TIME_CONSTANT_SECONDS)
        self.learned_w += (power - self.learned_w) * step
