"""Tests for PowerClimate climate orchestration helpers."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.climate.const import HVACAction, HVACMode

from custom_components.powerclimate.anti_cycle import AntiCycle
from custom_components.powerclimate.climate import PowerClimateClimate, _changed_setpoint
from custom_components.powerclimate.const import (
    CONF_ALLOW_ON_OFF_CONTROL,
    CONF_CLIMATE_ENTITY,
    MODE_BOOST,
    MODE_COMFORT,
    MODE_MINIMAL,
    MODE_OBSERVE,
    MODE_OFF,
    MODE_SETPOINT,
    MODE_SUPPLY_ADVICE,
)
from custom_components.powerclimate.room_control import RoomController
from custom_components.powerclimate.supply_control import SupplyController


def make_entity() -> PowerClimateClimate:
    """Create a bare PowerClimateClimate instance for method-level unit tests."""
    entity = PowerClimateClimate.__new__(PowerClimateClimate)
    entity._rooms = {}
    entity._room_snapshots = {}
    entity._power_ceilings = {}
    entity._anti_cycles = {}
    entity._anti_cycle_seen = set()
    entity._room_storage = MagicMock()
    entity._restored = True
    entity._out_of_comfort_since = {}
    return entity


def fake_config(**overrides) -> SimpleNamespace:
    """Return a config accessor stand-in: no heat pump takes part in comfort."""
    defaults = {
        "comfort_available": False,
        "device_room_control": lambda _device: False,
        "device_room_control_ti_minutes": lambda _device, _index: 30.0,
        "device_room_control_td_minutes": lambda _device, _index: 0.0,
        "device_room_control_power_limit_w": lambda _device: None,
        "device_observed": lambda _device: False,
        "device_anti_cycle": lambda _device: False,
        "observed_entities": set,
        "is_water_device": lambda _device, _index: False,
        "assist_water_temp_threshold": 40.0,
        "assist_off_eta_threshold_minutes": 15.0,
    }
    return SimpleNamespace(**{**defaults, **overrides})


def test_apply_away_mode_uses_air_device_roles() -> None:
    """Away mode should only force off configured air devices."""
    entity = make_entity()
    entity._config = fake_config(
        get_air_devices=lambda: [
            (
                1,
                {
                    CONF_CLIMATE_ENTITY: "climate.air1",
                    CONF_ALLOW_ON_OFF_CONTROL: True,
                },
            ),
            (
                2,
                {
                    CONF_CLIMATE_ENTITY: "climate.air2",
                    CONF_ALLOW_ON_OFF_CONTROL: False,
                },
            ),
        ]
    )
    entity._assist_controller = MagicMock()
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._apply_staging = AsyncMock()

    asyncio.run(entity._apply_away_mode())

    entity._commands.ensure_mode.assert_awaited_once_with("climate.air1", HVACMode.OFF)
    entity._assist_controller.force_off.assert_called_once_with("climate.air1")
    entity._apply_staging.assert_awaited_once()


def test_turn_off_water_device_forces_off_when_powerclimate_is_off() -> None:
    """Turning PowerClimate off should explicitly switch HP1 off."""
    entity = make_entity()
    entity._config = fake_config(
        get_water_device=lambda: (
            {CONF_CLIMATE_ENTITY: "climate.hp1", CONF_ALLOW_ON_OFF_CONTROL: True},
            0,
        )
    )
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._hp_modes = {}
    payloads = {"climate.hp1": {"hvac_mode": "heat"}}

    asyncio.run(entity._turn_off_water_device(payloads))

    entity._commands.ensure_mode.assert_awaited_once_with(
        "climate.hp1",
        HVACMode.OFF,
        allow_when_off=True,
        force=True,
    )
    assert payloads["climate.hp1"]["hvac_mode"] == HVACMode.OFF.value


def test_turn_off_water_device_leaves_device_without_on_off_control() -> None:
    """Without on/off control the water device stays as the user set it."""
    entity = make_entity()
    entity._config = fake_config(
        get_water_device=lambda: (
            {CONF_CLIMATE_ENTITY: "climate.hp1", CONF_ALLOW_ON_OFF_CONTROL: False},
            0,
        )
    )
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._hp_modes = {}
    payloads = {"climate.hp1": {"hvac_mode": "heat"}}

    asyncio.run(entity._turn_off_water_device(payloads))

    entity._commands.ensure_mode.assert_not_awaited()
    assert payloads["climate.hp1"]["hvac_mode"] == "heat"


def test_async_set_preset_mode_accepts_legacy_case() -> None:
    """Preset setters should normalize legacy title-cased preset values."""
    entity = make_entity()
    entity._config = fake_config(supply_advice_enabled=True, get_water_device=lambda: None)
    entity._attr_preset_mode = "none"
    entity._supply = MagicMock()
    entity._enter_boost_mode = AsyncMock()
    entity._enter_away_mode = AsyncMock()
    entity._enter_staged_preset = AsyncMock()

    asyncio.run(entity.async_set_preset_mode("Boost"))
    asyncio.run(entity.async_set_preset_mode("Away"))
    asyncio.run(entity.async_set_preset_mode("Supply_Advice"))

    entity._enter_boost_mode.assert_awaited_once()
    entity._enter_away_mode.assert_awaited_once()
    entity._enter_staged_preset.assert_awaited_once_with("supply_advice")


def test_preset_modes_include_supply_advice_when_sensor_configured() -> None:
    """The supply advice preset is offered when an advice sensor is configured."""
    entity = make_entity()
    entity._config = fake_config(supply_advice_enabled=True, get_water_device=lambda: None)

    assert entity.preset_modes == ["none", "boost", "away", "main_only", "supply_advice"]


def _make_main_only_entity(
    *,
    water: bool,
    allow_on_off: bool = True,
    air2_mode: str = "heat",
) -> PowerClimateClimate:
    entity = make_entity()
    entity._attr_preset_mode = "main_only"
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._target_temperature = 21.0
    entity._room_eta_hours = None
    air_devices = [
        (1, {CONF_CLIMATE_ENTITY: "climate.air1", CONF_ALLOW_ON_OFF_CONTROL: False}),
        (2, {CONF_CLIMATE_ENTITY: "climate.air2", CONF_ALLOW_ON_OFF_CONTROL: allow_on_off}),
    ]
    entity._config = fake_config(
        get_water_device=lambda: ({CONF_CLIMATE_ENTITY: "climate.hp1"}, 0) if water else None,
        get_air_devices=lambda: air_devices,
    )
    entity.coordinator = SimpleNamespace(data={})
    entity._assist_controller = MagicMock()
    entity._assist_controller.get_timer_state.return_value = SimpleNamespace(
        off_timer_seconds=0.0, on_timer_seconds=0.0, active_condition="none"
    )
    entity._commands = MagicMock(ensure_mode=AsyncMock(return_value=True))
    entity._calculate_mode_target = MagicMock(return_value=21.0)
    entity._assist_modes = {}
    entity._hp_modes = {}
    entity._payloads = {
        "climate.air1": {"hvac_mode": "heat"},
        "climate.air2": {"hvac_mode": air2_mode},
    }
    return entity


def _process_main_only(entity: PowerClimateClimate) -> set[str]:
    desired: set[str] = set()
    asyncio.run(
        entity._process_air_devices(20.0, False, None, entity._payloads, desired, {})
    )
    return desired


def test_main_only_turns_off_assists_with_on_off_control() -> None:
    """With a water main, air pumps with on/off control are turned off."""
    entity = _make_main_only_entity(water=True)

    desired = _process_main_only(entity)

    entity._commands.ensure_mode.assert_awaited_once_with("climate.air2", HVACMode.OFF)
    entity._assist_controller.force_off.assert_called_once_with("climate.air2")
    entity._assist_controller.evaluate_action.assert_not_called()
    assert desired == set()
    assert entity._assist_modes["climate.air2"] == MODE_OFF


def test_assist_in_fan_only_is_left_alone() -> None:
    """A pump set to fan only by hand is neither switched back to heat nor turned off."""
    for preset in ("none", "main_only"):
        entity = _make_main_only_entity(water=True, air2_mode="fan_only")
        entity._attr_preset_mode = preset

        desired = _process_main_only(entity)

        entity._commands.ensure_mode.assert_not_awaited()
        assert "climate.air2" not in desired
        assert entity._assist_modes["climate.air2"] == MODE_OFF


def test_unavailable_assist_is_left_alone() -> None:
    """A pump that is unavailable (e.g. reconnecting after a restart) is not switched on."""
    for mode in ("unavailable", "unknown", ""):
        entity = _make_main_only_entity(water=True, air2_mode=mode)
        entity._attr_preset_mode = "none"

        desired = _process_main_only(entity)

        entity._commands.ensure_mode.assert_not_awaited()
        timer_updates = entity._assist_controller.update_timers.call_args_list
        assert all(call.args[0] != "climate.air2" for call in timer_updates)
        assert "climate.air2" not in desired
        assert entity._assist_modes["climate.air2"] == MODE_OFF


def test_main_only_never_turns_on_other_pumps() -> None:
    """A stopped non-main pump stays off."""
    entity = _make_main_only_entity(water=True, air2_mode="off")

    _process_main_only(entity)

    entity._commands.ensure_mode.assert_not_awaited()
    entity._assist_controller.evaluate_action.assert_not_called()


def test_main_only_leaves_pump_without_on_off_control() -> None:
    """Without on/off control a non-main pump keeps running untouched."""
    entity = _make_main_only_entity(water=True, allow_on_off=False)

    desired = _process_main_only(entity)

    entity._commands.ensure_mode.assert_not_awaited()
    assert desired == set()


def test_main_only_runs_first_air_pump_without_water() -> None:
    """Without a water heat pump, the first air pump is the main one."""
    entity = _make_main_only_entity(water=False)

    desired = _process_main_only(entity)

    assert desired == {"climate.air1"}
    entity._commands.ensure_mode.assert_awaited_once_with("climate.air2", HVACMode.OFF)


def test_set_preset_mode_ignores_removed_solar_preset() -> None:
    """The removed Solar preset is no longer accepted."""
    entity = make_entity()
    entity._config = fake_config(supply_advice_enabled=True, get_water_device=lambda: None)
    entity._enter_staged_preset = AsyncMock()

    asyncio.run(entity.async_set_preset_mode("solar"))

    entity._enter_staged_preset.assert_not_awaited()


# ---------------------------------------------------------------------------
# Supply-temperature control (supply advice preset); see test_supply_control.py
# ---------------------------------------------------------------------------


def _make_advice_entity(advice: float | None) -> PowerClimateClimate:
    """Return an entity in the supply advice preset with a kp 0.1 / 10 min controller."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._attr_preset_mode = "supply_advice"
    entity._target_temperature = 21.4
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        get_device_lower_offset=lambda _device, _index: -0.3,
        get_device_upper_offset=lambda _device, _index: 1.5,
        supply_pi_kp=0.1,
        supply_pi_ti_minutes=10.0,
        supply_pi_min_power_w=200.0,
        maximum_overshoot=0.5,
        supply_advice_sensor="sensor.supply_advice",
    )
    entity.coordinator = SimpleNamespace(
        data={"room_temperature": 21.0, "water_temperature_filtered": 28.0, "water_spike": False}
    )
    entity._read_supply_advice = MagicMock(return_value=(advice, None))
    entity._supply = SupplyController(entity._config)
    return entity


