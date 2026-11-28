"""A small room and air heat pump model to test the room control against.

Not a test module itself: test_room_control_simulation.py drives it. One step
is one minute. The model is deliberately simple but has what made the room
control misbehave in practice:

- the room loses heat to the outside and gets a steady share from another
  heat source (the water heat pump);
- the air heat pump compares its setpoint with the room sensor (as with an
  external thermometer) and decides its heat output from that gap, after a
  ramp: some units only scale up at a large gap;
- the room sensor lags and reads in steps of 0.1 °C, and the room rate is a
  least-squares slope over 15 minutes, as the coordinator computes it;
- the setpoint is sent in steps of 0.5 °C.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from custom_components.powerclimate.mode_targets import SetpointLimits
from custom_components.powerclimate.power_ceiling import PowerCeiling
from custom_components.powerclimate.room_control import RoomController

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def linear_unit(gain_kw_per_c: float, max_kw: float) -> Callable[[float], float]:
    """Heat output proportional to the setpoint gap."""
    return lambda gap: min(max_kw, max(0.0, gain_kw_per_c * gap))


def late_unit(low_kw: float, max_kw: float, gap_low: float, gap_full: float):
    """A unit that runs low at a small gap and only scales up at a large one."""

    def output(gap: float) -> float:
        if gap <= 0:
            return 0.0
        if gap < gap_low:
            return low_kw
        if gap >= gap_full:
            return max_kw
        return low_kw + (max_kw - low_kw) * (gap - gap_low) / (gap_full - gap_low)

    return output


@dataclass
class Room:
    """Room and heat pump parameters (heat in kW thermal, rates in °C/h)."""

    unit: Callable[[float], float]
    heating_c_per_kwh: float = 0.4  # room warming per kW of heat pump output
    other_heat_c_per_h: float = 1.5  # the water heat pump's share
    loss_per_h: float = 0.1  # 1 / room time constant
    outdoor: float = -2.0
    cop: float = 2.5
    ramp_up_kw_per_min: float = 1.0
    ramp_down_kw_per_min: float = 2.0
    sensor_lag_min: float = 3.0
    # The temperature the heat pump itself measures, from the room
    # temperature; by default the room sensor (an external thermometer).
    device_reading: Callable[[float], float] | None = None


@dataclass
class Trace:
    """What happened, one entry per minute."""

    room: list[float] = field(default_factory=list)
    setpoint: list[float] = field(default_factory=list)
    power_w: list[float] = field(default_factory=list)
    integral: list[float] = field(default_factory=list)
    target: list[float] = field(default_factory=list)


def _slope_per_hour(samples: deque[tuple[float, float]]) -> float | None:
    if len(samples) < 2 or samples[-1][0] - samples[0][0] < 5:
        return None
    n = len(samples)
    mean_t = sum(t for t, _ in samples) / n
    mean_v = sum(v for _, v in samples) / n
    den = sum((t - mean_t) ** 2 for t, _ in samples)
    if den == 0:
        return None
    num = sum((t - mean_t) * (v - mean_v) for t, v in samples)
    return round(num / den * 60.0, 1)


def simulate(
    room_model: Room,
    *,
    minutes: int,
    start_room: float,
    target: Callable[[int], float] | float,
    ti_minutes: float,
    td_minutes: float,
    lower_offset: float = 0.0,
    upper_offset: float = 4.0,
    learn_ceiling: bool = True,
    min_offset: float | None = None,
    ramp_per_minute: float | None = None,
) -> Trace:
    """Run the room control against the model and return the trace."""
    controller = RoomController(_Tuning())
    ceiling = PowerCeiling() if learn_ceiling else None
    limits = SetpointLimits(16.0, 30.0, lower_offset, upper_offset)
    target_at = target if callable(target) else (lambda _minute, t=target: t)

    room = start_room
    sensed = start_room
    output_kw = 0.0
    setpoint = start_room
    history: deque[tuple[float, float]] = deque()
    trace = Trace()

    for minute in range(minutes):
        now = T0 + timedelta(minutes=minute)
        measured = round(sensed, 1)
        history.append((minute, measured))
        while history and minute - history[0][0] > 15:
            history.popleft()
        goal = target_at(minute)

        device = (
            room_model.device_reading(room)
            if room_model.device_reading is not None
            else measured
        )
        correction = controller.correction(
            room=measured,
            target=goal,
            limits=limits,
            current_temp=device,
            ti_minutes=ti_minutes,
            room_rate=_slope_per_hour(history),
            td_minutes=td_minutes,
            power=output_kw / room_model.cop * 1000.0,
            ceiling=ceiling,
            min_offset=min_offset,
            ramp_per_minute=ramp_per_minute,
            current_setpoint=setpoint,
            now=now,
        )
        if correction is not None:
            setpoint = round((device + correction) * 2) / 2

        wanted = room_model.unit(setpoint - device)
        if wanted > output_kw:
            output_kw = min(wanted, output_kw + room_model.ramp_up_kw_per_min)
        else:
            output_kw = max(wanted, output_kw - room_model.ramp_down_kw_per_min)

        rate = (
            room_model.heating_c_per_kwh * output_kw
            + room_model.other_heat_c_per_h
            - room_model.loss_per_h * (room - room_model.outdoor)
        )
        room += rate / 60.0
        sensed += (room - sensed) / room_model.sensor_lag_min

        trace.room.append(room)
        trace.setpoint.append(setpoint)
        trace.power_w.append(output_kw / room_model.cop * 1000.0)
        trace.integral.append(controller.integral or 0.0)
        trace.target.append(goal)
    return trace


class _Tuning:
    assist_water_temp_threshold = 40.0


def overshoot(trace: Trace, start: int = 0, end: int | None = None) -> float:
    """Return the largest amount the room rose above its target."""
    pairs = list(zip(trace.room, trace.target, strict=True))[start:end]
    return max(room - goal for room, goal in pairs)


def mean_error(trace: Trace, start: int, end: int | None = None) -> float:
    """Return the mean absolute room error over a period."""
    pairs = list(zip(trace.room, trace.target, strict=True))[start:end]
    return sum(abs(room - goal) for room, goal in pairs) / len(pairs)


def swing(trace: Trace, start: int, end: int | None = None) -> float:
    """Return how far the room moved (max - min) over a period."""
    values = trace.room[start:end]
    return max(values) - min(values)


def minutes_to_reach(trace: Trace, margin: float = 0.2) -> int | None:
    """Return the first minute the room is within margin of the target."""
    for minute, (room, goal) in enumerate(zip(trace.room, trace.target, strict=True)):
        if room >= goal - margin:
            return minute
    return None
