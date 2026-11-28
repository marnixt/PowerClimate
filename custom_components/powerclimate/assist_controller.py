"""Assist pump controller for PowerClimate.

This module manages the state and control logic for assist heat pumps,
including timer tracking, anti-short-cycle protection, and ON/OFF control.

Timer states are persisted to disk to survive Home Assistant restarts.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from .assist_conditions import AssistConditionChecker
from .models import AssistTimerState

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .config_accessor import ConfigAccessor
    from .timer_storage import TimerStorage

_LOGGER = logging.getLogger(__name__)

# Interval for persisting timer state (seconds)
PERSIST_INTERVAL_SECONDS = 60.0


class AssistPumpController:
    """Controls assist pump behavior.

    This class manages:
    - Timer state for ON/OFF condition tracking
    - Anti-short-cycle protection
    - Condition evaluation and state transitions
    - Persistent storage of timer states
    """

    def __init__(
        self,
        config: ConfigAccessor,
        hass: HomeAssistant | None = None,
        storage: TimerStorage | None = None,
    ) -> None:
        """Initialize the assist pump controller.

        Args:
            config: ConfigAccessor for reading configuration.
            hass: Home Assistant instance (for async operations).
            storage: TimerStorage instance for persistence.
        """
        self._config = config
        self._hass = hass
        self._storage = storage
        self._condition_checker = AssistConditionChecker(config)

        # Timer state by entity_id
        self._timer_states: dict[str, AssistTimerState] = {}
        self._last_timer_updates: dict[str, datetime] = {}
        self._last_persist_time: datetime | None = None
        self._states_loaded = False

    async def async_load_states(self) -> None:
        """Load timer states from persistent storage."""
        if self._states_loaded or self._storage is None:
            return

        try:
            loaded_states = await self._storage.async_load()
            self._timer_states.update(loaded_states)
            self._states_loaded = True
            _LOGGER.info(
                "Restored %d assist timer states from storage",
                len(loaded_states),
            )
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to load timer states: %s", err)
            self._states_loaded = True

    async def async_save_states(self) -> None:
        """Save timer states to persistent storage."""
        if self._storage is None:
            return

        try:
            await self._storage.async_save(self._timer_states)
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to save timer states: %s", err)

    async def _maybe_persist(self) -> None:
        """Persist timer states periodically."""
        if self._storage is None or self._hass is None:
            return

        now = datetime.now(UTC)
        if self._last_persist_time is not None:
            elapsed = (now - self._last_persist_time).total_seconds()
            if elapsed < PERSIST_INTERVAL_SECONDS:
                return

        self._last_persist_time = now
        await self.async_save_states()

    def _schedule_persist(self) -> None:
        """Schedule persistence when Home Assistant and storage are available."""
        if self._hass is None or self._storage is None:
            return

        self._hass.async_create_task(self._maybe_persist())

    @property
    def timer_states(self) -> dict[str, AssistTimerState]:
        """Return a copy of the timer states, keyed by climate entity ID."""
        return dict(self._timer_states)

    def get_timer_state(self, entity_id: str) -> AssistTimerState:
        """Get or create timer state for an entity.

        Args:
            entity_id: Climate entity ID.

        Returns:
            AssistTimerState for the entity.
        """
        if entity_id not in self._timer_states:
            self._timer_states[entity_id] = AssistTimerState()
        return self._timer_states[entity_id]

    def update_timers(
        self,
        entity_id: str,
        room_temp: float | None,
        target_temp: float | None,
        room_eta_hours: float | None,
        water_temp: float | None,
        room_derivative: float | None,
        is_running: bool,
        hvac_mode: str = "heat",
        water_at_limit: bool | None = None,
        room_control: bool = False,
    ) -> AssistTimerState:
        """Update timer state based on current conditions.

        Args:
            entity_id: Climate entity ID.
            room_temp: Current room temperature.
            target_temp: Target room temperature.
            room_eta_hours: Estimated time to reach target in hours.
            water_temp: Current water temperature.
            room_derivative: Room temperature change rate.
            is_running: Whether the device is currently running.
            water_at_limit: Whether the water heat pump's room control can
                push no harder; None without room control.
            room_control: The pump's own room control runs (comfort preset);
                it then starts as soon as the room is below target and only
                turns off well above it (see AssistConditionChecker).

        Returns:
            Updated AssistTimerState.
        """
        now = datetime.now(UTC)
        state = self.get_timer_state(entity_id)

        # Calculate time delta per entity: each pump is updated in turn within
        # one cycle, so a shared timestamp would give later pumps ~0 s.
        delta_seconds = 0.0
        last_update = self._last_timer_updates.get(entity_id)
        if last_update is not None:
            delta_seconds = max(0.0, (now - last_update).total_seconds())
        self._last_timer_updates[entity_id] = now

        # Track state transitions
        if state.running_state != is_running:
            state.running_state = is_running
            if is_running:
                state.last_on = now
            else:
                state.last_off = now

        # Clear block reason
        state.block_reason = ""

        # Convert ETA to minutes for condition checking
        room_eta_minutes = (
            room_eta_hours * 60.0 if room_eta_hours is not None else None
        )

        # Check conditions
        on_result = self._condition_checker.check_on_conditions(
            room_temp, target_temp, room_eta_minutes, water_temp, room_derivative,
            hvac_mode=hvac_mode,
            water_at_limit=water_at_limit,
            room_control=room_control,
        )
        off_result = self._condition_checker.check_off_conditions(
            room_temp, target_temp, room_eta_minutes, room_derivative,
            hvac_mode=hvac_mode,
            room_control=room_control,
        )

        # Update timers based on conditions (mutually exclusive)
        if on_result.met:
            state.on_timer_seconds += delta_seconds
            state.off_timer_seconds = 0.0
            state.active_condition = on_result.name
        elif off_result.met:
            state.off_timer_seconds += delta_seconds
            state.on_timer_seconds = 0.0
            state.active_condition = off_result.name
        else:
            state.on_timer_seconds = 0.0
            state.off_timer_seconds = 0.0
            state.active_condition = "none"

        # Schedule periodic persistence (non-blocking)
        self._schedule_persist()

        return state

    def evaluate_action(
        self,
        entity_id: str,
        is_running: bool,
        hvac_mode: str = "heat",
    ) -> tuple[str | None, str]:
        """Evaluate what action should be taken for an assist pump.

        Args:
            entity_id: Climate entity ID.
            is_running: Whether the device is currently running.
            hvac_mode: Current HVAC mode ("heat" or "cool").

        Returns:
            Tuple of (target_hvac_mode, reason) where target_hvac_mode
            is "heat"/"cool", "off", or None if no action needed.
        """
        state = self.get_timer_state(entity_id)
        timer_threshold = self._config.assist_timer_seconds
        now = datetime.now(UTC)

        # Clear previous target
        state.target_hvac_mode = None
        state.target_reason = ""

        # The "active" mode to request when turning the device on
        active_mode = hvac_mode if hvac_mode in ("heat", "cool") else "heat"

        # Check if ON action should be taken
        if not is_running and state.on_timer_seconds >= timer_threshold:
            state.target_hvac_mode = active_mode
            state.target_reason = state.active_condition

            # Check anti-short-cycle
            if self._is_off_blocked(entity_id, state, now):
                return None, ""

            # Start assist pumps one at a time
            if self._is_stagger_blocked(entity_id, state, now):
                return None, ""

            return active_mode, state.active_condition

        # Check if OFF action should be taken
        if is_running and state.off_timer_seconds >= timer_threshold:
            state.target_hvac_mode = "off"
            state.target_reason = state.active_condition

            # Check anti-short-cycle
            if self._is_on_blocked(entity_id, state, now):
                return None, ""

            return "off", state.active_condition

        return None, ""

    def _is_off_blocked(
        self,
        entity_id: str,
        state: AssistTimerState,
        now: datetime,
    ) -> bool:
        """Check if turning ON is blocked by min_off_minutes."""
        min_off_seconds = self._config.assist_min_off_minutes * 60.0

        if state.last_off is not None:
            seconds_since_off = (now - state.last_off).total_seconds()
            if seconds_since_off < min_off_seconds:
                remaining = int(min_off_seconds - seconds_since_off)
                state.block_reason = f"min_off {remaining}s"
                _LOGGER.debug(
                    "Assist ON blocked (anti-short-cycle) for %s: remaining=%ss",
                    entity_id,
                    remaining,
                )
                return True

        return False

    def _is_stagger_blocked(
        self,
        entity_id: str,
        state: AssistTimerState,
        now: datetime,
    ) -> bool:
        """Check if turning ON waits for another assist pump that just started.

        The ON conditions are shared by all assist pumps, so without this they
        all reach their timer in the same cycle and start together. A pump
        now waits until every other running assist pump has run for
        min_on_minutes; if the shortage is gone by then, it stays off.
        """
        stagger_seconds = self._config.assist_min_on_minutes * 60.0
        remaining = 0.0
        for other_id, other in self._timer_states.items():
            if other_id == entity_id or not other.running_state or other.last_on is None:
                continue
            seconds_since_on = (now - other.last_on).total_seconds()
            remaining = max(remaining, stagger_seconds - seconds_since_on)

        if remaining <= 0:
            return False

        state.block_reason = f"stagger {int(remaining)}s"
        _LOGGER.debug(
            "Assist ON for %s waits for another assist pump that just started: "
            "remaining=%ss",
            entity_id,
            int(remaining),
        )
        return True

    def _is_on_blocked(
        self,
        entity_id: str,
        state: AssistTimerState,
        now: datetime,
    ) -> bool:
        """Check if turning OFF is blocked by min_on_minutes."""
        min_on_seconds = self._config.assist_min_on_minutes * 60.0

        if state.last_on is not None:
            seconds_since_on = (now - state.last_on).total_seconds()
            if seconds_since_on < min_on_seconds:
                remaining = int(min_on_seconds - seconds_since_on)
                state.block_reason = f"min_on {remaining}s"
                _LOGGER.debug(
                    "Assist OFF blocked (anti-short-cycle) for %s: remaining=%ss",
                    entity_id,
                    remaining,
                )
                return True

        return False

    def record_turn_on(self, entity_id: str) -> None:
        """Record that a device was turned on.

        Args:
            entity_id: Climate entity ID.
        """
        state = self.get_timer_state(entity_id)
        state.last_on = datetime.now(UTC)
        state.running_state = True
        _LOGGER.info(
            "Assist ON for %s: condition=%s, timer=%.1fs",
            entity_id,
            state.active_condition,
            state.on_timer_seconds,
        )
        self._schedule_persist()

    def record_turn_off(self, entity_id: str) -> None:
        """Record that a device was turned off.

        Args:
            entity_id: Climate entity ID.
        """
        state = self.get_timer_state(entity_id)
        state.last_off = datetime.now(UTC)
        state.running_state = False
        _LOGGER.info(
            "Assist OFF for %s: condition=%s, timer=%.1fs",
            entity_id,
            state.active_condition,
            state.off_timer_seconds,
        )
        self._schedule_persist()

    def force_off(self, entity_id: str) -> None:
        """Force a device to off state (e.g., for Away mode).

        Args:
            entity_id: Climate entity ID.
        """
        state = self.get_timer_state(entity_id)
        state.on_timer_seconds = 0.0
        state.off_timer_seconds = 0.0
        state.active_condition = "none"
        state.last_off = datetime.now(UTC)
        state.running_state = False
        self._schedule_persist()

    def get_hp_status_info(self, entity_id: str) -> dict[str, Any]:
        """Get status info for summary payload.

        Args:
            entity_id: Climate entity ID.

        Returns:
            Dictionary with timer and condition information.
        """
        state = self.get_timer_state(entity_id)
        return {
            "on_timer_seconds": state.on_timer_seconds,
            "off_timer_seconds": state.off_timer_seconds,
            "active_condition": state.active_condition,
            "blocked_by": state.block_reason,
            "target_hvac_mode": state.target_hvac_mode,
            "target_reason": state.target_reason,
        }
