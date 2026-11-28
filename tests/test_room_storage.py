"""Tests for keeping the room control's integral across restarts."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.powerclimate.room_storage import (
    RoomSnapshot,
    RoomState,
    RoomStorage,
)

T0 = datetime(2026, 11, 27, 21, 0, tzinfo=UTC)


def _snapshot(**overrides) -> RoomSnapshot:
    values = {"integral": 1.9, "saved_at": T0, "preset": "comfort", "target": 21.5}
    return RoomSnapshot(**{**values, **overrides})


def test_recent_snapshot_from_the_same_situation_is_usable() -> None:
    assert _snapshot().usable(T0 + timedelta(minutes=2), "comfort", 21.5) is True
    assert _snapshot().usable(T0 + timedelta(minutes=30), "comfort", 21.5) is True


def test_old_snapshot_is_not_usable() -> None:
    assert _snapshot().usable(T0 + timedelta(minutes=31), "comfort", 21.5) is False


def test_snapshot_from_the_future_is_not_usable() -> None:
    """A clock that jumped back gives no reliable age."""
    assert _snapshot().usable(T0 - timedelta(minutes=1), "comfort", 21.5) is False


def test_other_preset_or_target_starts_afresh() -> None:
    """A push built up for another target (a night setback, say) would overshoot."""
    later = T0 + timedelta(minutes=2)

    assert _snapshot().usable(later, "none", 21.5) is False
    assert _snapshot().usable(later, "comfort", 18.0) is False
    assert _snapshot().usable(later, "comfort", None) is False
    assert _snapshot(target=None).usable(later, "comfort", 21.5) is False


def test_snapshot_round_trip() -> None:
    snapshot = _snapshot()

    assert RoomSnapshot.from_dict(snapshot.to_dict()) == snapshot


def test_invalid_snapshot_data_is_ignored() -> None:
    assert RoomSnapshot.from_dict({}) is None
    assert RoomSnapshot.from_dict({"integral": "x", "saved_at": T0.isoformat()}) is None
    assert RoomSnapshot.from_dict({"integral": 1.0, "saved_at": "not a date"}) is None


def _storage(stored=None):
    store = MagicMock()
    store.async_load = AsyncMock(return_value=stored)
    store.async_save = AsyncMock()
    with patch("custom_components.powerclimate.room_storage.Store", return_value=store):
        storage = RoomStorage(MagicMock(), "entry")
    return storage, store


def test_load_skips_invalid_entries() -> None:
    storage, _store = _storage(
        {
            "rooms": {
                "climate.air1": _snapshot().to_dict(),
                "climate.air2": {"integral": "x"},
            },
            "power_ceilings": {"climate.air1": 2530.0, "climate.air2": "x", "climate.air3": 0},
        }
    )

    loaded = asyncio.run(storage.async_load())

    assert loaded.rooms == {"climate.air1": _snapshot()}
    assert loaded.power_ceilings == {"climate.air1": 2530.0}


def test_load_without_stored_data() -> None:
    storage, _store = _storage(None)

    loaded = asyncio.run(storage.async_load())

    assert loaded == RoomState()


def test_load_of_storage_without_ceilings() -> None:
    """A file written before the ceilings were stored still loads."""
    storage, _store = _storage({"rooms": {"climate.air1": _snapshot().to_dict()}})

    loaded = asyncio.run(storage.async_load())

    assert loaded.rooms == {"climate.air1": _snapshot()}
    assert loaded.power_ceilings == {}


def test_save_writes_the_state() -> None:
    storage, store = _storage()

    asyncio.run(
        storage.async_save(
            RoomState(rooms={"climate.air1": _snapshot()}, power_ceilings={"climate.air1": 2530.0})
        )
    )

    store.async_save.assert_awaited_once_with(
        {
            "rooms": {"climate.air1": _snapshot().to_dict()},
            "power_ceilings": {"climate.air1": 2530.0},
        }
    )


def test_scheduled_saves_are_not_postponed_by_frequent_updates() -> None:
    """Each delayed save would move the write later; only one is scheduled at a time."""
    storage, store = _storage()

    with patch("custom_components.powerclimate.room_storage.time.monotonic", return_value=100.0):
        storage.schedule_save(RoomState)
        storage.schedule_save(RoomState)
    assert store.async_delay_save.call_count == 1

    with patch("custom_components.powerclimate.room_storage.time.monotonic", return_value=161.0):
        storage.schedule_save(RoomState)
    assert store.async_delay_save.call_count == 2


def test_scheduled_save_takes_the_state_when_it_writes() -> None:
    storage, store = _storage()
    state = RoomState(rooms={"climate.air1": _snapshot()})

    storage.schedule_save(lambda: state)
    data_func = store.async_delay_save.call_args.args[0]
    state.rooms["climate.air2"] = _snapshot(integral=0.5)

    assert set(data_func()["rooms"]) == {"climate.air1", "climate.air2"}