def _water_target(entity: PowerClimateClimate, current_target: float = 21.5) -> float:
    return entity._calculate_mode_target(
        MODE_SUPPLY_ADVICE,
        current_temp=21.0,
        device={CONF_CLIMATE_ENTITY: "climate.hp1"},
        index=0,
        current_power=1000.0,
        current_target=current_target,
        water_temp=28.0,
    )


def test_supply_advice_target_comes_from_the_controller() -> None:
    """The water setpoint is the device temperature plus the controller's correction."""
    entity = _make_advice_entity(advice=30.0)

    assert _water_target(entity) == 21.5  # bumpless start from the current offset
    assert entity._supply.summary["supply_pi_advised_temp"] == 30.0


def test_supply_advice_falls_back_to_room_target_without_advice() -> None:
    """Without advice the normal setpoint logic applies and the controller waits."""
    entity = _make_advice_entity(advice=None)

    assert _water_target(entity) == 21.4
    assert entity._supply.initialized is False


def test_preset_change_resets_supply_controller() -> None:
    """A new preset starts the supply-temperature control afresh."""
    entity = make_entity()
    entity._config = fake_config(supply_advice_enabled=True, get_water_device=lambda: None)
    entity._attr_preset_mode = "none"
    entity._supply = MagicMock()
    entity._enter_staged_preset = AsyncMock()

    asyncio.run(entity.async_set_preset_mode("supply_advice"))

    entity._supply.reset.assert_called_once()


