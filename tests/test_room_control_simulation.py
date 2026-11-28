"""The room control against a simulated room, for several kinds of heat pump.

These tests guard the behaviour, not one device: whichever air heat pump and
room the model has, the room must reach its target, overshoot it by little and
settle without swinging. See room_sim for the model.
"""

import math

import pytest

from custom_components.powerclimate.const import (
    DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
    ROOM_CONTROL_ASSIST_MIN_OFFSET,
    ROOM_CONTROL_ASSIST_RAMP_PER_MINUTE,
)
from tests.room_sim import (
    Room,
    late_unit,
    linear_unit,
    mean_error,
    minutes_to_reach,
    overshoot,
    simulate,
    swing,
)


def _internal_sensor(room: float) -> float:
    """A unit's own sensor: a degree low, in whole degrees."""
    return float(math.floor(room - 1.0 + 0.5))


UNITS = {
    "linear": Room(linear_unit(3.0, 6.0)),
    # Runs low until the setpoint is 3-4 °C above the room, then scales up.
    "late scaling": Room(late_unit(2.0, 6.0, 3.0, 4.0)),
    "late scaling, own sensor": Room(
        late_unit(2.0, 6.0, 3.0, 4.0), device_reading=_internal_sensor
    ),
    "linear, own sensor": Room(linear_unit(3.0, 6.0), device_reading=_internal_sensor),
    # Only just enough power for the room.
    "weak": Room(linear_unit(2.0, 2.6)),
    "strong": Room(linear_unit(4.0, 9.0), heating_c_per_kwh=0.5),
    "slow": Room(linear_unit(3.0, 6.0), ramp_up_kw_per_min=0.2, sensor_lag_min=8),
}


def _night_setback(minute: int) -> float:
    if minute < 240:
        return 21.5
    if minute < 480:
        return 20.0
    return 21.5


@pytest.mark.parametrize("name", list(UNITS))
def test_warm_up_reaches_the_target_without_overshoot(name: str) -> None:
    trace = simulate(
        UNITS[name],
        minutes=480,
        start_room=20.0,
        target=21.5,
        ti_minutes=DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
        td_minutes=DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    )

    assert minutes_to_reach(trace) is not None
    assert overshoot(trace) < 0.25
    # Settled: close to the target and steady over the last two hours.
    assert mean_error(trace, 360) < 0.15
    assert swing(trace, 360) < 0.3


@pytest.mark.parametrize("name", list(UNITS))
def test_night_setback_and_morning_warm_up(name: str) -> None:
    trace = simulate(
        UNITS[name],
        minutes=900,
        start_room=20.0,
        target=_night_setback,
        ti_minutes=DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
        td_minutes=DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    )

    assert overshoot(trace, 480) < 0.25
    assert mean_error(trace, 780) < 0.15
    assert swing(trace, 780) < 0.3


@pytest.mark.parametrize("name", ["linear", "late scaling", "slow"])
def test_looking_ahead_prevents_the_overshoot_of_a_plain_pi(name: str) -> None:
    """Without the derivative time, the push built up during the warm-up overshoots."""
    kwargs = {
        "minutes": 480,
        "start_room": 20.0,
        "target": 21.5,
        "ti_minutes": DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
    }
    plain = simulate(UNITS[name], td_minutes=0.0, **kwargs)
    ahead = simulate(UNITS[name], td_minutes=DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR, **kwargs)

    assert overshoot(ahead) < overshoot(plain)
    assert overshoot(ahead) < 0.25


def test_a_short_integral_time_stays_calm_with_the_derivative() -> None:
    """A pump tuned with a short integral time (as at JM) still settles."""
    trace = simulate(
        UNITS["late scaling"],
        minutes=480,
        start_room=20.0,
        target=21.5,
        ti_minutes=5.0,
        td_minutes=DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    )

    assert overshoot(trace) < 0.25
    assert swing(trace, 360) < 0.3


@pytest.mark.parametrize("name", list(UNITS))
def test_assist_with_floor_and_ramp_starts_gently_without_overshoot(name: str) -> None:
    """An assist in comfort: setpoint at least 0.5 above its sensor, rising gently."""
    gentle = simulate(
        UNITS[name],
        minutes=480,
        start_room=20.0,
        target=21.5,
        ti_minutes=15.0,
        td_minutes=DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
        min_offset=ROOM_CONTROL_ASSIST_MIN_OFFSET,
        ramp_per_minute=ROOM_CONTROL_ASSIST_RAMP_PER_MINUTE,
    )
    plain = simulate(
        UNITS[name],
        minutes=480,
        start_room=20.0,
        target=21.5,
        ti_minutes=15.0,
        td_minutes=DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    )

    assert minutes_to_reach(gentle) is not None
    assert overshoot(gentle) < 0.3
    # The first ten minutes use no more power than without the ramp.
    assert max(gentle.power_w[:10]) <= max(plain.power_w[:10])
