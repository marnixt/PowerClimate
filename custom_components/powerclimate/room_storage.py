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
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.storage import Store

from .const import FLOAT_COMPARISON_EPSILON, ROOM_SNAPSHOT_MAX_AGE_SECONDS

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
STORAGE_KEY_TEMPLATE = "powerclimate_room_control_{entry_id}"
# A scheduled save is written this long after it was scheduled; Home
# Assistant also writes a pending save when it stops.
SAVE_DELAY_SECONDS = 60.0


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
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, storage_key(entry_id)
        )
        # Monotonic time until which a scheduled save is pending.
        self._pending_until = 0.0

    async def async_load(self) -> dict[str, RoomSnapshot]:
        """Return the stored snapshots by heat pump entity ID."""
        try:
            data = await self._store.async_load()
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to load room control storage: %s", err)
            return {}
        if not isinstance(data, dict):
            return {}
        snapshots: dict[str, RoomSnapshot] = {}
        for entity_id, item in (data.get("rooms") or {}).items():
            snapshot = RoomSnapshot.from_dict(item) if isinstance(item, dict) else None
            if snapshot is not None:
                snapshots[entity_id] = snapshot
        return snapshots

    async def async_save(self, snapshots: dict[str, RoomSnapshot]) -> None:
        """Write the snapshots now."""
        try:
            await self._store.async_save(_serialize(snapshots))
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Failed to save room control storage: %s", err)

    def schedule_save(self, snapshots: Callable[[], dict[str, RoomSnapshot]]) -> None:
        """Write the snapshots within SAVE_DELAY_SECONDS, taken when the write happens.

        Each call to Store.async_delay_save moves the write later, so with an
        update every few seconds nothing would be written until Home Assistant
        stops. A save is therefore only scheduled when none is pending.
        """
        now = time.monotonic()
        if now < self._pending_until:
            return
        self._pending_until = now + SAVE_DELAY_SECONDS
        self._store.async_delay_save(lambda: _serialize(snapshots()), SAVE_DELAY_SECONDS)

    async def async_remove(self) -> None:
        """Remove the storage file."""
        await self._store.async_remove()


def _serialize(snapshots: dict[str, RoomSnapshot]) -> dict[str, Any]:
    return {"rooms": {entity_id: s.to_dict() for entity_id, s in snapshots.items()}}