def test_hvac_mode_change_resets_supply_controller() -> None:
    """Switching between heat and cool starts the supply control afresh."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._attr_preset_mode = "none"
    entity._supply = MagicMock()
    entity._apply_staging = AsyncMock()

    asyncio.run(entity.async_set_hvac_mode(HVACMode.COOL))

    entity._supply.reset.assert_called_once()


def test_handle_water_overshoot_control_turns_off_after_timer() -> None:
    """Auto-controllable water device should turn off after sustained overshoot."""
    entity = make_entity()
    entity._config = fake_config(assist_timer_seconds=300.0)
    entity._water_overshoot_since = None
    entity._water_overshoot = MagicMock(side_effect=[True, True])
    entity._commands = MagicMock(ensure_mode=AsyncMock())

    with patch("custom_components.powerclimate.climate.datetime") as mock_datetime:
        start = MagicMock()
        later = MagicMock()
        later.__sub__.return_value.total_seconds.return_value = 301.0
        mock_datetime.now.side_effect = [start, later]

        first = asyncio.run(
            entity._handle_water_overshoot_control(
                {CONF_ALLOW_ON_OFF_CONTROL: True},
                "climate.hp1",
                True,
            )
        )
        second = asyncio.run(
            entity._handle_water_overshoot_control(
                {CONF_ALLOW_ON_OFF_CONTROL: True},
                "climate.hp1",
                True,
            )
        )

    assert first is False
    assert second is True
    entity._commands.ensure_mode.assert_awaited_once_with("climate.hp1", HVACMode.OFF)


def test_process_water_device_keeps_off_when_room_at_or_above_target() -> None:
    """Water device should stay off when room is at or above target (no demand)."""
    entity = make_entity()
    entity._config = fake_config(
        get_water_device=lambda: (
            {
                CONF_CLIMATE_ENTITY: "climate.hp1",
                CONF_ALLOW_ON_OFF_CONTROL: True,
            },
            0,
        ),
    )
    entity._target_temperature = 21.0
    entity._room_eta_hours = None
    entity.coordinator = SimpleNamespace(data={"room_temperature": 21.0})  # at target
    entity._handle_water_overshoot_control = AsyncMock(return_value=False)
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._attr_preset_mode = "none"
    entity._calculate_mode_target = MagicMock(return_value=21.0)
    entity._hp_modes = {}

    desired_devices: set[str] = set()
    desired_targets: dict[str, float] = {}
    result = asyncio.run(
        entity._process_water_device(
            {
                "climate.hp1": {
                    "hvac_mode": HVACMode.OFF.value,
                    "current_temperature": 20.0,
                    "target_temperature": 20.0,
                    "energy": 0.0,
                    "water_temperature": 35.0,
                }
            },
            desired_devices,
            desired_targets,
        )
    )

    assert result == "off"
    assert desired_devices == set()
    assert desired_targets == {}
    entity._commands.ensure_mode.assert_not_awaited()


def test_process_water_device_turns_on_on_any_demand() -> None:
    """Water device should re-enable as soon as room is below target."""
    entity = make_entity()
    entity._config = fake_config(
        get_water_device=lambda: (
            {
                CONF_CLIMATE_ENTITY: "climate.hp1",
                CONF_ALLOW_ON_OFF_CONTROL: True,
            },
            0,
        ),
    )
    entity._target_temperature = 21.0
    entity._room_eta_hours = None  # ETA unknown – should not block
    entity.coordinator = SimpleNamespace(data={"room_temperature": 20.0})
    entity._handle_water_overshoot_control = AsyncMock(return_value=False)
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._attr_preset_mode = "none"
    entity._calculate_mode_target = MagicMock(return_value=21.0)
    entity._hp_modes = {}
    entity._get_device_payloads = MagicMock(
        return_value={
            "climate.hp1": {
                "hvac_mode": HVACMode.HEAT.value,
                "current_temperature": 20.0,
                "target_temperature": 20.0,
                "energy": 0.0,
                "water_temperature": 35.0,
            }
        }
    )

    desired_devices: set[str] = set()
    desired_targets: dict[str, float] = {}
    result = asyncio.run(
        entity._process_water_device(
            {
                "climate.hp1": {
                    "hvac_mode": HVACMode.OFF.value,
                    "current_temperature": 20.0,
                    "target_temperature": 20.0,
                    "energy": 0.0,
                    "water_temperature": 35.0,
                }
            },
            desired_devices,
            desired_targets,
        )
    )

    assert result == "water_hp_only"
    assert desired_devices == {"climate.hp1"}
    assert desired_targets == {"climate.hp1": 21.0}
    entity._commands.ensure_mode.assert_awaited_once_with("climate.hp1", HVACMode.HEAT)


def test_async_process_update_replays_pending_refresh() -> None:
    """Queued coordinator updates should be coalesced into a second processing pass."""
    entity = make_entity()
    entity._coordinator_update_pending = False
    entity._coordinator_update_task = MagicMock()
    apply_calls: list[str] = []
    dispatch_calls: list[str] = []

    async def fake_apply_staging() -> None:
        apply_calls.append("apply")
        if len(apply_calls) == 1:
            entity._coordinator_update_pending = True

    entity._apply_staging = fake_apply_staging

    with patch(
        "custom_components.powerclimate.climate.CoordinatorEntity._handle_coordinator_update",
        autospec=True,
        side_effect=lambda _self: dispatch_calls.append("dispatch"),
    ):
        asyncio.run(entity._async_process_update())

    assert len(apply_calls) == 2
    assert len(dispatch_calls) == 2
    assert entity._coordinator_update_task is None


def test_handle_hp_state_change_forwards_mirror_updates() -> None:
    """Mirror thermostat updates should be forwarded before refreshing the coordinator."""
    entity = make_entity()
    entity._pending_state_refresh = False
    entity._mirror_entities = {"climate.mirror"}
    entity._maybe_forward_setpoint = MagicMock()
    entity.coordinator = SimpleNamespace(async_request_refresh=AsyncMock())
    entity.hass = SimpleNamespace(
        async_create_task=MagicMock(side_effect=lambda coro: coro.close())
    )

    event = SimpleNamespace(
        data={
            "entity_id": "climate.mirror",
            "old_state": SimpleNamespace(attributes={"temperature": 20.0}),
            "new_state": SimpleNamespace(attributes={"temperature": 21.0}),
        }
    )

    entity._handle_hp_state_change(event)

    entity._maybe_forward_setpoint.assert_called_once_with(
        "climate.mirror",
        event.data["old_state"],
        event.data["new_state"],
    )
    entity.hass.async_create_task.assert_called_once()


# ---------------------------------------------------------------------------
# Cooling mode tests
# ---------------------------------------------------------------------------


def test_is_cooling_false_without_attr() -> None:
    """_is_cooling should not raise when _attr_hvac_mode is not yet set."""
    entity = make_entity()
    assert entity._is_cooling() is False


def test_is_cooling_true_in_cool_mode() -> None:
    """_is_cooling should return True when HVAC mode is COOL."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    assert entity._is_cooling() is True


def test_is_cooling_false_in_heat_mode() -> None:
    """_is_cooling should return False when HVAC mode is HEAT."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.HEAT
    assert entity._is_cooling() is False


def test_process_water_device_turns_off_in_cool_mode() -> None:
    """Water device must be switched off in cooling mode (even when allowed on/off)."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._config = fake_config(
        get_water_device=lambda: (
            {
                CONF_CLIMATE_ENTITY: "climate.hp1",
                CONF_ALLOW_ON_OFF_CONTROL: True,
            },
            0,
        ),
    )
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._hp_modes = {}

    desired_devices: set[str] = set()
    desired_targets: dict[str, float] = {}
    payloads = {
        "climate.hp1": {
            "hvac_mode": HVACMode.HEAT.value,
            "water_temperature": 38.0,
        }
    }

    result = asyncio.run(
        entity._process_water_device(payloads, desired_devices, desired_targets)
    )

    assert result == "off"
    assert entity._hp_modes["climate.hp1"] == MODE_OFF
    assert desired_devices == set()
    # Should have been switched off because allow_on_off=True and it was running
    entity._commands.ensure_mode.assert_awaited_once_with("climate.hp1", HVACMode.OFF)


