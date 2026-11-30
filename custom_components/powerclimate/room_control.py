"""Room control of one heat pump (comfort preset, heating).

A heat pump's setpoint is a room setpoint, but the heat pump compares it with
its own thermostat. Sending PowerClimate's target as is hides the room error
PowerClimate measures (other sensors, an average of several) and gives no
extra push while a small shortage lasts. This controller moves the setpoint
relative to the temperature the device measures:

    expected room = room + derivative time x room rate
    setpoint = device temperature + (target - expected room) + integral

The proportional part (gain 1) passes the room error on as is; the integral
grows while a shortage lasts. The device's offsets bound the result, and the
integral stops growing once the setpoint reaches the upper offset.

Both parts work on the room temperature expected a derivative time ahead at
the current rate (a PID with the derivative on the measurement). While the
room warms up quickly the expected error turns negative before the room gets
there: the setpoint comes down and the integral starts to shrink, so a push
built up during a long warm-up unwinds in time instead of overshooting. With
the room steady the expected and measured room are the same, and the integral
keeps the push the room needs. A derivative time of 0 turns this off.

For the water heat pump two more rules apply. The integral stops growing once
the smoothed supply temperature reaches the assist water threshold: the water
heat pump then works hard and the assist pumps take over. It does not shrink
while an assist pump heats: a room above target is then the assist's doing,
not a sign that the water heat pump pushes too hard. An air heat pump passes
no supply temperature and no running assist, so neither rule applies to it.

An air heat pump also stops the integral from growing once its power has
stayed at its maximum for a short while: a higher setpoint then gives no extra
heat. The maximum is learned (see power_ceiling), or configured as a fixed
power limit.

A heat pump can also get a minimum offset (the learned anti-cycling offset,
see anti_cycle) and an assist pump (air) a ramp. The minimum offset keeps the
setpoint a little above the temperature the pump measures, so it runs at low
power near the target instead of stopping; the integral does not shrink while
the setpoint sits at that floor. The ramp lets the setpoint rise only
gradually, so the pump starts gently instead of flat out; the integral does
not grow while the ramp holds the setpoint back.

Each heat pump that takes part has its own controller. Pure logic: the caller
passes the readings and the current time, so the control can be tested
without Home Assistant.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from .const import (
    FLOAT_COMPARISON_EPSILON,
    ROOM_CONTROL_POWER_LIMIT_HOLD_SECONDS,
    ROOM_PREDICTION_MAX_SHIFT,
    WATER_SETPOINT_DEADBAND,
)
from .mode_targets import SetpointLimits
from .pi_controller import PIConfig, PIController
from .power_ceiling import PowerCeiling
from .summary_payload import build_room_pi_summary
from .utils import clamp_value

# The proportional part passes the room error on one to one.
ROOM_PI_KP = 1.0


class RoomTuning(Protocol):
    """The options the controller reads (see ConfigAccessor)."""

    assist_water_temp_threshold: float


class RoomController:
    """Turns the room error into a setpoint correction for one heat pump."""

    def __init__(self, tuning: RoomTuning) -> None:
        """Initialize the controller with the configured tuning."""
        self._tuning = tuning
        self._pi = PIController()
        self._held_target: float | None = None
        # Since when the power has been at or above the power limit.
        self._power_high_since: datetime | None = None
        # True when the heat pump cannot push harder (setpoint at its upper
        # offset, supply at the threshold or power at the limit); None while
        # not running.
        self.at_limit: bool | None = None
        # Ramp: the correction sent last and when; None until the first one.
        self._ramp_correction: float | None = None
        self._ramp_time: datetime | None = None
        # The ramp or the floor held the setpoint in the last update.
        self._ramp_limited = False
        self._at_floor = False
        # Diagnostics of the last update; inactive until the controller runs.
        self.summary: dict[str, Any] = build_room_pi_summary()

    @property
    def initialized(self) -> bool:
        """Return True once the controller has started."""
        return self._pi.initialized

    @property
    def integral(self) -> float | None:
        """Return the integral; None before the controller starts."""
        return self._pi.integral

    def restore(self, integral: float) -> None:
        """Continue from an integral saved before a restart or reload."""
        self._pi.restore(integral)

    def reset(self) -> None:
        """Start the control afresh."""
        self._pi.reset()
        self._held_target = None
        self._power_high_since = None
        self.at_limit = None
        self._ramp_correction = None
        self._ramp_time = None
        self._ramp_limited = False
        self._at_floor = False

    def clear_summary(self) -> None:
        """Mark the controller inactive until it runs again."""
        self.at_limit = None
        self.summary = build_room_pi_summary()

    def correction(
        self,
        *,
        room: float | None,
        target: float | None,
        limits: SetpointLimits,
        current_temp: float | None,
        ti_minutes: float,
        water_filtered: float | None = None,
        assist_running: bool = False,
        overshoot: bool = False,
        room_rate: float | None = None,
        td_minutes: float = 0.0,
        power: float | None = None,
        power_limit_w: float | None = None,
        ceiling: PowerCeiling | None = None,
        min_offset: float | None = None,
        ramp_per_minute: float | None = None,
        current_setpoint: float | None = None,
        now: datetime,
    ) -> float | None:
        """Return the correction (°C) on the device temperature.

        Args:
            room: PowerClimate's room temperature.
            target: PowerClimate's room target.
            limits: The device's offsets bound the correction.
            current_temp: Temperature the device measures.
            ti_minutes: The heat pump's integral time.
            water_filtered: Smoothed supply temperature (water heat pump).
            assist_running: True while an assist pump heats (water heat
                pump).
            overshoot: True when the room is above target plus the maximum
                overshoot.
            room_rate: The room temperature's rate of change (°C/h).
            td_minutes: Derivative time: how far ahead the control looks.
            power: The heat pump's power (W).
            power_limit_w: Fixed power at which the heat pump delivers all it
                can; None to use the learned ceiling.
            ceiling: The heat pump's learned power ceiling (air heat pump);
                None for none.
            min_offset: Lowest correction, above the lower offset (the
                learned anti-cycling offset); None for none.
            ramp_per_minute: Fastest rise of the correction (°C per minute);
                None for no ramp.
            current_setpoint: The device's current setpoint; a controller that
                continues from a saved integral ramps on from there.
            now: Current time.

        Returns None (normal setpoint logic) without a room temperature, a
        target or a device temperature; the controller then keeps its state.
        """
        limit_w = power_limit_w if power_limit_w is not None else (
            ceiling.threshold_w if ceiling is not None else None
        )
        power_limited = self._update_power_limit(power, limit_w, now)
        if room is None or target is None or current_temp is None:
            return None

        config = PIConfig(
            kp=ROOM_PI_KP,
            ti_seconds=ti_minutes * 60.0,
            output_min=limits.lower_offset,
            output_max=limits.upper_offset,
        )
        error = target - room
        # The room temperature expected a derivative time from now.
        shift = 0.0
        if room_rate is not None and td_minutes > 0:
            shift = clamp_value(
                room_rate * td_minutes / 60.0,
                -ROOM_PREDICTION_MAX_SHIFT,
                ROOM_PREDICTION_MAX_SHIFT,
            )
        expected_error = error - shift
        # The lowest correction sent: the anti-cycling floor, else the
        # lower offset.
        low = config.output_min
        if min_offset is not None:
            low = min(max(low, min_offset), config.output_max)
        restored = self._pi.initialized and self._ramp_correction is None
        if not self._pi.initialized:
            # Start without an integral: the setpoint starts at the device
            # temperature plus the room error. Starting from the device's
            # current setpoint would put the difference into the integral;
            # during a night setback that is the full upper offset, which then
            # stays frozen until the morning and overshoots the room.
            self._pi.initialize(ROOM_PI_KP * error, error, config)

        supply_hot = (
            water_filtered is not None
            and water_filtered >= self._tuning.assist_water_temp_threshold
        )
        result = self._pi.update(
            expected_error,
            now,
            config,
            allow_increase=not (supply_hot or power_limited or self._ramp_limited),
            allow_decrease=not (assist_running or self._at_floor),
        )
        correction = low if overshoot else max(result.output, low)
        self._at_floor = result.output <= low + FLOAT_COMPARISON_EPSILON
        ramp_limited = False
        if ramp_per_minute is not None:
            if self._ramp_correction is None or self._ramp_time is None:
                # Start at the floor; a controller that continues from a
                # saved integral starts where the device's setpoint is.
                cap = low
                if restored and current_setpoint is not None:
                    cap = clamp_value(current_setpoint - current_temp, low, config.output_max)
            else:
                minutes = max(0.0, (now - self._ramp_time).total_seconds() / 60.0)
                cap = self._ramp_correction + ramp_per_minute * minutes
            if correction > cap + FLOAT_COMPARISON_EPSILON:
                correction = cap
                ramp_limited = True
        self._ramp_limited = ramp_limited
        pushed = (
            not ramp_limited
            and result.output >= config.output_max - FLOAT_COMPARISON_EPSILON
        )
        if ceiling is not None:
            ceiling.observe(power, pushed, now)

        # Keep the setpoint unless it moves by at least the deadband, so the
        # heat pump does not get a new setpoint for every bit of noise.
        target_setpoint = current_temp + correction
        held = self._held_target
        if (
            not overshoot
            and held is not None
            and abs(target_setpoint - held) < WATER_SETPOINT_DEADBAND - FLOAT_COMPARISON_EPSILON
            and low <= held - current_temp <= config.output_max
            and (not ramp_limited or held - current_temp <= correction)
        ):
            correction = held - current_temp
        else:
            self._held_target = target_setpoint
        if ramp_per_minute is not None and (
            self._ramp_correction is None
            or not ramp_limited
            or abs(correction - self._ramp_correction) > FLOAT_COMPARISON_EPSILON
        ):
            # While the ramp holds the setpoint back and the deadband keeps
            # it, the ramp keeps counting from the last change, so the
            # allowance adds up past the deadband.
            self._ramp_correction = correction
            self._ramp_time = now

        self.at_limit = supply_hot or power_limited or pushed
        self.summary = build_room_pi_summary(
            result=result,
            error=error,
            d_term=-ROOM_PI_KP * shift,
            correction=correction,
            supply_hot=supply_hot,
            assist_running=assist_running,
            power_limited=power_limited,
            power_ceiling_w=ceiling.learned_w if ceiling is not None else None,
            at_limit=self.at_limit,
            ramp_limited=ramp_limited,
        )
        return correction

    def _update_power_limit(
        self, power: float | None, power_limit_w: float | None, now: datetime
    ) -> bool:
        """Return True once the power has stayed at or above the limit long enough."""
        if power_limit_w is None or power is None or power < power_limit_w:
            self._power_high_since = None
            return False
        if self._power_high_since is None:
            self._power_high_since = now
        elapsed = (now - self._power_high_since).total_seconds()
        return elapsed >= ROOM_CONTROL_POWER_LIMIT_HOLD_SECONDS
