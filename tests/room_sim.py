"""A small room and air heat pump model to test the room control against.

Not a test module itself: test_room_control_simulation.py drives it. One step
is one minute. The model is deliberately simple but has what made the room
control misbehave in practice:

- the heat pump runs its own thermostat on its return air: it stops its
  compressor when the setpoint is too close to that, and below its minimum
  power it can only run or stop;
- the return air differs from the room, and the unit may report it in whole
  degrees;
- the room sensor feels the warm air of the running unit;
- another heat source (the water heat pump) covers part of the heat loss;
- the target follows a day schedule with a night setback.

The real room control and assist conditions drive it. The assist timers are
modelled here (see ASSIST_TIMER and so on).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from custom_components.powerclimate.assist_conditions import AssistConditionChecker
from custom_components.powerclimate.mode_targets import SetpointLimits
from custom_components.powerclimate.room_control import RoomController

T0 = datetime(2026, 1, 1, tzinfo=UTC)
DAY = 1440

ASSIST_TIMER = 5
ASSIST_MIN_ON = 20
ASSIST_MIN_OFF = 10
STALL_DELTA = 0.2
MAXIMUM_OVERSHOOT = 0.3
UPPER_OFFSET = 4.0

# Start minute of the day and target; the night setback starts at 23:00.
SCHEDULE = ((0, 20.0), (450, 21.0), (510, 21.5), (1020, 21.8), (1080, 22.0), (1380, 20.0))
DAY_START, DAY_END = 450, 1380


@dataclass(frozen=True)
class Unit:
    """An air heat pump and its room (power in W, rates in °C/h, time in min)."""

    min_power: float = 440.0
    max_power: float = 1700.0
    # Gap (setpoint - return air) above which the power rises from its minimum.
    scale_from_gap: float = 2.0
    # The compressor stops after `patience` at or below this gap...
    stop_gap: float = 0.0
    patience: int = 8
    # ...and starts again from this gap.
    start_gap: float = 0.5
    return_air_bias: float = 0.95
    whole_degrees: bool = True
    # Room warming per kWh of heat; the unit delivers `cop` times its power.
    heating_c_per_kwh: float = 0.35
    cop: float = 4.0
    loss_per_h: float = 0.06
    # What the room sensor reads too much per kW of power.
    air_stream_c_per_kw: float = 0.35

    def power(self, gap: float) -> float:
        """Power while the compressor runs."""
        share = min(1.0, max(0.0, (gap - self.scale_from_gap) / 2.0))
        return self.min_power + (self.max_power - self.min_power) * share


@dataclass
class Trace:
    """What happened, one entry per minute (the first day is run-in)."""

    room: list[float] = field(default_factory=list)
    target: list[float] = field(default_factory=list)
    power: list[float] = field(default_factory=list)

    def _errors(self) -> list[float]:
        return [
            room - target
            for minute, (room, target) in enumerate(zip(self.room, self.target, strict=True))
            if minute >= DAY and DAY_START <= minute % DAY < DAY_END
        ]

    @property
    def days(self) -> float:
        return len(self.room) / DAY - 1

    @property
    def runs(self) -> list[int]:
        """Length of every finished compressor run in minutes."""
        runs, start = [], None
        for minute, power in enumerate(self.power[DAY:]):
            if power > 0 and start is None:
                start = minute
            elif power <= 0 and start is not None:
                runs.append(minute - start)
                start = None
        return runs

    @property
    def short_runs_per_day(self) -> float:
        return sum(run < 15 for run in self.runs) / self.days

    @property
    def within(self) -> float:
        """Share of the day the room is within 0.3 °C of the target."""
        errors = self._errors()
        return sum(abs(error) <= 0.3 + 1e-6 for error in errors) / len(errors)

    @property
    def too_warm(self) -> float:
        """Share of the day the room is more than 0.5 °C above the target."""
        errors = self._errors()
        return sum(error > 0.5 + 1e-6 for error in errors) / len(errors)

    @property
    def kwh_per_day(self) -> float:
        return sum(self.power[DAY:]) / 60_000 / self.days


def target_at(minute: int) -> float:
    """Return the schedule's target."""
    return [value for start, value in SCHEDULE if start <= minute % DAY][-1]


