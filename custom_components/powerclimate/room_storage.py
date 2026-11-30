"""Keep the room control's integral across restarts and reloads.

A Home Assistant restart, an integration reload (saving the options) or a
deployment would otherwise start every room controller with an integral of
zero, and a heat pump then needs up to an hour to build its push up again.

Only a recent integral from the same situation comes back: the snapshot must
be at most ROOM_SNAPSHOT_MAX_AGE_SECONDS old, and the preset and room target
must be unchanged. Anything else starts afresh, as before: a push from
another target (a night setback, say) would overshoot the room.

The proportional part needs no storage: it follows from the room error on
every update.

The learned power ceiling of each air heat pump and the learned anti-cycling
offset of each heat pump are stored too. They belong to the device, not to one
warm-up, so they are kept regardless of age.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.storage import Store

from .const import FLOAT_COMPARISON_EPSILON, ROOM_SNAPSHOT_MAX_AGE_SECONDS

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
STORAGE_KEY_TEMPLATE = "powerclimate_room_control_{entry_id}"
# The state is written at most this often while the integration runs; it is
# also written when the integration stops.
SAVE_INTERVAL_SECONDS = 60.0


def storage_key(entry_id: str) -> str:
    """Return the Store key used for an entry's room control state."""
    return STORAGE_KEY_TEMPLATE.format(entry_id=entry_id)


@dataclass(frozen=True)
class RoomSnapshot:
    """The integral of one room controller at a moment."""

    integral: float
    saved_at: datetime
    preset: str | None
    target: float | None

    def usable(self, now: datetime, preset: str | None, target: float | None) -> bool:
        """Return True when the integral may continue: recent and same situation."""
        age = (now - self.saved_at).total_seconds()
        if age < 0 or age > ROOM_SNAPSHOT_MAX_AGE_SECONDS:
            return False
        if preset != self.preset or target is None or self.target is None:
            return False
        return abs(target - self.target) < FLOAT_COMPARISON_EPSILON

    def to_dict(self) -> dict[str, Any]:
        """Return the snapshot as JSON-compatible data."""
        return {
            "integral": self.integral,
            "saved_at": self.saved_at.isoformat(),
            "preset": self.preset,
            "target": self.target,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoomSnapshot | None:
        """Return the snapshot stored in data, or None when it is not valid."""
        try:
            target = data.get("target")
            return cls(
                integral=float(data["integral"]),
                saved_at=datetime.fromisoformat(data["saved_at"]),
                preset=data.get("preset"),
                target=float(target) if target is not None else None,
            )
        except (KeyError, TypeError, ValueError):
            return None


class RoomStorage:
    """Stores the room controllers' integrals in Home Assistant's .storage."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize the storage of one config entry."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, storage_key(entry_id)
        )
        # Monotonic time before which no periodic save is written.
        self._next_save = 0.0

    async def async_load(self) -> RoomState:
        """Return the stored integrals and power ceilings."""
        state = RoomState()
        try:
            data = await self._store.async_load()
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to load room control storage: %s", err)
            return state
        if not isinstance(data, dict):
            return state
        for entity_id, item in (data.get("rooms") or {}).items():
            snapshot = RoomSnapshot.from_dict(item) if isinstance(item, dict) else None
            if snapshot is not None:
                state.rooms[entity_id] = snapshot
        for entity_id, watts in (data.get("power_ceilings") or {}).items():
            try:
                value = float(watts)
            except (TypeError, ValueError):
                continue
            if value > 0:
                state.power_ceilings[entity_id] = value
        for entity_id, offset in (data.get("anti_cycle_offsets") or {}).items():
            try:
                state.anti_cycle_offsets[entity_id] = float(offset)
            except (TypeError, ValueError):
                continue
        return state

    async def async_save(self, state: RoomState) -> None:
        """Write the state now."""
        try:
            await self._store.async_save(_serialize(state))
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to save room control storage: %s", err)

    def schedule_save(self, state: Callable[[], RoomState]) -> None:
        """Write the state now, unless it was written less than a minute ago.

        Called on every update. Store.async_delay_save is not used: each call
        moves its write later, and a call about once per delay kept pushing
        the write out, so nothing was written until Home Assistant stopped.
        """
        now = time.monotonic()
        if now < self._next_save:
            return
        self._next_save = now + SAVE_INTERVAL_SECONDS
        self._hass.async_create_task(self.async_save(state()))

    async def async_remove(self) -> None:
        """Remove the storage file."""
        await self._store.async_remove()


@dataclass
class RoomState:
    """Everything stored by entity ID: integrals, power ceilings, anti-cycling offsets."""

    rooms: dict[str, RoomSnapshot] = field(default_factory=dict)
    power_ceilings: dict[str, float] = field(default_factory=dict)
    anti_cycle_offsets: dict[str, float] = field(default_factory=dict)


def _serialize(state: RoomState) -> dict[str, Any]:
    return {
        "rooms": {entity_id: s.to_dict() for entity_id, s in state.rooms.items()},
        "power_ceilings": dict(state.power_ceilings),
        "anti_cycle_offsets": dict(state.anti_cycle_offsets),
    }
