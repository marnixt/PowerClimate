"""Shared step handlers for PowerClimate config and options flows.

This module provides shared logic between ConfigFlow and OptionsFlow,
reducing code duplication and ensuring consistent behavior.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import data_entry_flow
from homeassistant.helpers.selector import selector

from .const import (
    CONF_ALLOW_ON_OFF_CONTROL,
    CONF_ANTI_CYCLE,
    CONF_ANTI_CYCLE_POWER_THRESHOLD_W,
    CONF_ASSIST_OFF_ETA_THRESHOLD_MINUTES,
    CONF_ASSIST_ON_ETA_THRESHOLD_MINUTES,
    CONF_CLIMATE_ENTITY,
    CONF_CONTROL_MODE,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_DEVICE_ROLE,
    CONF_DEVICE_TEMPERATURE_SENSOR,
    CONF_DEVICES,
    CONF_ENERGY_SENSOR,
    CONF_ENTRY_NAME,
    CONF_LOWER_SETPOINT_OFFSET_COOLING,
    CONF_LOWER_SETPOINT_OFFSET_HEATING,
    CONF_MAX_SETPOINT_OVERRIDE,
    CONF_MIN_SETPOINT_OVERRIDE,
    CONF_MIRROR_CLIMATE_ENTITIES,
    CONF_ROOM_CONTROL,
    CONF_ROOM_CONTROL_POWER_LIMIT_W,
    CONF_ROOM_CONTROL_TD_MINUTES,
    CONF_ROOM_CONTROL_TI_MINUTES,
    CONF_ROOM_SENSORS,
    CONF_SUPPLY_ADVICE_SENSOR,
    CONF_UPPER_SETPOINT_OFFSET_COOLING,
    CONF_UPPER_SETPOINT_OFFSET_HEATING,
    CONF_WATER_SENSOR,
    CONTROL_MODE_CONTROLLED,
    CONTROL_MODE_OBSERVE,
    DEFAULT_ANTI_CYCLE_POWER_THRESHOLD_W,
    DEFAULT_ENTRY_NAME,
    DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST,
    DEFAULT_LOWER_SETPOINT_OFFSET_COOLING,
    DEFAULT_LOWER_SETPOINT_OFFSET_HP1,
    DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    DEFAULT_ROOM_CONTROL_TD_MINUTES_WATER,
    DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
    DEFAULT_ROOM_CONTROL_TI_MINUTES_WATER,
    DEFAULT_UPPER_SETPOINT_OFFSET_ASSIST,
    DEFAULT_UPPER_SETPOINT_OFFSET_COOLING,
    DEFAULT_UPPER_SETPOINT_OFFSET_HP1,
    DEVICE_ROLE_AIR,
    DEVICE_ROLE_WATER,
)
from .number_options import (
    ADVANCED_OPTIONS,
    ASSIST_OPTIONS,
    SETPOINT_OPTIONS,
    SUPPLY_PI_OPTIONS,
    NumberOption,
    number_default,
)
from .utils import generate_device_id, generate_device_name, safe_float
from .utils import parse_offset_with_default as parse_offset

# Field names for UI toggles (not stored in data)
FIELD_WATER_CLIMATE = "water_climate_entity_id"
FIELD_AIR_CLIMATES = "air_climate_entity_ids"
# Heat pumps among the selected ones that PowerClimate only reads.
FIELD_OBSERVED_CLIMATES = "observed_climate_entity_ids"


# --- Utility Functions ---


def entity_selector(domain: str, multiple: bool = False) -> Any:
    """Create an entity selector for the given domain."""
    return selector({"entity": {"domain": [domain], "multiple": multiple}})


def text_selector() -> Any:
    """Create a text input selector."""
    return selector({"text": {}})


def lower_offset_selector() -> Any:
    """Create an input box for lower offset values (-6 to 3)."""
    return selector(
        {"number": {"min": -6, "max": 3, "step": 0.1, "mode": "box"}}
    )


def upper_offset_selector() -> Any:
    """Create an input box for upper offset values (-3 to 6)."""
    return selector(
        {"number": {"min": -3, "max": 6, "step": 0.1, "mode": "box"}}
    )


def ti_minutes_selector() -> Any:
    """Create a selector for the room control's integral time in minutes."""
    return selector(
        {"number": {"min": 5, "max": 240, "step": 1, "unit_of_measurement": "min"}}
    )


