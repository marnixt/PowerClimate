"""Assist pump condition checking for PowerClimate."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config_accessor import ConfigAccessor

# HVAC mode strings (duplicated here to avoid circular imports with HA)
_HVAC_COOL = "cool"
_HVAC_HEAT = "heat"


@dataclass
class ConditionResult:
    """Result of a condition check."""
    met: bool
    name: str = ""

    @classmethod
    def not_met(cls) -> ConditionResult:
        return cls(met=False, name="")


class AssistConditionChecker:
    """Checks conditions for assist pump ON/OFF control."""

    def __init__(self, config: ConfigAccessor) -> None:
        self._config = config

    def check_on_conditions(
        self, room_temp: float | None, target_temp: float | None,
        room_eta_minutes: float | None, water_temp: float | None,
        room_derivative: float | None,
        hvac_mode: str = _HVAC_HEAT,
        water_at_limit: bool | None = None,
        room_control: bool = False,
    ) -> ConditionResult:
        """Check if any assist ON condition is met.

        For heating: eta_high, water_hot, stalled_below_target.
        For cooling: eta_high (room too warm), stalled_above_target.

        water_at_limit comes from the water heat pump's room control: False
        while it can still push harder, which holds stalled_below_target
        back. None (no room control) leaves the condition as is.

        room_control: the pump's own room control runs (comfort preset). It
        then follows a plain hysteresis band on the room temperature: on
        below target minus the stall delta, off from target plus the maximum
        overshoot (see check_off_conditions).
        """
        if hvac_mode == _HVAC_COOL:
            result = self._check_eta_high_cool(room_temp, target_temp, room_eta_minutes)
            if result.met:
                return result
            result = self._check_stalled_above_target(room_temp, target_temp, room_derivative)
            if result.met:
                return result
            return ConditionResult.not_met()

        if room_control:
            return self._check_below_band(room_temp, target_temp, water_at_limit)
        result = self._check_eta_high(room_temp, target_temp, room_eta_minutes)
        if result.met:
            return result
        result = self._check_water_hot(room_temp, target_temp, water_temp, room_eta_minutes)
        if result.met:
            return result
        result = self._check_stalled_below_target(
            room_temp, target_temp, room_derivative, water_at_limit,
        )
        if result.met:
            return result
        return ConditionResult.not_met()

    def check_off_conditions(
        self, room_temp: float | None, target_temp: float | None,
        room_eta_minutes: float | None, room_derivative: float | None,
        hvac_mode: str = _HVAC_HEAT,
        room_control: bool = False,
    ) -> ConditionResult:
        """Check if any assist OFF condition is met.

        For heating: eta_low, overshoot, stalled_at_target.
        For cooling: eta_low (room nearly cool enough), undershoot, stalled_at_target_cool.

        room_control: the pump's room control runs (comfort preset); only
        the top of the hysteresis band turns it off.
        """
        if hvac_mode == _HVAC_COOL:
            result = self._check_eta_low(room_eta_minutes)
            if result.met:
                return result
            result = self._check_undershoot(room_temp, target_temp)
            if result.met:
                return result
            result = self._check_stalled_at_target_cool(room_temp, target_temp, room_derivative)
            if result.met:
                return result
            return ConditionResult.not_met()

        if room_control:
            return self._check_overshoot(
                room_temp, target_temp, self._config.maximum_overshoot
            )
        result = self._check_eta_low(room_eta_minutes)
        if result.met:
            return result
        result = self._check_overshoot(room_temp, target_temp)
        if result.met:
            return result
        result = self._check_stalled_at_target(room_temp, target_temp, room_derivative)
        if result.met:
            return result
        return ConditionResult.not_met()

    # --- Heating ON conditions ---

    def _check_below_band(
        self,
        room_temp: float | None,
        target_temp: float | None,
        water_at_limit: bool | None,
    ) -> ConditionResult:
        """Room below the hysteresis band of a pump with room control.

        The water heat pump pushes harder first (water_at_limit False).
        """
        if water_at_limit is False:
            return ConditionResult.not_met()
        if (room_temp is not None and target_temp is not None
                and room_temp < target_temp - self._config.assist_stall_temp_delta):
            return ConditionResult(met=True, name="stalled_below_target")
        return ConditionResult.not_met()

    def _check_eta_high(self, room_temp: float | None, target_temp: float | None,
                        room_eta_minutes: float | None) -> ConditionResult:
        eta_threshold = self._config.assist_on_eta_threshold_minutes
        if (room_eta_minutes is not None and room_eta_minutes > eta_threshold
            and room_temp is not None and target_temp is not None
            and room_temp < target_temp):
            return ConditionResult(met=True, name="eta_high")
        return ConditionResult.not_met()

    def _check_water_hot(self, room_temp: float | None, target_temp: float | None,
                         water_temp: float | None,
                         room_eta_minutes: float | None = None) -> ConditionResult:
        """Hot water while the room still has real heat demand.

        Suppressed when the room is about to reach target on its own (the
        eta_low OFF condition would hold), otherwise water_hot would win over
        eta_low and start the assist pump only to overshoot minutes later.
        """
        water_threshold = self._config.assist_water_temp_threshold
        eta_off_threshold = self._config.assist_off_eta_threshold_minutes
        if room_eta_minutes is not None and room_eta_minutes < eta_off_threshold:
            return ConditionResult.not_met()
        if (water_temp is not None and water_temp >= water_threshold
            and room_temp is not None and target_temp is not None
            and room_temp < target_temp):
            return ConditionResult(met=True, name="water_hot")
        return ConditionResult.not_met()

    def _check_stalled_below_target(self, room_temp: float | None, target_temp: float | None,
                                    room_derivative: float | None,
                                    water_at_limit: bool | None = None) -> ConditionResult:
        """Room below target (by more than the stall delta) and not warming up.

        With room control the water heat pump pushes harder first; the
        assist only joins once it cannot push further.
        """
        if water_at_limit is False:
            return ConditionResult.not_met()
        stall_delta = self._config.assist_stall_temp_delta
        if (room_derivative is not None and room_derivative <= 0.0
            and room_temp is not None and target_temp is not None
            and room_temp < (target_temp - stall_delta)):
            return ConditionResult(met=True, name="stalled_below_target")
        return ConditionResult.not_met()

    # --- Cooling ON conditions ---

    def _check_eta_high_cool(self, room_temp: float | None, target_temp: float | None,
                             room_eta_minutes: float | None) -> ConditionResult:
        """ETA high in cooling: room is too warm and won't cool fast enough."""
        eta_threshold = self._config.assist_on_eta_threshold_minutes
        if (room_eta_minutes is not None and room_eta_minutes > eta_threshold
            and room_temp is not None and target_temp is not None
            and room_temp > target_temp):
            return ConditionResult(met=True, name="eta_high")
        return ConditionResult.not_met()

    def _check_stalled_above_target(self, room_temp: float | None, target_temp: float | None,
                                    room_derivative: float | None) -> ConditionResult:
        """Room is above target and not cooling (stalled in cooling mode)."""
        stall_delta = self._config.assist_stall_temp_delta
        if (room_derivative is not None and room_derivative >= 0.0
            and room_temp is not None and target_temp is not None
            and room_temp > (target_temp + stall_delta)):
            return ConditionResult(met=True, name="stalled_above_target")
        return ConditionResult.not_met()

    # --- Shared / Heating OFF conditions ---

    def _check_eta_low(self, room_eta_minutes: float | None) -> ConditionResult:
        eta_threshold = self._config.assist_off_eta_threshold_minutes
        if room_eta_minutes is not None and room_eta_minutes < eta_threshold:
            return ConditionResult(met=True, name="eta_low")
        return ConditionResult.not_met()

    def _check_overshoot(
        self,
        room_temp: float | None,
        target_temp: float | None,
        margin: float = 0.0,
    ) -> ConditionResult:
        if (room_temp is not None and target_temp is not None
                and room_temp >= target_temp + margin):
            return ConditionResult(met=True, name="overshoot")
        return ConditionResult.not_met()

    def _check_stalled_at_target(self, room_temp: float | None, target_temp: float | None,
                                 room_derivative: float | None) -> ConditionResult:
        stall_delta = self._config.assist_stall_temp_delta
        if (room_derivative is not None and room_derivative <= 0.0
            and room_temp is not None and target_temp is not None
            and (target_temp - room_temp) <= stall_delta):
            return ConditionResult(met=True, name="stalled_at_target")
        return ConditionResult.not_met()

    # --- Cooling OFF conditions ---

    def _check_undershoot(
        self,
        room_temp: float | None,
        target_temp: float | None,
    ) -> ConditionResult:
        """Room has cooled to or below target (cooling analogue of overshoot)."""
        if room_temp is not None and target_temp is not None and room_temp <= target_temp:
            return ConditionResult(met=True, name="undershoot")
        return ConditionResult.not_met()

    def _check_stalled_at_target_cool(self, room_temp: float | None, target_temp: float | None,
                                      room_derivative: float | None) -> ConditionResult:
        """Room is near target and not warming back up (no longer needs cooling)."""
        stall_delta = self._config.assist_stall_temp_delta
        if (room_derivative is not None and room_derivative >= 0.0
            and room_temp is not None and target_temp is not None
            and (room_temp - target_temp) <= stall_delta):
            return ConditionResult(met=True, name="stalled_at_target")
        return ConditionResult.not_met()
