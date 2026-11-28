"""Tests for the device commander (mode and setpoint sync with real device state)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.components.climate.const import HVACMode
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError

from custom_components.powerclimate.device_commands import DeviceCommander


def _make_commander(states: dict, *, is_off: bool = False) -> DeviceCommander:
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get))
    commander = DeviceCommander(hass, lambda: is_off)
    commander.call_service = AsyncMock(return_value=True)
    return commander


def test_ensure_mode_reapplies_after_external_change() -> None:
    """A cached mode must not hide a device that was switched off externally."""
    commander = _make_commander({"climate.hp1": SimpleNamespace(state="off", attributes={})})
    commander.device_modes["climate.hp1"] = HVACMode.HEAT

    asyncio.run(commander.ensure_mode("climate.hp1", HVACMode.HEAT))

    commander.call_service.assert_awaited_once()


def test_ensure_mode_skips_when_device_already_in_mode() -> None:
    commander = _make_commander({"climate.hp1": SimpleNamespace(state="heat", attributes={})})

    asyncio.run(commander.ensure_mode("climate.hp1", HVACMode.HEAT))

    commander.call_service.assert_not_awaited()


def test_ensure_mode_does_not_cache_failed_call() -> None:
    commander = _make_commander({})
    commander.call_service = AsyncMock(return_value=False)

    asyncio.run(commander.ensure_mode("climate.hp1", HVACMode.HEAT))

    assert "climate.hp1" not in commander.device_modes


def test_ensure_mode_respects_cooldown_unless_forced() -> None:
    commander = _make_commander({"climate.hp1": SimpleNamespace(state="off", attributes={})})

    asyncio.run(commander.ensure_mode("climate.hp1", HVACMode.HEAT))
    asyncio.run(commander.ensure_mode("climate.hp1", HVACMode.HEAT))
    assert commander.call_service.await_count == 1

    asyncio.run(commander.ensure_mode("climate.hp1", HVACMode.HEAT, force=True))
    assert commander.call_service.await_count == 2


def test_ensure_temperature_reapplies_after_external_change() -> None:
    """A setpoint changed on the device itself must be corrected."""
    state = SimpleNamespace(state="heat", attributes={"temperature": 21.5})
    commander = _make_commander({"climate.hp1": state})
    commander.device_targets["climate.hp1"] = 21.3
    commander.device_reported_targets["climate.hp1"] = 21.5

    # Device rounded our 21.3 to 21.5: nothing to do.
    asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    commander.call_service.assert_not_awaited()

    # Someone changed it to 19 on the device: re-apply.
    state.attributes = {"temperature": 19.0}
    asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    commander.call_service.assert_awaited_once()


def test_ensure_temperature_snaps_to_device_step() -> None:
    """A 0.5 °C device gets 21.5 for 21.3, and is left alone once it reports it."""
    state = SimpleNamespace(
        state="heat", attributes={"temperature": 20.0, "target_temp_step": 0.5}
    )
    commander = _make_commander({"climate.hp1": state})

    asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    assert commander.call_service.await_args.args[2]["temperature"] == 21.5

    state.attributes = {"temperature": 21.5, "target_temp_step": 0.5}
    commander.last_temp_call.clear()
    asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    commander.call_service.assert_awaited_once()


def test_ensure_temperature_ignores_echo_before_device_rounding() -> None:
    """The optimistic echo of our value, then the device's rounding, is no external change."""
    state = SimpleNamespace(state="heat", attributes={"temperature": 20.0})
    commander = _make_commander({"climate.hp1": state})

    asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    for reported in (21.3, 21.5, 21.5):
        state.attributes = {"temperature": reported}
        commander.last_temp_call.clear()
        asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    commander.call_service.assert_awaited_once()

    state.attributes = {"temperature": 19.0}
    commander.last_temp_call.clear()
    asyncio.run(commander.ensure_temperature("climate.hp1", 21.3))
    assert commander.call_service.await_count == 2


def test_call_service_skipped_while_off() -> None:
    hass = SimpleNamespace(services=SimpleNamespace(async_call=AsyncMock()))
    commander = DeviceCommander(hass, lambda: True)

    result = asyncio.run(commander.call_service("climate.hp1", "set_temperature", {}, "test"))

    assert result is False
    hass.services.async_call.assert_not_awaited()


def test_call_service_uses_own_context_and_reports_failures() -> None:
    hass = SimpleNamespace(services=SimpleNamespace(async_call=AsyncMock()))
    commander = DeviceCommander(hass, lambda: False)

    assert asyncio.run(commander.call_service("climate.hp1", "set_temperature", {}, "test"))
    assert hass.services.async_call.await_args.kwargs["context"] is commander.context

    hass.services.async_call.side_effect = HomeAssistantError("boom")
    assert not asyncio.run(commander.call_service("climate.hp1", "set_temperature", {}, "test"))


def test_is_own_state() -> None:
    commander = DeviceCommander(SimpleNamespace(), lambda: False)

    assert commander.is_own_state(SimpleNamespace(context=commander.context))
    assert not commander.is_own_state(SimpleNamespace(context=Context()))
    assert not commander.is_own_state(None)


def test_ensure_temperature_keeps_setpoint_within_device_range() -> None:
    """A target above the device maximum is sent as the maximum, not rejected."""
    state = SimpleNamespace(
        state="heat",
        attributes={
            "temperature": 26.0,
            "target_temp_step": 0.5,
            "min_temp": 16,
            "max_temp": 30,
        },
    )
    commander = _make_commander({"climate.ac": state})

    asyncio.run(commander.ensure_temperature("climate.ac", 31.0))
    assert commander.call_service.await_args.args[2]["temperature"] == 30

    commander.last_temp_call.clear()
    asyncio.run(commander.ensure_temperature("climate.ac", 12.0))
    assert commander.call_service.await_args.args[2]["temperature"] == 16


def test_a_heat_pump_that_is_only_read_never_gets_a_command() -> None:
    """Whatever part of the staging asks, an observed heat pump is left alone."""
    hass = SimpleNamespace(
        states=SimpleNamespace(
            get={"climate.tado": SimpleNamespace(state="off", attributes={})}.get
        )
    )
    commander = DeviceCommander(
        hass, lambda: False, is_observed=lambda entity_id: entity_id == "climate.tado"
    )
    commander.call_service = AsyncMock(return_value=True)

    assert asyncio.run(commander.ensure_mode("climate.tado", HVACMode.HEAT, force=True)) is False
    asyncio.run(commander.ensure_temperature("climate.tado", 23.0))

    commander.call_service.assert_not_awaited()