def td_minutes_selector() -> Any:
    """Create a selector for the room control's derivative time in minutes."""
    return selector(
        {"number": {"min": 0, "max": 120, "step": 1, "unit_of_measurement": "min"}}
    )


def power_limit_selector() -> Any:
    """Create a selector for the power at which an air heat pump is at its maximum."""
    return selector(
        {"number": {"min": 0, "max": 20000, "step": 50, "unit_of_measurement": "W"}}
    )


def room_control_power_limit_input(user_input: dict[str, Any]) -> float | None:
    """Return the submitted power limit; empty or 0 means no limit."""
    value = safe_float(user_input.get(CONF_ROOM_CONTROL_POWER_LIMIT_W))
    return value if value is not None and value > 0 else None


def device_temperature_field(defaults: dict[str, Any]) -> dict[Any, Any]:
    """Return the optional device temperature sensor field (clearable)."""
    return build_fields(
        defaults,
        ((CONF_DEVICE_TEMPERATURE_SENSOR, entity_selector("sensor")),),
        clearable=True,
    )


def device_temperature_input(user_input: dict[str, Any]) -> str | None:
    """Return the submitted device temperature sensor; empty means none."""
    value = str(user_input.get(CONF_DEVICE_TEMPERATURE_SENSOR) or "").strip()
    return value or None


def anti_cycle_threshold_selector() -> Any:
    """Create a selector for the power from which a compressor counts as running."""
    return selector(
        {"number": {"min": 1, "max": 5000, "step": 10, "unit_of_measurement": "W"}}
    )


def anti_cycle_fields() -> tuple[tuple[str, Any], ...]:
    """Return the anti-cycling fields of a device's control section."""
    return (
        (CONF_ANTI_CYCLE, bool),
        (CONF_ANTI_CYCLE_POWER_THRESHOLD_W, anti_cycle_threshold_selector()),
    )


def anti_cycle_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Return the submitted anti-cycling settings."""
    threshold = safe_float(user_input.get(CONF_ANTI_CYCLE_POWER_THRESHOLD_W))
    return {
        CONF_ANTI_CYCLE: bool(user_input.get(CONF_ANTI_CYCLE, False)),
        CONF_ANTI_CYCLE_POWER_THRESHOLD_W: (
            threshold
            if threshold is not None and threshold > 0
            else DEFAULT_ANTI_CYCLE_POWER_THRESHOLD_W
        ),
    }


def room_control_fields() -> tuple[tuple[str, Any], ...]:
    """Return the room control fields of a device's control section."""
    return (
        (CONF_ROOM_CONTROL, bool),
        (CONF_ROOM_CONTROL_TI_MINUTES, ti_minutes_selector()),
        (CONF_ROOM_CONTROL_TD_MINUTES, td_minutes_selector()),
    )


def room_control_input(
    user_input: dict[str, Any], default_ti: float, default_td: float
) -> dict[str, Any]:
    """Return the submitted room control settings of a device."""
    ti_minutes = safe_float(user_input.get(CONF_ROOM_CONTROL_TI_MINUTES), default_ti)
    td_minutes = safe_float(user_input.get(CONF_ROOM_CONTROL_TD_MINUTES), default_td)
    return {
        CONF_ROOM_CONTROL: bool(user_input.get(CONF_ROOM_CONTROL, False)),
        CONF_ROOM_CONTROL_TI_MINUTES: ti_minutes if ti_minutes and ti_minutes > 0 else default_ti,
        CONF_ROOM_CONTROL_TD_MINUTES: (
            td_minutes if td_minutes is not None and td_minutes >= 0 else default_td
        ),
    }


def number_fields(
    defaults: dict[str, Any],
    options: tuple[NumberOption, ...],
) -> dict[Any, Any]:
    """Build number selector fields for the given options."""
    return build_fields(
        defaults,
        tuple(
            (
                option.key,
                selector(
                    {
                        "number": {
                            "min": option.min,
                            "max": option.max,
                            "step": option.step,
                            **({"unit_of_measurement": option.unit} if option.unit else {}),
                        }
                    }
                ),
            )
            for option in options
        ),
    )


def number_defaults(
    base: dict[str, Any],
    options: tuple[NumberOption, ...],
) -> dict[str, Any]:
    """Return the stored value of each option, or its default."""
    return {option.key: base.get(option.key, option.default) for option in options}