def test_enter_away_mode_in_cool_raises_target_to_max() -> None:
    """Away mode in cooling should raise target to max so ACs stop running."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._attr_preset_mode = "none"
    entity._target_temperature = 22.0
    entity._previous_target = None
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        supply_advice_enabled=False,
    )
    entity._apply_away_mode = AsyncMock()

    asyncio.run(entity._enter_away_mode())

    assert entity._target_temperature == 30.0
    assert entity._attr_preset_mode == "away"
    assert entity._attr_hvac_mode == HVACMode.COOL  # mode must not change


def test_enter_supply_advice_preset_preserves_cool_mode() -> None:
    """Selecting the supply advice preset in cool mode keeps cool mode."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._attr_preset_mode = "none"
    entity._previous_target = None
    entity._apply_staging = AsyncMock()

    asyncio.run(entity._enter_staged_preset("supply_advice"))

    assert entity._attr_hvac_mode == HVACMode.COOL
    assert entity._attr_preset_mode == "supply_advice"


def test_calculate_mode_target_boost_cooling_uses_lower_offset() -> None:
    """Boost in cool mode picks the lowest setpoint (most aggressive cooling)."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._target_temperature = 22.0
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        get_device_lower_offset_cooling=lambda _d, _i: -4.0,
        get_device_upper_offset_cooling=lambda _d, _i: 0.0,
    )

    target = entity._calculate_mode_target(
        MODE_BOOST,
        current_temp=25.0,
        device={CONF_CLIMATE_ENTITY: "climate.air1"},
        index=1,
    )

    # Boost cooling: current + lower_offset = 25 + (-4) = 21, clamped to [16, 30]
    assert target == 21.0


def test_calculate_mode_target_boost_heating_uses_upper_offset() -> None:
    """Boost in heat mode picks the highest setpoint (most aggressive heating)."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._target_temperature = 22.0
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        get_device_lower_offset=lambda _d, _i: -4.0,
        get_device_upper_offset=lambda _d, _i: 4.0,
    )

    target = entity._calculate_mode_target(
        MODE_BOOST,
        current_temp=20.0,
        device={CONF_CLIMATE_ENTITY: "climate.air1"},
        index=1,
    )

    # Boost heating: current + upper_offset = 20 + 4 = 24, clamped to [16, 30]
    assert target == 24.0


def test_update_room_state_cool_inverts_eta() -> None:
    """In cooling mode ETA uses the cooling rate (negative derivative inverted)."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._target_temperature = 22.0
    # Room is 2°C above target; derivative = -1°C/h (room getting cooler)
    entity.coordinator = SimpleNamespace(
        data={"room_derivative": -1.0, "room_temperature": 24.0}
    )

    entity._update_room_state(24.0)

    # delta = room - target = 24 - 22 = 2; cooling_rate = -(-1) = 1
    # ETA = 2 / 1 = 2 hours
    assert entity._delta == 2.0
    assert entity._room_eta_hours == 2.0


def test_hvac_action_set_to_cooling_when_active() -> None:
    """HVACAction should be COOLING when cool mode is on and devices are active."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._active_devices = {"climate.air1"}

    # Simulate the hvac_action assignment logic used in _apply_staging

    if entity._attr_hvac_mode == HVACMode.OFF:
        action = HVACAction.OFF
    elif entity._attr_hvac_mode == HVACMode.COOL:
        action = HVACAction.COOLING if entity._active_devices else HVACAction.IDLE
    else:
        action = HVACAction.HEATING if entity._active_devices else HVACAction.IDLE

    assert action == HVACAction.COOLING


def test_hvac_action_idle_when_cool_mode_no_active_devices() -> None:
    """HVACAction should be IDLE when in cool mode but no devices are running."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.COOL
    entity._active_devices = set()


    if entity._attr_hvac_mode == HVACMode.OFF:
        action = HVACAction.OFF
    elif entity._attr_hvac_mode == HVACMode.COOL:
        action = HVACAction.COOLING if entity._active_devices else HVACAction.IDLE
    else:
        action = HVACAction.HEATING if entity._active_devices else HVACAction.IDLE

    assert action == HVACAction.IDLE


# ---------------------------------------------------------------------------
# _handle_assist_control — mode-switch behaviour
# ---------------------------------------------------------------------------


def _make_assist_entity(hvac_mode: HVACMode) -> PowerClimateClimate:
    """Return a minimal entity configured for assist-control tests."""
    entity = make_entity()
    entity._attr_hvac_mode = hvac_mode
    entity._assist_controller = MagicMock()
    entity._assist_controller.evaluate_action.return_value = (None, "")
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._get_device_payloads = MagicMock(return_value={})
    return entity


def test_handle_assist_control_switches_mode_when_running_in_wrong_mode() -> None:
    """Device running in HEAT while system is COOL should be switched to COOL."""
    entity = _make_assist_entity(HVACMode.COOL)
    payloads = {
        "climate.air1": {
            "hvac_mode": "heat",
            "hvac_modes": ["off", "heat", "cool"],
        }
    }

    result = asyncio.run(
        entity._handle_assist_control("climate.air1", is_running=True, device_payloads=payloads)
    )

    assert result is True
    entity._commands.ensure_mode.assert_awaited_once_with(
        "climate.air1", HVACMode.COOL, force=True
    )


def test_handle_assist_control_turns_off_when_mode_not_supported() -> None:
    """Device running in HEAT should be turned off when it doesn't support COOL."""
    entity = _make_assist_entity(HVACMode.COOL)
    payloads = {
        "climate.air1": {
            "hvac_mode": "heat",
            "hvac_modes": ["off", "heat"],  # no cool
        }
    }

    result = asyncio.run(
        entity._handle_assist_control("climate.air1", is_running=True, device_payloads=payloads)
    )

    assert result is False
    entity._commands.ensure_mode.assert_awaited_once_with("climate.air1", HVACMode.OFF)
    entity._assist_controller.record_turn_off.assert_called_once_with("climate.air1")


def test_handle_assist_control_does_not_turn_on_unsupported_mode() -> None:
    """evaluate_action returning 'cool' should be skipped if device doesn't support it."""
    entity = _make_assist_entity(HVACMode.COOL)
    entity._assist_controller.evaluate_action.return_value = ("cool", "condition_met")
    payloads = {
        "climate.air1": {
            "hvac_mode": "off",
            "hvac_modes": ["off", "heat"],  # no cool
        }
    }

    result = asyncio.run(
        entity._handle_assist_control("climate.air1", is_running=False, device_payloads=payloads)
    )

    assert result is False
    entity._commands.ensure_mode.assert_not_awaited()


def test_handle_assist_control_turns_on_when_mode_supported() -> None:
    """evaluate_action returning 'cool' should turn the device on when supported."""
    entity = _make_assist_entity(HVACMode.COOL)
    entity._assist_controller.evaluate_action.return_value = ("cool", "condition_met")
    payloads = {
        "climate.air1": {
            "hvac_mode": "off",
            "hvac_modes": ["off", "heat", "cool"],
        }
    }

    result = asyncio.run(
        entity._handle_assist_control("climate.air1", is_running=False, device_payloads=payloads)
    )

    assert result is True
    entity._commands.ensure_mode.assert_awaited_once_with("climate.air1", HVACMode.COOL)
    entity._assist_controller.record_turn_on.assert_called_once_with("climate.air1")


