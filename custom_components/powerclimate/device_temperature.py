"""Smoothing of a heat pump's own temperature sensor.

A device temperature sensor such as the return air of an air conditioner often
reports whole degrees and flips between two of them every few seconds (23, 24,
23, ...). Passed on as is, every flip moves the setpoint a whole degree. The
unit itself stops heating once its reading passes the setpoint, so the floor
must clear the peaks: heating uses the highest reading of the last few minutes,
cooling the lowest.
"""

from __future__ import annotations

from datetime import datetime, timedelta


class DeviceTemperatureWindow:
    """Keep a heat pump's temperature readings of a recent time window."""

    def __init__(self, window_seconds: float) -> None:
        self._window = timedelta(seconds=window_seconds)
        self._samples: list[tuple[datetime, float]] = []

    def add(self, when: datetime, value: float | None) -> None:
        """Record a reading; None (unavailable) is ignored."""
        if value is None:
            return
        self._samples.append((when, float(value)))
        self._prune(when)

    def value(self, now: datetime, cooling: bool = False) -> float | None:
        """Return the peak of the window: the highest reading, the lowest when cooling.

        The reading in effect at the start of the window counts as well, so a
        value that has not changed for longer than the window is still known.
        """
        self._prune(now)
        if not self._samples:
            return None
        values = [value for _, value in self._samples]
        return min(values) if cooling else max(values)

    def _prune(self, now: datetime) -> None:
        start = now - self._window
        # Keep the last sample before the window: it held at the window start.
        older = [i for i, (when, _) in enumerate(self._samples) if when < start]
        if older:
            del self._samples[: older[-1]]
