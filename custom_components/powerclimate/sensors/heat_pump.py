"""Per-heat-pump sensors: the mode and the room control correction."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory

from ..const import (
    MODE_BOOST,
    MODE_COMFORT,
    MODE_MINIMAL,
    MODE_OBSERVE,
    MODE_OFF,
    MODE_SETPOINT,
    MODE_SUPPLY_ADVICE,
)
from .common import SummaryPayloadSensor

ROOM_PI_ATTRIBUTES = (
    "room_pi_active",
    "room_pi_error",
    "room_pi_p",
    "room_pi_d",
    "room_pi_i",
    "room_pi_integrating",
    "room_pi_supply_hot",
    "room_pi_assist_running",
    "room_pi_power_limited",
    "room_pi_power_ceiling_w",
    "room_pi_at_limit",
    "room_pi_ramp_limited",
)


class PowerClimateHeatPumpModeSensor(SummaryPayloadSensor):
    """The mode PowerClimate runs a heat pump in, with its status as attributes."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        MODE_OFF,
        MODE_MINIMAL,
        MODE_SETPOINT,
        MODE_BOOST,
        MODE_SUPPLY_ADVICE,
        MODE_COMFORT,
        MODE_OBSERVE,
    ]
    _attr_icon = "mdi:engine-outline"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        role: str,
        label: str,
    ) -> None:
        """Initialize the heat pump mode sensor."""
        super().__init__(
            hass,
            entry,
            translation_key="hp_mode",
            unique_id_prefix=f"powerclimate_text_{role}_behavior",
        )
        self._role = role
        self._attr_translation_placeholders = {"label": label}

    @property
    def native_value(self) -> str | None:
        return self._hp_entry().get("powerclimate_mode")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # The room control has its own sensor.
        return {
            key: value
            for key, value in self._hp_entry().items()
            if key not in ("role", "room_control")
        }

    def _hp_entry(self) -> dict[str, Any]:
        return hp_status_entry(self._payload, self._role)


def hp_status_entry(payload: dict[str, Any] | None, role: str) -> dict[str, Any]:
    """Return a heat pump's entry of the summary's hp_status list."""
    for entry in (payload or {}).get("hp_status") or []:
        if entry.get("role") == role:
            return entry
    return {}


class PowerClimateRoomCorrectionSensor(SummaryPayloadSensor):
    """Correction the room control applies to one heat pump (comfort preset)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:home-thermometer-outline"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        role: str,
        label: str,
    ) -> None:
        """Initialize the room correction sensor of one heat pump."""
        super().__init__(
            hass,
            entry,
            translation_key="room_correction",
            unique_id_prefix=f"powerclimate_room_correction_{role}",
        )
        self._role = role
        self._attr_translation_placeholders = {"label": label}

    def _room_control(self) -> dict[str, Any]:
        return hp_status_entry(self._payload, self._role).get("room_control") or {}

    @property
    def native_value(self) -> float | None:
        value = self._room_control().get("room_pi_correction")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        room_control = self._room_control()
        return {key: room_control.get(key) for key in ROOM_PI_ATTRIBUTES}