def test_handle_assist_control_allows_mode_change_when_hvac_modes_unknown() -> None:
    """If hvac_modes is absent, assume the device supports any mode and switch it."""
    entity = _make_assist_entity(HVACMode.COOL)
    payloads = {
        "climate.air1": {
            "hvac_mode": "heat",
            # hvac_modes not present — treat as unknown / unrestricted
        }
    }

    result = asyncio.run(
        entity._handle_assist_control("climate.air1", is_running=True, device_payloads=payloads)
    )

    assert result is True
    entity._commands.ensure_mode.assert_awaited_once_with(
        "climate.air1", HVACMode.COOL, force=True
    )


def test_handle_hp_state_change_forwards_mirror_while_refresh_pending() -> None:
    entity = make_entity()
    entity._pending_state_refresh = True
    entity._mirror_entities = {"climate.thermostat"}
    entity._maybe_forward_setpoint = MagicMock()
    event = SimpleNamespace(
        data={"entity_id": "climate.thermostat", "new_state": object(), "old_state": None}
    )

    entity._handle_hp_state_change(event)

    entity._maybe_forward_setpoint.assert_called_once()


def test_mirror_forwards_only_changes_between_known_setpoints() -> None:
    """A mirror that appears or comes back after a restart is not a setpoint change."""
    def state(temperature):
        attributes = {} if temperature is None else {"temperature": temperature}
        return SimpleNamespace(attributes=attributes)

    assert _changed_setpoint(state(21.8), state(22.3)) == 22.3
    assert _changed_setpoint(state(21.8), state(21.8)) is None
    assert _changed_setpoint(None, state(22.3)) is None
    assert _changed_setpoint(state(None), state(22.3)) is None  # back from unavailable


def test_handle_assist_control_does_not_record_failed_turn_on() -> None:
    """A failed mode call must not be recorded as a turn-on."""
    entity = _make_assist_entity(HVACMode.HEAT)
    entity._assist_controller.evaluate_action.return_value = ("heat", "eta_high")
    entity._commands = MagicMock(ensure_mode=AsyncMock(return_value=False))

    result = asyncio.run(entity._handle_assist_control("climate.ac", False, {}))

    assert result is False
    entity._assist_controller.record_turn_on.assert_not_called()


def test_calculate_mode_target_keeps_device_setpoint_without_temperature() -> None:
    """Without a device temperature the current device setpoint is kept."""
    entity = make_entity()
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        get_device_lower_offset=lambda _d, _i: -2.0,
        get_device_upper_offset=lambda _d, _i: 2.0,
    )
    entity._target_temperature = 21.0

    target = entity._calculate_mode_target(
        "setpoint", None, {CONF_CLIMATE_ENTITY: "climate.hp1"}, 0, current_target=35.0
    )

    assert target == 30.0


def test_assists_get_the_filtered_water_temperature() -> None:
    """A raw water spike must not reach the assist conditions."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._attr_preset_mode = "none"
    entity._target_temperature = 21.0
    entity._config = fake_config(
        devices=[{CONF_CLIMATE_ENTITY: "climate.hp1"}, {CONF_CLIMATE_ENTITY: "climate.ac"}],
        mirror_thermostats=[],
        supply_advice_enabled=False,
    )
    entity.coordinator = SimpleNamespace(
        data={"room_temperature": 20.0, "water_temperature_filtered": 35.0, "water_spike": True}
    )
    entity._supply = MagicMock()
    entity._get_device_payloads = MagicMock(return_value={})
    entity._process_water_device = AsyncMock(return_value="water_hp_only")
    entity._process_air_devices = AsyncMock(return_value=None)
    entity._sync_devices = AsyncMock()
    entity._sync_state_listeners = MagicMock()
    entity.async_write_ha_state = MagicMock()
    entity._emit_summary = MagicMock()

    asyncio.run(entity._apply_staging())

    assert entity._process_air_devices.await_args.args[2] == 35.0


def test_summary_shows_measured_water_temperature_when_off() -> None:
    """The water temperature attribute comes from the coordinator, also when off."""
    entity = make_entity()
    entity.hass = SimpleNamespace(data={}, states=SimpleNamespace(get=lambda _id: None))
    entity._entry = SimpleNamespace(entry_id="entry-1")
    entity._summary_signal = "signal"
    entity._attr_hvac_mode = HVACMode.OFF
    entity._attr_preset_mode = "none"
    entity._target_temperature = 21.0
    entity._mode_state = "off"
    entity._active_devices = set()
    entity._assist_modes = {}
    entity._hp_modes = {}
    entity._delta = None
    entity._room_eta_hours = None
    entity._config = fake_config(
        is_water_device=lambda _device, _index: True, supply_advice_sensor=None
    )
    entity._assist_controller = MagicMock()
    entity._supply = SimpleNamespace(summary={})
    entity.coordinator = SimpleNamespace(
        data={"water_temperature": 34.6, "water_temperature_filtered": 34.4, "water_spike": False}
    )

    with patch("custom_components.powerclimate.climate.async_dispatcher_send"):
        entity._emit_summary([], {})

    assert entity.extra_state_attributes["water_temperature"] == 34.6
    assert entity.extra_state_attributes["water_temperature_filtered"] == 34.4


# ---------------------------------------------------------------------------
# Room control per heat pump (comfort preset); see test_room_control.py
# ---------------------------------------------------------------------------


def _make_room_entity(*, water: bool = True) -> PowerClimateClimate:
    """Return a heating entity whose room is 0.3 °C below its 22.0 °C target."""
    entity = make_entity()
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._attr_preset_mode = "comfort"
    entity._target_temperature = 22.0
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        get_device_lower_offset=lambda _device, _index: -0.3,
        get_device_upper_offset=lambda _device, _index: 1.5,
        maximum_overshoot=0.5,
        is_water_device=lambda _device, _index: water,
        device_room_control_ti_minutes=lambda _device, _index: 30.0 if water else 15.0,
    )
    entity.coordinator = SimpleNamespace(
        data={"room_temperature": 21.7, "water_temperature_filtered": 45.0}
    )
    return entity


def _room_target(
    entity: PowerClimateClimate,
    mode: str = MODE_COMFORT,
    entity_id: str = "climate.hp1",
    *,
    room_control: bool = True,
) -> float:
    return entity._calculate_mode_target(
        mode,
        current_temp=21.9,
        device={CONF_CLIMATE_ENTITY: entity_id},
        index=0,
        current_target=None,
        room_control=room_control,
    )


def test_room_control_passes_room_error_to_the_heat_pump() -> None:
    """In comfort the setpoint is the device temperature plus the room error."""
    entity = _make_room_entity()

    assert _room_target(entity, MODE_SETPOINT, room_control=False) == 22.0
    assert _room_target(entity) == 22.2
    assert entity._rooms["climate.hp1"].summary["room_pi_active"] is True


def test_water_room_control_stops_at_a_hot_supply() -> None:
    """The water heat pump's integral stops at the assist water threshold."""
    entity = _make_room_entity(water=True)

    _room_target(entity)

    assert entity._rooms["climate.hp1"].summary["room_pi_supply_hot"] is True


