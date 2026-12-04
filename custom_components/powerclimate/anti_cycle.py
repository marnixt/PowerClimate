"""Learn how far above its own temperature a heat pump's setpoint must stay.

A heat pump that is on but reaches its setpoint stops its compressor and
starts it again a few minutes later: it cycles (pendelt). Every start costs
efficiency and wear. PowerClimate can only steer such a pump through its
setpoint, so it learns a minimum offset per heat pump: the setpoint never goes
below the temperature the pump measures plus that offset, which keeps the
compressor turning slowly instead of stopping.

The compressor counts as running while the pump's power is at or above a
threshold. A stop counts once the power has stayed below the threshold for
ANTI_CYCLE_STOP_HOLD_SECONDS, so a short dip does not. A run shorter than
ANTI_CYCLE_MIN_RUN_SECONDS that ends in a stop raises the offset by
ANTI_CYCLE_STEP, at most ANTI_CYCLE_MAX_RAISE above the lower offset and
never above the upper offset.

Every ANTI_CYCLE_DECAY_SECONDS of uninterrupted running in which the offset
was not needed lowers it again by one step. Not needed means the setpoint
PowerClimate calculated lay above the floor anyway (the caller sets
floor_binding): the pump ran on its own demand. Time with the setpoint held at
the floor does not count, because the pump only ran that long thanks to the
floor; lowering it then would just bring the short cycle back. Back at the
lower offset, the learned offset no longer applies.

Learning only happens while PowerClimate wants the pump to heat (the caller
says so): a stop because PowerClimate turned the pump off, a run during boost
or cooling, or a stop while the room is at or near the target says nothing
about cycling (the floor does not apply then either: a stop there does no
harm, the room is warm enough).
A run whose start was not seen (just after a restart) never counts as short.
Pure logic: the caller passes the readings and the time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .const import (
    ANTI_CYCLE_DECAY_SECONDS,
    ANTI_CYCLE_MAX_RAISE,
    ANTI_CYCLE_MIN_RUN_SECONDS,
    ANTI_CYCLE_STEP,
    ANTI_CYCLE_STOP_HOLD_SECONDS,
    FLOAT_COMPARISON_EPSILON,
)


class AntiCycle:
    """The learned minimum setpoint offset of one heat pump."""

    def __init__(self, min_offset: float | None = None) -> None:
        """Start from a stored offset, or without one."""
        self.min_offset = min_offset
        # Compressor state as last seen; None while not tracking.
        self._running: bool | None = None
        # When the current run started; None when its start was not seen.
        self._run_started: datetime | None = None
        # Since when the current run lowered nothing (start of the decay wait).
        self._decay_since: datetime | None = None
        # When the power fell below the threshold during a run.
        self._below_since: datetime | None = None
        self.last_run_seconds: float | None = None
        self.short_cycles = 0
        # Set by the caller after each setpoint calculation: True while the
        # learned offset holds the setpoint up.
        self.floor_binding = False

    @property
    def compressor_running(self) -> bool | None:
        """Return whether the compressor runs, None while not tracking."""
        return self._running

    def effective_min_offset(self, lower_offset: float) -> float | None:
        """Return the learned offset when it lies above the lower offset."""
        if self.min_offset is None or self.min_offset <= lower_offset + FLOAT_COMPARISON_EPSILON:
            return None
        return self.min_offset

    def reset_tracking(self) -> None:
        """Forget the current run; the learned offset stays."""
        self._running = None
        self._run_started = None
        self._decay_since = None
        self._below_since = None

    def observe(
        self,
        power: float | None,
        threshold_w: float,
        lower_offset: float,
        upper_offset: float,
        now: datetime,
    ) -> None:
        """Learn from the power at this moment, while the pump should heat.

        Args:
            power: The heat pump's power (W); None when unknown.
            threshold_w: Power from which the compressor counts as running.
            lower_offset: The pump's lower heating offset (°C).
            upper_offset: The pump's upper heating offset (°C).
            now: Current time.
        """
        if power is None:
            self.reset_tracking()
            return
        running = power >= threshold_w

        if self._running is None:
            # First reading: the start of a run already going was not seen.
            self._running = running
            self._decay_since = now if running else None
            return

        if not self._running:
            if running:
                self._running = True
                self._run_started = now
                self._decay_since = now
                self._below_since = None
            return

        # The compressor was running.
        if running:
            self._below_since = None
            self._maybe_decay(lower_offset, now)
            return
        if self._below_since is None:
            self._below_since = now
            return
        if (now - self._below_since).total_seconds() < ANTI_CYCLE_STOP_HOLD_SECONDS:
            return

        # Stopped: the run ended when the power first fell below the threshold.
        stopped_at = self._below_since
        started = self._run_started
        self._running = False
        self._run_started = None
        self._decay_since = None
        self._below_since = None
        if started is None:
            return
        self.last_run_seconds = (stopped_at - started).total_seconds()
        if self.last_run_seconds < ANTI_CYCLE_MIN_RUN_SECONDS:
            self.short_cycles += 1
            self._raise(lower_offset, upper_offset)

    def _raise(self, lower_offset: float, upper_offset: float) -> None:
        base = self.min_offset if self.min_offset is not None else lower_offset
        base = max(base, lower_offset)
        cap = min(upper_offset, lower_offset + ANTI_CYCLE_MAX_RAISE)
        self.min_offset = round(min(base + ANTI_CYCLE_STEP, cap), 2)

    def _maybe_decay(self, lower_offset: float, now: datetime) -> None:
        if self._decay_since is None or self.floor_binding:
            # Only uninterrupted time without the floor holding counts.
            self._decay_since = now
            return
        if (now - self._decay_since).total_seconds() < ANTI_CYCLE_DECAY_SECONDS:
            return
        self._decay_since = now
        if self.min_offset is None:
            return
        lowered = round(self.min_offset - ANTI_CYCLE_STEP, 2)
        self.min_offset = None if lowered <= lower_offset + FLOAT_COMPARISON_EPSILON else lowered

    def summary(self, lower_offset: float, enabled: bool) -> dict[str, Any]:
        """Return the anti-cycling status for the heat pump's attributes."""
        if not enabled:
            return {"anti_cycle_enabled": False}
        return {
            "anti_cycle_enabled": True,
            "anti_cycle_min_offset": self.effective_min_offset(lower_offset),
            "compressor_running": self._running,
            "compressor_last_run_minutes": (
                round(self.last_run_seconds / 60.0, 1)
                if self.last_run_seconds is not None
                else None
            ),
            "anti_cycle_short_cycles": self.short_cycles,
            "anti_cycle_floor_holding": self.floor_binding,
        }