def submitted_numbers(
    user_input: dict[str, Any],
    options: tuple[NumberOption, ...],
) -> dict[str, Any]:
    """Return the submitted options; a missing one keeps its stored value."""
    return {option.key: user_input[option.key] for option in options if option.key in user_input}


def sectioned_schema(
    sections: tuple[tuple[str, dict[Any, Any], bool], ...],
) -> vol.Schema:
    """Build a schema from named collapsible sections."""
    return vol.Schema(
        {
            vol.Required(name): data_entry_flow.section(
                vol.Schema(fields), {"collapsed": collapsed}
            )
            for name, fields, collapsed in sections
        }
    )


def flatten_section_data(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten nested section values returned by Home Assistant forms."""
    flattened: dict[str, Any] = {}
    for key, value in user_input.items():
        if isinstance(value, dict):
            flattened.update(value)
        else:
            flattened[key] = value
    return flattened


def build_fields(
    defaults: dict[str, Any],
    fields: tuple[tuple[str, Any], ...],
    *,
    required: bool = False,
    clearable: bool = False,
) -> dict[Any, Any]:
    """Build schema fields prefilled from the current configuration.

    Home Assistant omits an emptied optional selector from the submitted data,
    and a schema ``default`` would then put the old value back. Clearable
    fields are therefore prefilled with a ``suggested_value`` instead, so a
    missing key reaches the processor and means "cleared".
    """
    field_type = vol.Required if required else vol.Optional

    def marker(key: str) -> Any:
        value = defaults.get(key)
        if value is None:
            return field_type(key)
        if clearable:
            return field_type(key, description={"suggested_value": value})
        return field_type(key, default=value)

    return {marker(key): schema_value for key, schema_value in fields}


def parse_offset_pair(
    user_input: dict[str, Any],
    lower_key: str,
    lower_default: float,
    upper_key: str,
    upper_default: float,
    errors: dict[str, str],
    *,
    compare_invalid: bool = False,
) -> tuple[float, float]:
    """Parse and validate a lower/upper offset pair."""
    lower, lower_valid = parse_offset(
        user_input.get(lower_key, lower_default),
        lower_default,
    )
    if not lower_valid:
        errors[lower_key] = "invalid"

    upper, upper_valid = parse_offset(
        user_input.get(upper_key, upper_default),
        upper_default,
    )
    if not upper_valid:
        errors[upper_key] = "invalid"

    if (compare_invalid or lower_valid and upper_valid) and lower > upper:
        errors["base"] = "invalid_offsets"
        errors.setdefault(lower_key, "invalid")
        errors.setdefault(upper_key, "invalid")

    return lower, upper


def entry_name_from_input(
    user_input: dict[str, Any] | None,
    base: dict[str, Any] | None = None,
) -> str:
    """Extract entry name from user input or base config."""
    raw = None
    if user_input:
        raw = user_input.get(CONF_ENTRY_NAME)
    if raw is None and base:
        raw = base.get(CONF_ENTRY_NAME)
    if raw is None:
        return DEFAULT_ENTRY_NAME
    text = str(raw).strip()
    return text or DEFAULT_ENTRY_NAME


def split_devices_by_role(
    base: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Split devices into the water device and air devices based on role.

    Devices without a valid role are ignored, matching ConfigAccessor.
    """
    water_device = None
    air_devices: list[dict[str, Any]] = []

    for device in (base or {}).get(CONF_DEVICES, []):
        if not isinstance(device, dict):
            continue
        role = device.get(CONF_DEVICE_ROLE)
        if role == DEVICE_ROLE_WATER and water_device is None:
            water_device = dict(device)
        elif role == DEVICE_ROLE_AIR:
            air_devices.append(dict(device))

    return water_device, air_devices


# --- Global Setup Step ---


def global_form_defaults(
    base: dict[str, Any] | None,
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for the global setup form."""
    defaults: dict[str, Any] = {}
    base = base or {}
    defaults[CONF_ENTRY_NAME] = base.get(CONF_ENTRY_NAME, DEFAULT_ENTRY_NAME)
    if base.get(CONF_ROOM_SENSORS) is not None:
        defaults[CONF_ROOM_SENSORS] = base.get(CONF_ROOM_SENSORS)
    if base.get(CONF_MIRROR_CLIMATE_ENTITIES) is not None:
        defaults[CONF_MIRROR_CLIMATE_ENTITIES] = base.get(CONF_MIRROR_CLIMATE_ENTITIES)
    if user_input:
        defaults.update(user_input)
    return defaults


def build_global_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build schema for the global setup form."""
    general_fields = build_fields(
        defaults,
        (
            (CONF_ENTRY_NAME, text_selector()),
            (CONF_ROOM_SENSORS, entity_selector("sensor", multiple=True)),
        ),
        required=True,
    )
    mirror_fields = build_fields(
        defaults,
        ((CONF_MIRROR_CLIMATE_ENTITIES, entity_selector("climate", multiple=True)),),
        clearable=True,
    )
    return sectioned_schema(
        (("general", general_fields, False), ("mirrors", mirror_fields, True))
    )


def process_global_input(
    user_input: dict[str, Any],
    base: dict[str, Any] | None,
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """Process global setup form input.

    Returns:
        Tuple of (entry_name, data, errors).
    """
    errors: dict[str, str] = {}
    room_sensors = user_input.get(CONF_ROOM_SENSORS)
    if not isinstance(room_sensors, list) or len(room_sensors) == 0:
        errors["base"] = "room_sensor_required"
        room_sensors = []
    else:
        seen: set[str] = set()
        deduped: list[str] = []
        for entity_id in room_sensors:
            if entity_id in seen:
                continue
            seen.add(entity_id)
            deduped.append(entity_id)
        room_sensors = deduped

    # An emptied selector is omitted from the submitted data: no mirrors.
    mirror_raw = user_input.get(CONF_MIRROR_CLIMATE_ENTITIES)
    mirror_entities: list[str] = []
    if isinstance(mirror_raw, list):
        seen_mirror: set[str] = set()
        for entity_id in mirror_raw:
            entity_id = str(entity_id).strip()
            if not entity_id or entity_id in seen_mirror:
                continue
            seen_mirror.add(entity_id)
            mirror_entities.append(entity_id)

    entry_name = entry_name_from_input(user_input, base)
    data = {
        CONF_ROOM_SENSORS: room_sensors,
        CONF_MIRROR_CLIMATE_ENTITIES: mirror_entities,
    }
    return entry_name, data, errors


# --- Device Selection Step ---


def select_devices_defaults(
    water_device: dict[str, Any] | None,
    air_devices: list[dict[str, Any]],
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for the device selection step: only stored devices."""
    defaults: dict[str, Any] = {}

    if water_device:
        defaults[FIELD_WATER_CLIMATE] = water_device.get(CONF_CLIMATE_ENTITY)

    if air_devices:
        defaults[FIELD_AIR_CLIMATES] = [
            d.get(CONF_CLIMATE_ENTITY) for d in air_devices if d.get(CONF_CLIMATE_ENTITY)
        ]

    if user_input:
        defaults.update(user_input)

    return defaults


def build_select_devices_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build schema for selecting which devices to configure."""
    water_fields = build_fields(
        defaults,
        ((FIELD_WATER_CLIMATE, entity_selector("climate")),),
        clearable=True,
    )
    air_fields = build_fields(
        defaults,
        ((FIELD_AIR_CLIMATES, entity_selector("climate", multiple=True)),),
        clearable=True,
    )

    return sectioned_schema(
        (
            ("water_device", water_fields, False),
            ("air_devices", air_fields, False),
        )
    )


def process_select_devices_input(
    user_input: dict[str, Any],
) -> tuple[str | None, list[str], dict[str, str]]:
    """Process device selection input.

    Returns:
        Tuple of (water_entity, air_entities, errors).
    """
    errors: dict[str, str] = {}

    water_entity = user_input.get(FIELD_WATER_CLIMATE)
    if water_entity:
        water_entity = str(water_entity).strip() or None

    air_entities_raw = user_input.get(FIELD_AIR_CLIMATES) or []
    air_entities: list[str] = []
    seen: set[str] = set()

    # Deduplicate air entities
    for entity_id in air_entities_raw:
        entity_id = str(entity_id).strip()
        if not entity_id or entity_id in seen:
            continue
        seen.add(entity_id)
        air_entities.append(entity_id)

    # Validate: at least one device must be selected
    if not water_entity and not air_entities:
        errors["base"] = "no_devices"

    # Validate: water entity cannot also be an air entity
    if water_entity and water_entity in air_entities:
        errors["base"] = "duplicate"

    return water_entity, air_entities, errors


# --- Device Roles Step ---


def device_roles_defaults(
    stored_devices: list[dict[str, Any]],
    selected: list[str],
    follow_entities: list[str],
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for the role step: which selected heat pumps are Only read.

    A selected heat pump stored as Only read stays ticked, and so is a selected
    thermostat the target is followed from (it may not be controlled).
    """
    stored_observed = {
        d.get(CONF_CLIMATE_ENTITY)
        for d in stored_devices
        if d.get(CONF_CONTROL_MODE) == CONTROL_MODE_OBSERVE
    }
    follow = set(follow_entities)
    observed = [
        entity_id
        for entity_id in selected
        if entity_id in stored_observed or entity_id in follow
    ]
    defaults: dict[str, Any] = {FIELD_OBSERVED_CLIMATES: observed}
    if user_input:
        defaults.update(user_input)
    return defaults


def build_device_roles_schema(
    defaults: dict[str, Any], heat_pumps: list[tuple[str, str]]
) -> vol.Schema:
    """Build the role step: a checkbox per selected heat pump.

    heat_pumps: (entity_id, name) of each selected heat pump, in order.
    """
    checkboxes = selector(
        {
            "select": {
                "options": [
                    {"value": entity_id, "label": name} for entity_id, name in heat_pumps
                ],
                "multiple": True,
                "mode": "list",
            }
        }
    )
    return vol.Schema(
        build_fields(defaults, ((FIELD_OBSERVED_CLIMATES, checkboxes),), clearable=True)
    )


def process_observed_input(
    user_input: dict[str, Any],
    water_entity: str | None,
    air_entities: list[str],
    follow_entities: list[str],
) -> tuple[set[str], dict[str, str]]:
    """Return the selected heat pumps PowerClimate only reads.

    A heat pump that is a thermostat the target is followed from must be one
    of them: PowerClimate would otherwise send it setpoints, and a thermostat
    with a schedule counts those as a manual change and leaves its schedule.
    """
    selected = {water_entity, *air_entities} - {None}
    observed = {
        str(entity_id).strip()
        for entity_id in user_input.get(FIELD_OBSERVED_CLIMATES) or []
        if str(entity_id).strip()
    }
    if observed - selected:
        return observed, {"base": "only_read_not_selected"}
    if any(entity_id in selected - observed for entity_id in follow_entities):
        return observed, {"base": "target_source_controlled"}
    return observed, {}


# --- Water Device Configuration Step ---


WATER_DEVICE_DEFAULTS: dict[str, Any] = {
    CONF_ENERGY_SENSOR: None,
    CONF_WATER_SENSOR: None,
    CONF_DEVICE_TEMPERATURE_SENSOR: None,
    CONF_LOWER_SETPOINT_OFFSET_HEATING: DEFAULT_LOWER_SETPOINT_OFFSET_HP1,
    CONF_UPPER_SETPOINT_OFFSET_HEATING: DEFAULT_UPPER_SETPOINT_OFFSET_HP1,
    CONF_ALLOW_ON_OFF_CONTROL: False,
    CONF_ROOM_CONTROL: False,
    CONF_ROOM_CONTROL_TI_MINUTES: DEFAULT_ROOM_CONTROL_TI_MINUTES_WATER,
    CONF_ROOM_CONTROL_TD_MINUTES: DEFAULT_ROOM_CONTROL_TD_MINUTES_WATER,
    CONF_ANTI_CYCLE: False,
    CONF_ANTI_CYCLE_POWER_THRESHOLD_W: DEFAULT_ANTI_CYCLE_POWER_THRESHOLD_W,
}

AIR_DEVICE_DEFAULTS: dict[str, Any] = {
    CONF_ENERGY_SENSOR: None,
    CONF_DEVICE_TEMPERATURE_SENSOR: None,
    CONF_LOWER_SETPOINT_OFFSET_HEATING: DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST,
    CONF_UPPER_SETPOINT_OFFSET_HEATING: DEFAULT_UPPER_SETPOINT_OFFSET_ASSIST,
    CONF_LOWER_SETPOINT_OFFSET_COOLING: DEFAULT_LOWER_SETPOINT_OFFSET_COOLING,
    CONF_UPPER_SETPOINT_OFFSET_COOLING: DEFAULT_UPPER_SETPOINT_OFFSET_COOLING,
    CONF_ALLOW_ON_OFF_CONTROL: False,
    CONF_ROOM_CONTROL: False,
    CONF_ROOM_CONTROL_TI_MINUTES: DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
    CONF_ROOM_CONTROL_TD_MINUTES: DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    CONF_ROOM_CONTROL_POWER_LIMIT_W: None,
    CONF_ANTI_CYCLE: False,
    CONF_ANTI_CYCLE_POWER_THRESHOLD_W: DEFAULT_ANTI_CYCLE_POWER_THRESHOLD_W,
}


def device_form_defaults(
    fallback: dict[str, Any],
    existing_device: dict[str, Any] | None,
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build device form defaults: submitted, else stored, else fallback values."""
    existing_device = existing_device or {}
    defaults = {
        key: existing_device[key] if existing_device.get(key) is not None else default
        for key, default in fallback.items()
    }
    if user_input:
        defaults.update(user_input)
    return defaults


def water_device_defaults(
    existing_device: dict[str, Any] | None,
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for water device configuration."""
    return device_form_defaults(WATER_DEVICE_DEFAULTS, existing_device, user_input)


def build_water_device_schema(
    defaults: dict[str, Any], observed: bool = False
) -> vol.Schema:
    """Build schema for water device configuration.

    A heat pump PowerClimate only reads gets its sensors only: offsets, on/off
    control and room control would do nothing.
    """
    sensor_fields = {
        **build_fields(
            defaults,
            (
                (CONF_ENERGY_SENSOR, entity_selector("sensor")),
                (CONF_WATER_SENSOR, entity_selector("sensor")),
            ),
            required=True,
        ),
        **device_temperature_field(defaults),
    }
    if observed:
        return sectioned_schema((("sensors", sensor_fields, False),))
    control_fields = build_fields(
        defaults,
        (
            (CONF_LOWER_SETPOINT_OFFSET_HEATING, lower_offset_selector()),
            (CONF_UPPER_SETPOINT_OFFSET_HEATING, upper_offset_selector()),
            (CONF_ALLOW_ON_OFF_CONTROL, bool),
            *room_control_fields(),
            *anti_cycle_fields(),
        ),
    )

    return sectioned_schema(
        (("sensors", sensor_fields, False), ("control", control_fields, True))
    )


def process_water_device_input(
    user_input: dict[str, Any],
    climate_entity: str,
    used_ids: set[str],
    observed: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Process water device configuration input.

    Returns:
        Tuple of (device_config, errors).
    """
    errors: dict[str, str] = {}

    energy_sensor = user_input.get(CONF_ENERGY_SENSOR)
    if not energy_sensor:
        errors[CONF_ENERGY_SENSOR] = "required"

    water_sensor = user_input.get(CONF_WATER_SENSOR)
    if not water_sensor:
        errors[CONF_WATER_SENSOR] = "required"

    if observed:
        if errors:
            return None, errors
        return {
            CONF_DEVICE_ID: generate_device_id(climate_entity, used_ids),
            CONF_DEVICE_NAME: generate_device_name(climate_entity),
            CONF_DEVICE_ROLE: DEVICE_ROLE_WATER,
            CONF_CLIMATE_ENTITY: climate_entity,
            CONF_ENERGY_SENSOR: energy_sensor,
            CONF_WATER_SENSOR: water_sensor,
            CONF_DEVICE_TEMPERATURE_SENSOR: device_temperature_input(user_input),
            CONF_CONTROL_MODE: CONTROL_MODE_OBSERVE,
        }, {}

    lower_offset, upper_offset = parse_offset_pair(
        user_input,
        CONF_LOWER_SETPOINT_OFFSET_HEATING,
        DEFAULT_LOWER_SETPOINT_OFFSET_HP1,
        CONF_UPPER_SETPOINT_OFFSET_HEATING,
        DEFAULT_UPPER_SETPOINT_OFFSET_HP1,
        errors,
        compare_invalid=True,
    )

    if errors:
        return None, errors

    device_id = generate_device_id(climate_entity, used_ids)
    device = {
        CONF_DEVICE_ID: device_id,
        CONF_DEVICE_NAME: generate_device_name(climate_entity),
        CONF_DEVICE_ROLE: DEVICE_ROLE_WATER,
        CONF_CLIMATE_ENTITY: climate_entity,
        CONF_ENERGY_SENSOR: energy_sensor,
        CONF_WATER_SENSOR: water_sensor,
        CONF_DEVICE_TEMPERATURE_SENSOR: device_temperature_input(user_input),
        CONF_CONTROL_MODE: CONTROL_MODE_CONTROLLED,
        CONF_ALLOW_ON_OFF_CONTROL: bool(
            user_input.get(CONF_ALLOW_ON_OFF_CONTROL, False)
        ),
        CONF_LOWER_SETPOINT_OFFSET_HEATING: lower_offset,
        CONF_UPPER_SETPOINT_OFFSET_HEATING: upper_offset,
        **room_control_input(
            user_input,
            DEFAULT_ROOM_CONTROL_TI_MINUTES_WATER,
            DEFAULT_ROOM_CONTROL_TD_MINUTES_WATER,
        ),
        **anti_cycle_input(user_input),
    }

    return device, {}


# --- Air Device Configuration Step ---


def air_device_defaults(
    existing_device: dict[str, Any] | None,
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for air device configuration."""
    return device_form_defaults(AIR_DEVICE_DEFAULTS, existing_device, user_input)


def build_air_device_schema(
    defaults: dict[str, Any], observed: bool = False
) -> vol.Schema:
    """Build schema for air device configuration.

    A heat pump PowerClimate only reads gets its power sensor only.
    """
    energy_fields = {
        **build_fields(
            defaults,
            ((CONF_ENERGY_SENSOR, entity_selector("sensor")),),
            required=True,
        ),
        **device_temperature_field(defaults),
    }
    if observed:
        return sectioned_schema((("energy", energy_fields, False),))
    heating_fields = build_fields(
        defaults,
        (
            (CONF_LOWER_SETPOINT_OFFSET_HEATING, lower_offset_selector()),
            (CONF_UPPER_SETPOINT_OFFSET_HEATING, upper_offset_selector()),
        ),
    )
    cooling_fields = build_fields(
        defaults,
        (
            (CONF_LOWER_SETPOINT_OFFSET_COOLING, lower_offset_selector()),
            (CONF_UPPER_SETPOINT_OFFSET_COOLING, upper_offset_selector()),
        ),
    )
    control_fields = {
        **build_fields(
            defaults,
            ((CONF_ALLOW_ON_OFF_CONTROL, bool), *room_control_fields()),
        ),
        **build_fields(
            defaults,
            ((CONF_ROOM_CONTROL_POWER_LIMIT_W, power_limit_selector()),),
            clearable=True,
        ),
        **build_fields(defaults, anti_cycle_fields()),
    }

    return sectioned_schema(
        (
            ("energy", energy_fields, False),
            ("heating", heating_fields, True),
            ("cooling", cooling_fields, True),
            ("control", control_fields, True),
        )
    )


def process_air_device_input(
    user_input: dict[str, Any],
    climate_entity: str,
    used_ids: set[str],
    observed: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Process air device configuration input.

    Returns:
        Tuple of (device_config, errors).
    """
    errors: dict[str, str] = {}

    energy_sensor = user_input.get(CONF_ENERGY_SENSOR)
    if not energy_sensor:
        errors[CONF_ENERGY_SENSOR] = "required"

    if observed:
        if errors:
            return None, errors
        return {
            CONF_DEVICE_ID: generate_device_id(climate_entity, used_ids),
            CONF_DEVICE_NAME: generate_device_name(climate_entity),
            CONF_DEVICE_ROLE: DEVICE_ROLE_AIR,
            CONF_CLIMATE_ENTITY: climate_entity,
            CONF_ENERGY_SENSOR: energy_sensor,
            CONF_DEVICE_TEMPERATURE_SENSOR: device_temperature_input(user_input),
            CONF_CONTROL_MODE: CONTROL_MODE_OBSERVE,
        }, {}

    lower_h, upper_h = parse_offset_pair(
        user_input,
        CONF_LOWER_SETPOINT_OFFSET_HEATING,
        DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST,
        CONF_UPPER_SETPOINT_OFFSET_HEATING,
        DEFAULT_UPPER_SETPOINT_OFFSET_ASSIST,
        errors,
    )
    lower_c, upper_c = parse_offset_pair(
        user_input,
        CONF_LOWER_SETPOINT_OFFSET_COOLING,
        DEFAULT_LOWER_SETPOINT_OFFSET_COOLING,
        CONF_UPPER_SETPOINT_OFFSET_COOLING,
        DEFAULT_UPPER_SETPOINT_OFFSET_COOLING,
        errors,
    )

    if errors:
        return None, errors

    device_id = generate_device_id(climate_entity, used_ids)
    device = {
        CONF_DEVICE_ID: device_id,
        CONF_DEVICE_NAME: generate_device_name(climate_entity),
        CONF_DEVICE_ROLE: DEVICE_ROLE_AIR,
        CONF_CLIMATE_ENTITY: climate_entity,
        CONF_ENERGY_SENSOR: energy_sensor,
        CONF_DEVICE_TEMPERATURE_SENSOR: device_temperature_input(user_input),
        CONF_CONTROL_MODE: CONTROL_MODE_CONTROLLED,
        CONF_ALLOW_ON_OFF_CONTROL: bool(
            user_input.get(CONF_ALLOW_ON_OFF_CONTROL, False)
        ),
        CONF_LOWER_SETPOINT_OFFSET_HEATING: lower_h,
        CONF_UPPER_SETPOINT_OFFSET_HEATING: upper_h,
        CONF_LOWER_SETPOINT_OFFSET_COOLING: lower_c,
        CONF_UPPER_SETPOINT_OFFSET_COOLING: upper_c,
        **room_control_input(
            user_input,
            DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
            DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
        ),
        CONF_ROOM_CONTROL_POWER_LIMIT_W: room_control_power_limit_input(user_input),
        **anti_cycle_input(user_input),
    }

    return device, {}


# --- Advanced Options Step ---


def build_advanced_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build the schema for advanced/expert options."""
    return sectioned_schema(
        (
            ("setpoints", number_fields(defaults, SETPOINT_OPTIONS), False),
            ("assist", number_fields(defaults, ASSIST_OPTIONS), True),
        )
    )


def advanced_form_defaults(
    base: dict[str, Any],
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for advanced form."""
    if user_input:
        return dict(user_input)
    return number_defaults(base, ADVANCED_OPTIONS)


def process_advanced_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Process advanced options input."""
    return submitted_numbers(user_input, ADVANCED_OPTIONS)


def validate_advanced_input(data: dict[str, Any]) -> dict[str, str]:
    """Validate cross-field constraints of the advanced options.

    Args:
        data: Existing configuration merged with the submitted values.

    Returns:
        Errors keyed by field name (or "base").
    """
    errors: dict[str, str] = {}

    def number(key: str) -> float:
        return safe_float(data.get(key), number_default(key))

    min_sp = number(CONF_MIN_SETPOINT_OVERRIDE)
    max_sp = number(CONF_MAX_SETPOINT_OVERRIDE)
    if min_sp >= max_sp:
        errors["base"] = "invalid_setpoint_range"
        errors[CONF_MIN_SETPOINT_OVERRIDE] = "invalid"
        errors[CONF_MAX_SETPOINT_OVERRIDE] = "invalid"

    on_eta = number(CONF_ASSIST_ON_ETA_THRESHOLD_MINUTES)
    off_eta = number(CONF_ASSIST_OFF_ETA_THRESHOLD_MINUTES)
    if off_eta >= on_eta:
        errors.setdefault("base", "invalid_eta_thresholds")
        errors[CONF_ASSIST_ON_ETA_THRESHOLD_MINUTES] = "invalid"
        errors[CONF_ASSIST_OFF_ETA_THRESHOLD_MINUTES] = "invalid"

    return errors


# --- Experimental Options Step ---


def build_experimental_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build the schema for experimental options."""
    supply_control_fields = {
        **build_fields(
            defaults,
            ((CONF_SUPPLY_ADVICE_SENSOR, entity_selector("sensor")),),
            clearable=True,
        ),
        **number_fields(defaults, SUPPLY_PI_OPTIONS),
    }
    return sectioned_schema((("supply_control", supply_control_fields, False),))


def experimental_form_defaults(
    base: dict[str, Any],
    user_input: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build defaults for experimental form."""
    if user_input:
        return dict(user_input)
    return {
        CONF_SUPPLY_ADVICE_SENSOR: base.get(CONF_SUPPLY_ADVICE_SENSOR),
        **number_defaults(base, SUPPLY_PI_OPTIONS),
    }


def process_experimental_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Process experimental options input."""
    # An emptied optional selector is omitted from the submitted data, so a
    # missing key means "cleared".
    sensor_entity_id = str(user_input.get(CONF_SUPPLY_ADVICE_SENSOR) or "").strip()
    return {
        CONF_SUPPLY_ADVICE_SENSOR: sensor_entity_id or None,
        **submitted_numbers(user_input, SUPPLY_PI_OPTIONS),
    }