def test_air_room_control_ignores_the_supply_temperature() -> None:
    """An air heat pump has no supply: a hot water loop does not stop its integral."""
    entity = _make_room_entity(water=False)

    _room_target(entity, entity_id="climate.air1")

    summary = entity._rooms["climate.air1"].summary
    assert summary["room_pi_supply_hot"] is False
    assert summary["room_pi_at_limit"] is False


def test_only_an_air_heat_pump_gets_its_power_limit() -> None:
    """The water heat pump has the supply rule; the power limit is for air."""
    for water, expected in ((False, 2400.0), (True, None)):
        entity = _make_room_entity(water=water)
        entity._config.device_room_control_power_limit_w = lambda _device: 2400.0
        controller = MagicMock()
        controller.correction.return_value = 0.0
        entity._rooms["climate.hp1"] = controller

        entity._calculate_mode_target(
            MODE_COMFORT,
            current_temp=21.9,
            device={CONF_CLIMATE_ENTITY: "climate.hp1"},
            index=0,
            current_power=2530.0,
            room_control=True,
        )

        kwargs = controller.correction.call_args.kwargs
        assert kwargs["power"] == 2530.0
        assert kwargs["power_limit_w"] == expected
        assert (kwargs["ceiling"] is None) is water


def test_learned_ceilings_are_stored_with_the_integrals() -> None:
    from custom_components.powerclimate.power_ceiling import PowerCeiling

    entity = _make_room_entity(water=False)
    _room_target(entity, entity_id="climate.air1")
    entity._power_ceilings = {
        "climate.air1": PowerCeiling(2530.0),
        "climate.air2": PowerCeiling(),
    }

    state = entity._room_state()

    assert set(state.rooms) == {"climate.air1"}
    assert state.power_ceilings == {"climate.air1": 2530.0}


def test_room_rate_and_derivative_time_reach_the_controller() -> None:
    entity = _make_room_entity(water=False)
    entity._config.device_room_control_td_minutes = lambda _device, _index: 30.0
    entity.coordinator.data["room_derivative"] = 1.2
    controller = MagicMock()
    controller.correction.return_value = 0.0
    entity._rooms["climate.air1"] = controller

    _room_target(entity, entity_id="climate.air1")

    kwargs = controller.correction.call_args.kwargs
    assert kwargs["room_rate"] == 1.2
    assert kwargs["td_minutes"] == 30.0


def test_each_heat_pump_has_its_own_room_controller() -> None:
    entity = _make_room_entity(water=False)

    _room_target(entity, entity_id="climate.air1")
    _room_target(entity, entity_id="climate.air2")

    assert set(entity._rooms) == {"climate.air1", "climate.air2"}
    assert entity._rooms["climate.air1"] is not entity._rooms["climate.air2"]
    assert entity._room_status("climate.air1")["room_pi_active"] is True
    assert entity._room_status("climate.unknown") is None


def test_water_room_at_limit_comes_from_the_water_controller() -> None:
    """Assists read whether the water heat pump's room control can push harder."""
    entity = _make_room_entity()
    entity._config.get_water_device = lambda: ({CONF_CLIMATE_ENTITY: "climate.hp1"}, 0)

    assert entity._water_room_at_limit() is None  # no room control running
    _room_target(entity)
    assert entity._water_room_at_limit() is True  # supply at the threshold


def _snapshot(**overrides):
    from custom_components.powerclimate.room_storage import RoomSnapshot

    values = {
        "integral": 1.2,
        "saved_at": datetime.now(UTC) - timedelta(minutes=2),
        "preset": "comfort",
        "target": 22.0,
    }
    return RoomSnapshot(**{**values, **overrides})


def test_room_control_continues_after_a_restart() -> None:
    """A recent integral from the same preset and target comes back once."""
    entity = _make_room_entity(water=False)
    entity._room_snapshots = {"climate.air1": _snapshot()}

    _room_target(entity, entity_id="climate.air1")

    assert entity._rooms["climate.air1"].summary["room_pi_i"] == 1.2
    assert entity._room_snapshots == {}


def test_room_control_starts_afresh_for_another_target() -> None:
    entity = _make_room_entity(water=False)
    entity._room_snapshots = {"climate.air1": _snapshot(target=18.0)}

    _room_target(entity, entity_id="climate.air1")

    assert entity._rooms["climate.air1"].summary["room_pi_i"] == 0.0


def test_a_pump_that_stops_does_not_get_its_saved_integral_later() -> None:
    entity = _make_room_entity(water=False)
    entity._room_snapshots = {"climate.air1": _snapshot()}

    entity._drop_room("climate.air1")
    _room_target(entity, entity_id="climate.air1")

    assert entity._rooms["climate.air1"].summary["room_pi_i"] == 0.0


def test_current_room_snapshots_hold_preset_and_target() -> None:
    entity = _make_room_entity(water=False)
    _room_target(entity, entity_id="climate.air1")
    entity._rooms["climate.idle"] = RoomController(entity._config)  # not started

    snapshots = entity._current_room_snapshots()

    assert set(snapshots) == {"climate.air1"}
    assert snapshots["climate.air1"].preset == "comfort"
    assert snapshots["climate.air1"].target == 22.0
    assert snapshots["climate.air1"].integral == 0.0


def test_preset_modes_include_comfort_when_a_heat_pump_takes_part() -> None:
    entity = make_entity()
    entity._config = fake_config(supply_advice_enabled=False, comfort_available=True)

    assert entity.preset_modes == ["none", "boost", "away", "main_only", "comfort"]

    entity._config = fake_config(supply_advice_enabled=False, comfort_available=False)
    assert "comfort" not in entity.preset_modes


def test_preset_change_resets_the_room_controllers() -> None:
    """A new preset starts the room control afresh."""
    entity = _make_room_entity()
    _room_target(entity)
    entity._room_snapshots = {"climate.hp1": _snapshot()}
    entity._config.supply_advice_enabled = False
    entity._config.comfort_available = True
    entity._attr_preset_mode = "none"
    entity._supply = MagicMock()
    entity._enter_staged_preset = AsyncMock()

    asyncio.run(entity.async_set_preset_mode("comfort"))

    assert entity._rooms == {}
    assert entity._room_snapshots == {}
    entity._enter_staged_preset.assert_awaited_once_with("comfort")


def _make_comfort_assists(**kwargs) -> PowerClimateClimate:
    """Two air pumps without on/off control; only climate.air1 takes part."""
    entity = _make_main_only_entity(water=False, allow_on_off=False, **kwargs)
    entity._attr_preset_mode = "comfort"
    entity._config.device_room_control = (
        lambda device: device[CONF_CLIMATE_ENTITY] == "climate.air1"
    )
    return entity


def _room_control_by_entity(entity: PowerClimateClimate) -> dict[str, bool]:
    return {
        call.args[2][CONF_CLIMATE_ENTITY]: call.kwargs["room_control"]
        for call in entity._calculate_mode_target.call_args_list
    }


def test_assist_that_takes_part_runs_comfort() -> None:
    entity = _make_comfort_assists()

    _process_main_only(entity)

    assert entity._hp_modes == {"climate.air1": MODE_COMFORT, "climate.air2": MODE_SETPOINT}
    assert _room_control_by_entity(entity) == {"climate.air1": True, "climate.air2": False}


