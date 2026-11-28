"""Tests for learning a heat pump's maximum power."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.powerclimate.power_ceiling import PowerCeiling

T0 = datetime(2026, 11, 28, tzinfo=UTC)


def _feed(ceiling: PowerCeiling, start: datetime, minutes: int, power: float, pushed: bool):
    at = start
    for minute in range(minutes):
        at = start + timedelta(minutes=minute)
        ceiling.observe(power, pushed, at)
    return at + timedelta(minutes=1)


def test_no_ceiling_until_pushed_to_the_upper_offset() -> None:
    """Power at a small push says nothing about the maximum."""
    ceiling = PowerCeiling()

    _feed(ceiling, T0, 60, 650.0, pushed=False)

    assert ceiling.learned_w is None
    assert ceiling.threshold_w is None


def test_learns_the_power_held_while_pushed() -> None:
    ceiling = PowerCeiling()

    _feed(ceiling, T0, 1, 2500.0, pushed=True)
    assert ceiling.learned_w is None  # a single moment does not count

    _feed(ceiling, T0 + timedelta(minutes=1), 3, 2500.0, pushed=True)
    assert ceiling.learned_w == 2500.0
    assert ceiling.threshold_w == pytest.approx(2375.0)


def test_a_late_scaling_unit_does_not_learn_its_low_power() -> None:
    """Running low at a small gap (the unit has not scaled up yet) is no ceiling."""
    ceiling = PowerCeiling(2500.0)

    _feed(ceiling, T0, 120, 650.0, pushed=False)

    assert ceiling.learned_w == 2500.0


def test_more_power_than_known_raises_the_ceiling_at_once() -> None:
    ceiling = PowerCeiling(2400.0)

    ceiling.observe(2600.0, False, T0)

    assert ceiling.learned_w == 2600.0


def test_less_power_while_pushed_lowers_the_ceiling_slowly() -> None:
    """Milder weather or a quieter fan: the ceiling follows over about an hour."""
    ceiling = PowerCeiling(2500.0)

    _feed(ceiling, T0, 10, 2000.0, pushed=True)
    assert 2400.0 < ceiling.learned_w < 2500.0

    _feed(ceiling, T0 + timedelta(minutes=10), 240, 2000.0, pushed=True)
    assert ceiling.learned_w == pytest.approx(2000.0, abs=10.0)


def test_unknown_power_learns_nothing() -> None:
    ceiling = PowerCeiling()

    _feed(ceiling, T0, 10, 0.0, pushed=True)
    ceiling.observe(None, True, T0 + timedelta(minutes=11))

    assert ceiling.learned_w is None


def test_stored_ceiling_of_zero_means_none() -> None:
    assert PowerCeiling(0.0).learned_w is None
