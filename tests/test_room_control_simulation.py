"""The room control against a simulated room, for several kinds of heat pump.

These tests guard the behaviour, not one device: from frost to mild weather,
whichever air heat pump and room the model has, the room stays near its target
and the compressor makes no short cycles once the lower offset gives the push
the unit needs. See room_sim for the model.
"""

from dataclasses import replace

import pytest

from tests.room_sim import Unit, simulate

STANDARD = Unit()
UNITS = {
    "standard": STANDARD,
    "tenths of degrees": replace(STANDARD, whole_degrees=False),
    "strong": replace(STANDARD, min_power=700.0, max_power=2600.0, heating_c_per_kwh=0.4),
    "stops eagerly": replace(STANDARD, patience=3),
    "small room": replace(STANDARD, heating_c_per_kwh=0.6, loss_per_h=0.1),
    "scales up at once": replace(STANDARD, scale_from_gap=0.0),
    "reads low": replace(STANDARD, return_air_bias=-1.0),
}
# Stops while the setpoint is still above its return air.
NEEDS_MORE_PUSH = replace(STANDARD, stop_gap=1.0, start_gap=1.5)
OUTDOOR = (-10.0, -5.0, 0.0, 5.0, 10.0)


@pytest.mark.parametrize("outdoor", OUTDOOR)
@pytest.mark.parametrize("name", list(UNITS))
def test_no_short_cycles_and_a_comfortable_room(name: str, outdoor: float) -> None:
    trace = simulate(UNITS[name], outdoor=outdoor, other_heat=0.8, lower_offset=1.0)

    assert trace.short_runs_per_day == 0
    assert trace.within >= 0.85
    assert trace.too_warm <= 0.02


@pytest.mark.parametrize("outdoor", OUTDOOR)
def test_the_lower_offset_is_the_push_the_unit_needs(outdoor: float) -> None:
    """A unit that needs a larger gap gets it from its lower offset alone."""
    trace = simulate(NEEDS_MORE_PUSH, outdoor=outdoor, other_heat=0.8, lower_offset=1.5)

    assert trace.short_runs_per_day == 0
    assert trace.within >= 0.85
    assert trace.too_warm <= 0.02


def test_without_a_push_the_unit_cycles() -> None:
    """The model does show the short cycles the minimum push prevents."""
    trace = simulate(STANDARD, outdoor=5.0, other_heat=0.8, lower_offset=0.0)

    assert trace.short_runs_per_day > 4