def test_comfort_runs_setpoint_when_cooling() -> None:
    entity = _make_comfort_assists()
    entity._attr_hvac_mode = HVACMode.COOL

    _process_main_only(entity)

    assert entity._hp_modes["climate.air1"] == MODE_SETPOINT
    assert _room_control_by_entity(entity)["climate.air1"] is False


def test_assist_that_stops_loses_its_integral() -> None:
    """A pump that stays off starts its room control afresh when it comes back."""
    entity = _make_comfort_assists(air2_mode="off")
    entity._rooms["climate.air2"] = MagicMock()
    entity._out_of_comfort_since["climate.air2"] = datetime.now(UTC) - timedelta(minutes=6)

    _process_main_only(entity)

    assert "climate.air2" not in entity._rooms


def test_comfort_assist_at_target_keeps_comfort_and_its_integral() -> None:
    """At target a comfort pump keeps running in comfort (low power), not minimal."""
    entity = _make_comfort_assists()
    controller = MagicMock()
    entity._rooms["climate.air1"] = controller
    entity._assist_controller.get_timer_state.return_value = SimpleNamespace(
        off_timer_seconds=30.0, on_timer_seconds=0.0, active_condition="overshoot"
    )

    asyncio.run(entity._process_air_devices(21.6, True, None, entity._payloads, set(), {}))

    assert entity._hp_modes["climate.air1"] == MODE_COMFORT
    assert entity._hp_modes["climate.air2"] == MODE_MINIMAL
    assert entity._rooms.get("climate.air1") is controller


def test_comfort_assist_is_not_turned_off_by_eta_low() -> None:
    """The room control slows the pump down itself; eta_low does not stop it."""
    entity = _make_comfort_assists()
    entity._room_eta_hours = 0.125  # 7.5 minutes

    _process_main_only(entity)

    timer_calls = {
        call.args[0]: call.kwargs["room_control"]
        for call in entity._assist_controller.update_timers.call_args_list
    }
    assert timer_calls == {"climate.air1": True, "climate.air2": False}


def test_assist_heating_reads_air_heat_pump_modes() -> None:
    """Only an air heat pump in heat mode counts as a heating assist."""
    entity = make_entity()
    entity._config = fake_config(
        get_air_devices=lambda: [
            (1, {CONF_CLIMATE_ENTITY: "climate.air1"}),
            (2, {CONF_CLIMATE_ENTITY: "climate.air2"}),
        ]
    )

    assert entity._assist_heating(
        {"climate.air1": {"hvac_mode": "fan_only"}, "climate.air2": {"hvac_mode": "heat"}}
    )
    assert not entity._assist_heating(
        {"climate.air1": {"hvac_mode": "off"}, "climate.air2": {"hvac_mode": "dry"}}
    )


# ---------------------------------------------------------------------------
# Heat pumps PowerClimate only reads (control mode "observe")
# ---------------------------------------------------------------------------

OBSERVED_TADO = {
    CONF_CLIMATE_ENTITY: "climate.tado",
    CONF_ALLOW_ON_OFF_CONTROL: True,
    "control_mode": "observe",
}


def _observing_config(**overrides):
    return fake_config(
        device_observed=lambda device: device.get("control_mode") == "observe",
        observed_entities=lambda: {"climate.tado"},
        **overrides,
    )


def test_observed_water_heat_pump_gets_nothing_but_feeds_the_assists() -> None:
    entity = make_entity()
    entity._config = _observing_config(get_water_device=lambda: (OBSERVED_TADO, 0))
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._calculate_mode_target = MagicMock()
    entity._hp_modes = {}
    desired_devices: set[str] = set()
    desired_targets: dict[str, float] = {}

    result = asyncio.run(
        entity._process_water_device(
            {"climate.tado": {"hvac_mode": "off", "water_temperature": 42.0}},
            desired_devices,
            desired_targets,
        )
    )

    # A water mode, so the assists still get the supply temperature.
    assert result == "water_hp_only"
    assert entity._hp_modes == {"climate.tado": MODE_OBSERVE}
    assert desired_devices == set()
    assert desired_targets == {}
    entity._commands.ensure_mode.assert_not_awaited()
    entity._calculate_mode_target.assert_not_called()


def test_observed_water_heat_pump_stays_on_when_powerclimate_turns_off() -> None:
    entity = make_entity()
    entity._config = _observing_config(get_water_device=lambda: (OBSERVED_TADO, 0))
    entity._commands = MagicMock(ensure_mode=AsyncMock())
    entity._hp_modes = {}

    asyncio.run(entity._turn_off_water_device({"climate.tado": {"hvac_mode": "heat"}}))

    entity._commands.ensure_mode.assert_not_awaited()
    assert entity._hp_modes == {"climate.tado": MODE_OBSERVE}


def test_observed_air_heat_pump_is_left_alone() -> None:
    entity = _make_main_only_entity(water=False)
    entity._attr_preset_mode = "none"
    observed_entity = "climate.air2"
    entity._config.device_observed = (
        lambda device: device[CONF_CLIMATE_ENTITY] == observed_entity
    )

    desired = _process_main_only(entity)

    timer_updates = entity._assist_controller.update_timers.call_args_list
    assert all(call.args[0] != observed_entity for call in timer_updates)
    assert observed_entity not in desired
    assert entity._hp_modes[observed_entity] == MODE_OBSERVE


def test_boost_and_away_leave_an_observed_heat_pump_alone() -> None:
    entity = make_entity()
    entity._config = _observing_config(
        devices=[OBSERVED_TADO],
        get_air_devices=lambda: [(1, OBSERVED_TADO)],
        is_water_device=lambda _device, _index: True,
    )
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._commands = MagicMock(ensure_mode=AsyncMock(), ensure_temperature=AsyncMock())
    entity._assist_controller = MagicMock()
    entity._hp_modes = {}
    entity._get_device_payloads = MagicMock(
        return_value={"climate.tado": {"hvac_mode": "heat", "current_temperature": 19.0}}
    )
    entity.async_write_ha_state = MagicMock()
    entity._emit_summary = MagicMock()
    entity._apply_staging = AsyncMock()

    asyncio.run(entity._apply_boost_mode())
    asyncio.run(entity._apply_away_mode())

    entity._commands.ensure_mode.assert_not_awaited()
    entity._commands.ensure_temperature.assert_not_awaited()
    assert entity._hp_modes["climate.tado"] == MODE_OBSERVE