def simulate(
    unit: Unit,
    *,
    outdoor: float,
    other_heat: float,
    lower_offset: float,
    ti_minutes: float = 15.0,
    days: int = 4,
) -> Trace:
    """Run the room control against the model.

    Args:
        unit: The heat pump and room.
        outdoor: Outdoor temperature.
        other_heat: Share of the heat loss at target the other heat source
            covers; it eases off above target.
        lower_offset: The heat pump's lower offset (its minimum push).
        ti_minutes: Integral time.
        days: Days to simulate, including the run-in day.
    """
    checker = AssistConditionChecker(
        SimpleNamespace(
            assist_stall_temp_delta=STALL_DELTA, maximum_overshoot=MAXIMUM_OVERSHOOT
        )
    )
    tuning = SimpleNamespace(assist_water_temp_threshold=40.0)
    limits = SetpointLimits(16.0, 30.0, lower_offset, UPPER_OFFSET)
    controller = RoomController(tuning)

    room, stream, setpoint, power = 20.5, 0.0, 20.0, 0.0
    on = compressor = False
    on_timer = off_timer = low_gap = 0
    since = stopped = 99
    return_air: deque[float] = deque(maxlen=6)
    trace = Trace()

    for minute in range(days * DAY):
        target = target_at(minute)
        sensed = round(room + stream, 1)
        measured = round(sensed + unit.return_air_bias, None if unit.whole_degrees else 1)
        return_air.append(measured)
        device = max(return_air)

        # On and off, with the assist timers.
        args = (sensed, target, None)
        want_on = checker.check_on_conditions(*args, None, None, room_control=True).met
        want_off = checker.check_off_conditions(*args, None, room_control=True).met
        on_timer = on_timer + 1 if want_on else 0
        off_timer = off_timer + 1 if want_off else 0
        since += 1
        if not on and on_timer >= ASSIST_TIMER and since >= ASSIST_MIN_OFF:
            on, since = True, 0
            controller = RoomController(tuning)
        elif on and off_timer >= ASSIST_TIMER and since >= ASSIST_MIN_ON:
            on, since = False, 0

        if on:
            correction = controller.correction(
                room=sensed,
                target=target,
                limits=limits,
                current_temp=device,
                ti_minutes=ti_minutes,
                overshoot=sensed > target + MAXIMUM_OVERSHOOT,
                now=T0 + timedelta(minutes=minute),
            )
            setpoint = round((device + correction) * 2) / 2

        # The unit's own thermostat.
        gap = setpoint - measured
        stopped += 1
        if not on:
            if compressor:
                stopped = 0
            compressor = False
            low_gap = 0
        elif compressor:
            low_gap = low_gap + 1 if gap <= unit.stop_gap else 0
            if low_gap >= unit.patience:
                compressor, low_gap, stopped = False, 0, 0
        elif gap >= unit.start_gap and stopped >= 3:
            compressor = True
        if compressor:
            wanted = unit.power(gap)
            power = max(wanted, power - 300) if wanted < power else min(wanted, power + 150)
        else:
            power = 0.0

        # The room.
        eased = min(1.0, max(0.1, 1.3 - (sensed - target)))
        room += (
            unit.heating_c_per_kwh * unit.cop * power / 1000
            + unit.loss_per_h * (target - outdoor) * other_heat * eased
            - unit.loss_per_h * (room - outdoor)
        ) / 60
        stream += (unit.air_stream_c_per_kw * power / 1000 - stream) / 10

        trace.room.append(sensed)
        trace.target.append(target)
        trace.power.append(power)
    return trace
