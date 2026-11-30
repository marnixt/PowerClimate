"""Tests for learning a heat pump's anti-cycling offset."""

from datetime import UTC, datetime, timedelta

from custom_components.powerclimate.anti_cycle import AntiCycle

T0 = datetime(2026, 11, 30, tzinfo=UTC)
THRESHOLD = 100.0
LOWER = 0.0
UPPER = 4.0


def _feed(tracker: AntiCycle, start: datetime, minutes: int, power: float) -> datetime:
    """Observe one reading per minute; return the time after the last one."""
    for minute in range(minutes):
        tracker.observe(power, THRESHOLD, LOWER, UPPER, start + timedelta(minutes=minute))
    return start + timedelta(minutes=minutes)


def _cycle(tracker: AntiCycle, start: datetime, run: int, pause: int) -> datetime:
    """One compressor run of `run` minutes followed by `pause` minutes off."""
    at = _feed(tracker, start, run, 800.0)
    return _feed(tracker, at, pause, 20.0)


def _started(tracker: AntiCycle) -> datetime:
    """Begin with the compressor off, so the next start is seen."""
    return _feed(tracker, T0, 1, 20.0)


def test_a_short_run_raises_the_offset() -> None:
    tracker = AntiCycle()
    at = _started(tracker)

    _cycle(tracker, at, run=8, pause=5)

    assert tracker.min_offset == 0.5
    assert tracker.effective_min_offset(LOWER) == 0.5
    assert tracker.short_cycles == 1
    assert tracker.last_run_seconds == 8 * 60


def test_a_long_run_does_not_raise_it() -> None:
    tracker = AntiCycle()
    at = _started(tracker)

    _cycle(tracker, at, run=20, pause=5)

    assert tracker.min_offset is None
    assert tracker.effective_min_offset(LOWER) is None
    assert tracker.short_cycles == 0


def test_a_short_dip_is_not_a_stop() -> None:
    """Power below the threshold for less than two minutes does not end the run."""
    tracker = AntiCycle()
    at = _started(tracker)

    at = _feed(tracker, at, 5, 800.0)
    at = _feed(tracker, at, 1, 20.0)
    _feed(tracker, at, 5, 800.0)

    assert tracker.min_offset is None
    assert tracker.compressor_running is True


def test_the_offset_stops_two_degrees_above_the_lower_offset() -> None:
    tracker = AntiCycle()
    at = _started(tracker)

    for _ in range(8):
        at = _cycle(tracker, at, run=5, pause=5)

    assert tracker.min_offset == 2.0
    assert tracker.short_cycles == 8


def test_the_offset_never_exceeds_the_upper_offset() -> None:
    tracker = AntiCycle()
    tracker.observe(20.0, THRESHOLD, LOWER, 1.0, T0)
    at = T0 + timedelta(minutes=1)

    for _ in range(4):
        for minute in range(10):
            power = 800.0 if minute < 5 else 20.0
            tracker.observe(power, THRESHOLD, LOWER, 1.0, at)
            at += timedelta(minutes=1)

    assert tracker.min_offset == 1.0


def test_a_raise_starts_from_the_lower_offset() -> None:
    """With a positive lower offset the first raise lies one step above it."""
    tracker = AntiCycle()
    tracker.observe(20.0, THRESHOLD, 0.5, UPPER, T0)
    at = T0 + timedelta(minutes=1)
    for minute in range(10):
        tracker.observe(800.0 if minute < 5 else 20.0, THRESHOLD, 0.5, UPPER, at)
        at += timedelta(minutes=1)

    assert tracker.min_offset == 1.0


def test_long_running_lowers_the_offset_again() -> None:
    tracker = AntiCycle(min_offset=1.0)
    at = _started(tracker)

    at = _feed(tracker, at, 2 * 60 + 1, 800.0)
    assert tracker.min_offset == 0.5

    _feed(tracker, at, 2 * 60 + 1, 800.0)
    assert tracker.min_offset is None


def test_a_run_whose_start_was_not_seen_never_counts_as_short() -> None:
    """Just after a restart the compressor may already have run for a while."""
    tracker = AntiCycle()

    _cycle(tracker, T0, run=5, pause=5)

    assert tracker.min_offset is None
    assert tracker.short_cycles == 0


def test_reset_tracking_forgets_the_run_but_keeps_the_offset() -> None:
    tracker = AntiCycle(min_offset=1.5)
    at = _started(tracker)
    at = _feed(tracker, at, 5, 800.0)

    tracker.reset_tracking()
    _feed(tracker, at, 5, 20.0)

    assert tracker.min_offset == 1.5
    assert tracker.short_cycles == 0


def test_unknown_power_stops_tracking() -> None:
    tracker = AntiCycle()
    at = _started(tracker)
    at = _feed(tracker, at, 5, 800.0)

    tracker.observe(None, THRESHOLD, LOWER, UPPER, at)

    assert tracker.compressor_running is None


def test_an_offset_at_or_below_the_lower_offset_does_not_apply() -> None:
    assert AntiCycle(min_offset=0.5).effective_min_offset(0.5) is None
    assert AntiCycle(min_offset=0.5).effective_min_offset(1.0) is None
    assert AntiCycle(min_offset=1.0).effective_min_offset(0.5) == 1.0


def test_summary() -> None:
    tracker = AntiCycle()
    at = _started(tracker)
    _cycle(tracker, at, run=6, pause=3)

    assert tracker.summary(LOWER, enabled=False) == {"anti_cycle_enabled": False}
    assert tracker.summary(LOWER, enabled=True) == {
        "anti_cycle_enabled": True,
        "anti_cycle_min_offset": 0.5,
        "compressor_running": False,
        "compressor_last_run_minutes": 6.0,
        "anti_cycle_short_cycles": 1,
        "anti_cycle_floor_holding": False,
    }


def test_time_with_the_floor_holding_does_not_lower_the_offset() -> None:
    """A pump that only runs long thanks to the floor keeps the floor."""
    tracker = AntiCycle(min_offset=1.0)
    tracker.floor_binding = True
    at = _started(tracker)

    at = _feed(tracker, at, 5 * 60, 800.0)
    assert tracker.min_offset == 1.0

    # Demand rises: PowerClimate's own setpoint is above the floor now.
    tracker.floor_binding = False
    _feed(tracker, at, 2 * 60 + 2, 800.0)
    assert tracker.min_offset == 0.5


def test_holding_restarts_the_decay_wait() -> None:
    """Only uninterrupted time without the floor holding counts."""
    tracker = AntiCycle(min_offset=1.0)
    at = _started(tracker)

    at = _feed(tracker, at, 90, 800.0)
    tracker.floor_binding = True
    at = _feed(tracker, at, 1, 800.0)
    tracker.floor_binding = False
    _feed(tracker, at, 90, 800.0)

    assert tracker.min_offset == 1.0