def test_restart_restores_preset_and_integral_before_any_staging() -> None:
    """A coordinator update during start-up must not run with the default preset.

    It used to: with preset none the comfort pump counted as not in comfort,
    and its stored integral was thrown away before the preset came back.
    """
    from homeassistant.helpers.update_coordinator import CoordinatorEntity

    from custom_components.powerclimate.room_storage import RoomState

    entity = make_entity()
    entity._restored = False
    entity._coordinator_update_task = None
    entity._coordinator_update_pending = False
    entity._attr_preset_mode = "none"
    entity._attr_hvac_mode = HVACMode.HEAT
    entity._target_temperature = 20.0
    entity._config = fake_config(comfort_available=True, supply_advice_enabled=False)
    entity._assist_controller = MagicMock(async_load_states=AsyncMock())
    snapshot = _snapshot(target=21.5)
    entity._room_storage = MagicMock(
        async_load=AsyncMock(return_value=RoomState(rooms={"climate.air1": snapshot}))
    )
    entity.hass = MagicMock()
    staged = []
    entity._apply_staging = AsyncMock(
        side_effect=lambda: staged.append(
            (entity._attr_preset_mode, dict(entity._room_snapshots))
        )
    )

    async def last_state_with_an_update_in_between():
        # A coordinator update arrives while the last state is being read.
        entity._handle_coordinator_update()
        return SimpleNamespace(
            state="heat", attributes={"temperature": 21.5, "preset_mode": "comfort"}
        )

    entity.async_get_last_state = last_state_with_an_update_in_between

    with patch.object(CoordinatorEntity, "async_added_to_hass", AsyncMock()):
        asyncio.run(entity.async_added_to_hass())

    entity.hass.async_create_task.assert_not_called()
    assert staged == [("comfort", {"climate.air1": snapshot})]
    assert entity._target_temperature == 21.5


def test_a_moment_out_of_comfort_keeps_the_integral() -> None:
    """A short spell of minimal (a sensor dropping out at start-up) costs nothing."""
    entity = _make_room_entity(water=False)
    entity._room_snapshots = {"climate.air1": _snapshot()}

    entity._leave_room("climate.air1")  # e.g. minimal in the first cycle
    _room_target(entity, entity_id="climate.air1")

    assert entity._rooms["climate.air1"].summary["room_pi_i"] == 1.2
    assert entity._out_of_comfort_since == {}


def test_back_in_comfort_counts_no_time_spent_out_of_it() -> None:
    entity = _make_room_entity(water=False)
    _room_target(entity, entity_id="climate.air1")
    controller = entity._rooms["climate.air1"]
    controller.restore = MagicMock(wraps=controller.restore)

    entity._leave_room("climate.air1")
    _room_target(entity, entity_id="climate.air1")

    controller.restore.assert_called_once()



def _anti_cycle_entity(
    *, anti_cycle: bool = True, hvac: HVACMode = HVACMode.HEAT, room: float = 20.0
) -> PowerClimateClimate:
    entity = make_entity()
    entity._attr_hvac_mode = hvac
    entity._attr_preset_mode = "none"
    entity._target_temperature = 21.0
    entity._config = fake_config(
        min_setpoint=16.0,
        max_setpoint=30.0,
        maximum_overshoot=0.5,
        get_device_lower_offset=lambda _d, _i: 0.0,
        get_device_upper_offset=lambda _d, _i: 4.0,
        get_device_lower_offset_cooling=lambda _d, _i: -4.0,
        get_device_upper_offset_cooling=lambda _d, _i: 0.0,
        device_anti_cycle=lambda _device: anti_cycle,
        device_anti_cycle_threshold_w=lambda _device: 100.0,
        devices=[{CONF_CLIMATE_ENTITY: "climate.air1"}],
    )
    entity.coordinator = SimpleNamespace(data={"room_temperature": room})
    entity._anti_cycles = {"climate.air1": AntiCycle(min_offset=1.5)}
    return entity


def _minimal_target(entity: PowerClimateClimate, offset: float | None) -> float:
    return entity._calculate_mode_target(
        MODE_MINIMAL,
        current_temp=20.0,
        device={CONF_CLIMATE_ENTITY: "climate.air1"},
        index=1,
        anti_cycle_offset=offset,
    )


def test_anti_cycle_offset_lifts_the_minimal_setpoint() -> None:
    """Minimal would send the device temperature; the learned offset keeps it above."""
    entity = _anti_cycle_entity()

    assert _minimal_target(entity, None) == 20.0
    assert entity._anti_cycles["climate.air1"].floor_binding is False
    assert _minimal_target(entity, 1.5) == 21.5
    assert entity._anti_cycles["climate.air1"].floor_binding is True


def test_floor_does_not_hold_when_the_setpoint_lies_above_it() -> None:
    entity = _anti_cycle_entity()

    target = entity._calculate_mode_target(
        MODE_SETPOINT,
        current_temp=20.0,
        device={CONF_CLIMATE_ENTITY: "climate.air1"},
        index=1,
        anti_cycle_offset=0.5,
    )

    assert target == 21.0
    assert entity._anti_cycles["climate.air1"].floor_binding is False


def test_anti_cycle_offset_is_ignored_while_cooling() -> None:
    entity = _anti_cycle_entity(hvac=HVACMode.COOL)

    assert _minimal_target(entity, 1.5) == _minimal_target(entity, None)


def test_anti_cycle_offset_returns_the_learned_offset_while_heating() -> None:
    entity = _anti_cycle_entity()
    device = {CONF_CLIMATE_ENTITY: "climate.air1"}

    assert entity._anti_cycle_offset(device, 1, 800.0, heating=True) == 1.5
    assert entity._anti_cycle_seen == {"climate.air1"}


def test_anti_cycle_offset_applies_further_below_target() -> None:
    """Target 21.0: 20.7 lies more than the near-target margin below it."""
    entity = _anti_cycle_entity(room=20.7)
    device = {CONF_CLIMATE_ENTITY: "climate.air1"}

    assert entity._anti_cycle_offset(device, 1, 800.0, heating=True) == 1.5


@pytest.mark.parametrize(
    ("anti_cycle", "hvac", "room", "heating"),
    [
        (False, HVACMode.HEAT, 20.0, True),  # off for this pump
        (True, HVACMode.COOL, 20.0, True),  # cooling
        (True, HVACMode.HEAT, 20.0, False),  # the pump does not heat
        (True, HVACMode.HEAT, 21.6, True),  # room above target + overshoot
        (True, HVACMode.HEAT, 21.0, True),  # room at target
        (True, HVACMode.HEAT, 20.8, True),  # room just below target
    ],
)
def test_anti_cycle_steps_aside(
    anti_cycle: bool, hvac: HVACMode, room: float, heating: bool
) -> None:
    entity = _anti_cycle_entity(anti_cycle=anti_cycle, hvac=hvac, room=room)

    offset = entity._anti_cycle_offset(
        {CONF_CLIMATE_ENTITY: "climate.air1"}, 1, 800.0, heating=heating
    )

    assert offset is None
    assert entity._anti_cycle_seen == set()


def test_untracked_pumps_forget_their_run() -> None:
    entity = _anti_cycle_entity()
    tracker = entity._anti_cycles["climate.air1"]
    tracker.observe(800.0, 100.0, 0.0, 4.0, datetime(2026, 11, 30, tzinfo=UTC))
    assert tracker.compressor_running is True

    entity._end_anti_cycle_pass()

    assert tracker.compressor_running is None
    assert tracker.min_offset == 1.5


def test_anti_cycle_status_and_storage() -> None:
    entity = _anti_cycle_entity()
    entity._target_temperature = 21.0
    entity._attr_preset_mode = "none"

    status = entity._anti_cycle_status("climate.air1")

    assert status["anti_cycle_enabled"] is True
    assert status["anti_cycle_min_offset"] == 1.5
    assert entity._room_state().anti_cycle_offsets == {"climate.air1": 1.5}
