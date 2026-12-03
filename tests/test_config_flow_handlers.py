"""Tests for PowerClimate config flow handlers.

These tests focus on pure utility functions that don't require complex Home Assistant setup.
"""
import json
from pathlib import Path

import pytest

from custom_components.powerclimate.config_flow_handlers import (
    FIELD_AIR_CLIMATES,
    FIELD_OBSERVED_CLIMATES,
    FIELD_WATER_CLIMATE,
    advanced_form_defaults,
    air_device_defaults,
    build_advanced_schema,
    build_air_device_schema,
    build_device_roles_schema,
    build_experimental_schema,
    build_global_schema,
    build_select_devices_schema,
    build_water_device_schema,
    device_roles_defaults,
    entry_name_from_input,
    experimental_form_defaults,
    flatten_section_data,
    global_form_defaults,
    parse_offset,
    process_advanced_input,
    process_air_device_input,
    process_experimental_input,
    process_global_input,
    process_observed_input,
    process_select_devices_input,
    process_water_device_input,
    select_devices_defaults,
    validate_advanced_input,
    water_device_defaults,
)
from custom_components.powerclimate.const import (
    CONF_ALLOW_ON_OFF_CONTROL,
    CONF_CLIMATE_ENTITY,
    CONF_DEVICE_TEMPERATURE_SENSOR,
    CONF_ENERGY_SENSOR,
    CONF_ENTRY_NAME,
    CONF_LOWER_SETPOINT_OFFSET_COOLING,
    CONF_LOWER_SETPOINT_OFFSET_HEATING,
    CONF_MAXIMUM_OVERSHOOT,
    CONF_MIRROR_CLIMATE_ENTITIES,
    CONF_ROOM_CONTROL,
    CONF_ROOM_CONTROL_POWER_LIMIT_W,
    CONF_ROOM_CONTROL_TD_MINUTES,
    CONF_ROOM_CONTROL_TI_MINUTES,
    CONF_ROOM_SENSORS,
    CONF_SUPPLY_ADVICE_SENSOR,
    CONF_SUPPLY_PI_KP,
    CONF_SUPPLY_PI_MIN_POWER_W,
    CONF_SUPPLY_PI_TI_MINUTES,
    CONF_UPPER_SETPOINT_OFFSET_HEATING,
    CONF_WATER_SENSOR,
    DEFAULT_ENTRY_NAME,
    DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST,
    DEFAULT_LOWER_SETPOINT_OFFSET_COOLING,
    DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR,
    DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR,
    DEFAULT_ROOM_CONTROL_TI_MINUTES_WATER,
)
from custom_components.powerclimate.number_options import ADVANCED_OPTIONS, number_default


class TestParseOffset:
    """Tests for parse_offset function."""

    def test_valid_positive_value(self):
        """Should parse positive offset value."""
        value, valid = parse_offset(2.5, 0.0)
        assert valid is True
        assert value == 2.5

    def test_valid_negative_value(self):
        """Should parse negative offset value."""
        value, valid = parse_offset(-1.5, 0.0)
        assert valid is True
        assert value == -1.5

    def test_valid_zero(self):
        """Should parse zero value."""
        value, valid = parse_offset(0, 1.0)
        assert valid is True
        assert value == 0.0

    def test_negative_zero_preserved(self):
        """Should preserve negative zero."""
        value, valid = parse_offset("-0", 1.0)
        assert valid is True
        assert value == -0.0
        assert str(value) == "-0.0"

    def test_negative_zero_decimal(self):
        """Should preserve negative zero with decimals."""
        value, valid = parse_offset("-0.0", 1.0)
        assert valid is True
        assert value == -0.0

    def test_invalid_returns_default(self):
        """Should return default for invalid input."""
        value, valid = parse_offset("invalid", 2.0)
        assert valid is False
        assert value == 2.0

    def test_none_returns_default(self):
        """Should return default for None input."""
        value, valid = parse_offset(None, 3.0)
        assert valid is False
        assert value == 3.0

    def test_string_number(self):
        """Should parse string representation of number."""
        value, valid = parse_offset("1.5", 0.0)
        assert valid is True
        assert value == 1.5


class TestEntryNameFromInput:
    """Tests for entry_name_from_input function."""

    def test_uses_user_input(self):
        """Should use name from user input."""
        user_input = {CONF_ENTRY_NAME: "My Climate System"}
        name = entry_name_from_input(user_input, None)
        assert name == "My Climate System"

    def test_falls_back_to_base(self):
        """Should fall back to base data when input missing."""
        base = {CONF_ENTRY_NAME: "Base Name"}
        user_input = {}
        name = entry_name_from_input(user_input, base)
        assert name == "Base Name"

    def test_uses_default_when_both_missing(self):
        """Should use default when both input and base missing."""
        name = entry_name_from_input({}, None)
        assert name == DEFAULT_ENTRY_NAME

    def test_strips_whitespace(self):
        """Should strip whitespace from name."""
        user_input = {CONF_ENTRY_NAME: "  My Climate  "}
        name = entry_name_from_input(user_input, None)
        assert name == "My Climate"

    def test_empty_name_uses_default(self):
        """Should use default for empty name."""
        user_input = {CONF_ENTRY_NAME: "  "}
        name = entry_name_from_input(user_input, None)
        assert name == DEFAULT_ENTRY_NAME


class TestExperimentalOptions:
    """Tests for experimental option helpers."""

    def test_experimental_form_defaults_include_supply_advice_sensor(self):
        """Defaults should include the configured supply advice sensor."""
        base = {CONF_SUPPLY_ADVICE_SENSOR: "sensor.supply_advice"}

        defaults = experimental_form_defaults(base, None)

        assert defaults[CONF_SUPPLY_ADVICE_SENSOR] == "sensor.supply_advice"

    def test_experimental_form_defaults_fill_supply_control(self):
        """Supply-control fields show stored values, else the defaults."""
        defaults = experimental_form_defaults({CONF_SUPPLY_PI_KP: 0.3}, None)

        assert defaults[CONF_SUPPLY_PI_KP] == 0.3
        assert defaults[CONF_SUPPLY_PI_TI_MINUTES] == number_default(CONF_SUPPLY_PI_TI_MINUTES)
        assert defaults[CONF_SUPPLY_PI_MIN_POWER_W] == number_default(CONF_SUPPLY_PI_MIN_POWER_W)

    def test_process_experimental_input_keeps_supply_advice_sensor(self):
        """Experimental input should normalize the optional supply advice sensor."""
        processed = process_experimental_input(
            {CONF_SUPPLY_ADVICE_SENSOR: " sensor.supply_advice "}
        )

        assert processed == {
            CONF_SUPPLY_ADVICE_SENSOR: "sensor.supply_advice",
        }

    def test_process_experimental_input_keeps_supply_control(self):
        """Submitted supply-control values are stored."""
        processed = process_experimental_input(
            {
                CONF_SUPPLY_PI_KP: 0.2,
                CONF_SUPPLY_PI_TI_MINUTES: 60,
                CONF_SUPPLY_PI_MIN_POWER_W: 300,
            }
        )

        assert processed[CONF_SUPPLY_PI_KP] == 0.2
        assert processed[CONF_SUPPLY_PI_TI_MINUTES] == 60
        assert processed[CONF_SUPPLY_PI_MIN_POWER_W] == 300

    def test_experimental_has_no_room_control(self):
        """Room control moved to each heat pump's control section."""
        schema = build_experimental_schema(experimental_form_defaults({}, None))

        assert set(schema.schema) == {"supply_control"}

    def test_experimental_schema_sections_flatten(self):
        """Nested experimental form data flattens to the processor contract."""
        schema = build_experimental_schema(experimental_form_defaults({}, None))
        submitted = schema(
            {
                "supply_control": {
                    CONF_SUPPLY_ADVICE_SENSOR: "sensor.supply_advice",
                    CONF_SUPPLY_PI_KP: 0.25,
                },
            }
        )

        processed = process_experimental_input(flatten_section_data(submitted))

        assert processed[CONF_SUPPLY_ADVICE_SENSOR] == "sensor.supply_advice"
        assert processed[CONF_SUPPLY_PI_KP] == 0.25
        assert processed[CONF_SUPPLY_PI_TI_MINUTES] == number_default(CONF_SUPPLY_PI_TI_MINUTES)

    def test_process_experimental_input_clears_omitted_sensors(self):
        """HA omits emptied optional selectors; that must clear the option."""
        processed = process_experimental_input({})

        assert processed == {
            CONF_SUPPLY_ADVICE_SENSOR: None,
        }


class TestClearableFields:
    """An emptied optional selector must not snap back to the stored value."""

    def test_water_device_can_be_cleared(self):
        defaults = select_devices_defaults(
            {CONF_CLIMATE_ENTITY: "climate.tado"},
            [{CONF_CLIMATE_ENTITY: "climate.airco"}],
            None,
        )
        submitted = build_select_devices_schema(defaults)(
            {
                "water_device": {},
                "air_devices": {FIELD_AIR_CLIMATES: ["climate.airco"]},
            }
        )

        water, air, errors = process_select_devices_input(flatten_section_data(submitted))

        assert errors == {}
        assert water is None
        assert air == ["climate.airco"]

    def test_air_devices_can_be_cleared(self):
        defaults = select_devices_defaults(
            {CONF_CLIMATE_ENTITY: "climate.water_hp"},
            [{CONF_CLIMATE_ENTITY: "climate.airco"}],
            None,
        )
        submitted = build_select_devices_schema(defaults)(
            {
                "water_device": {FIELD_WATER_CLIMATE: "climate.water_hp"},
                "air_devices": {},
            }
        )

        water, air, errors = process_select_devices_input(flatten_section_data(submitted))

        assert errors == {}
        assert water == "climate.water_hp"
        assert air == []

    def test_stored_devices_are_suggested(self):
        defaults = select_devices_defaults({CONF_CLIMATE_ENTITY: "climate.tado"}, [], None)
        schema = build_select_devices_schema(defaults)
        water_section = schema.schema["water_device"].schema.schema
        (marker,) = water_section

        assert marker.description == {"suggested_value": "climate.tado"}

    def test_mirrors_can_be_cleared(self):
        base = {
            CONF_ENTRY_NAME: "Home",
            CONF_ROOM_SENSORS: ["sensor.living_room"],
            CONF_MIRROR_CLIMATE_ENTITIES: ["climate.tado"],
        }
        submitted = build_global_schema(global_form_defaults(base, None))(
            {
                "general": {
                    CONF_ENTRY_NAME: "Home",
                    CONF_ROOM_SENSORS: ["sensor.living_room"],
                },
                "mirrors": {},
            }
        )

        _, data, errors = process_global_input(flatten_section_data(submitted), base)

        assert errors == {}
        assert data[CONF_MIRROR_CLIMATE_ENTITIES] == []

    def test_supply_advice_sensor_can_be_cleared(self):
        defaults = experimental_form_defaults(
            {CONF_SUPPLY_ADVICE_SENSOR: "sensor.supply_advice"}, None
        )
        submitted = build_experimental_schema(defaults)(
            {"supply_control": {}}
        )

        processed = process_experimental_input(flatten_section_data(submitted))

        assert processed[CONF_SUPPLY_ADVICE_SENSOR] is None


class TestCollapsibleSections:
    """Tests for config-flow section payload handling."""

    def test_global_schema_sections_flatten_for_existing_processor(self):
        """Nested form data should keep the existing flat processor contract."""
        submitted = build_global_schema(
            {
                CONF_ENTRY_NAME: "Home",
                CONF_ROOM_SENSORS: ["sensor.living_room"],
            }
        )(
            {
                "general": {
                    CONF_ENTRY_NAME: "PowerClimate",
                    CONF_ROOM_SENSORS: ["sensor.living_room"],
                },
                "mirrors": {
                    CONF_MIRROR_CLIMATE_ENTITIES: ["climate.living_room"],
                },
            }
        )

        flattened = flatten_section_data(submitted)
        entry_name, data, errors = process_global_input(flattened, None)

        assert errors == {}
        assert entry_name == "PowerClimate"
        assert data == {
            CONF_ROOM_SENSORS: ["sensor.living_room"],
            CONF_MIRROR_CLIMATE_ENTITIES: ["climate.living_room"],
        }

    def test_flatten_section_data_preserves_top_level_values(self):
        """Non-section values should remain available to existing flows."""
        assert flatten_section_data(
            {
                "section": {"value": 1},
                "top_level": True,
            }
        ) == {"value": 1, "top_level": True}

    def test_advanced_translation_uses_readable_field_labels(self):
        """Advanced options should not expose internal configuration keys."""
        translation_path = (
            Path(__file__).parents[1]
            / "custom_components"
            / "powerclimate"
            / "translations"
            / "en.json"
        )
        translations = json.loads(translation_path.read_text(encoding="utf-8"))
        advanced = translations["options"]["step"]["advanced"]
        setpoint_data = advanced["sections"]["setpoints"]["data"]

        assert setpoint_data == {
            "min_setpoint_override": "Minimum temperature",
            "max_setpoint_override": "Maximum temperature",
            "maximum_overshoot": "Maximum overshoot",
        }
        assert "data" not in advanced


class TestWaterDeviceOptions:
    """Tests for water-device specific helpers."""

    def test_water_device_defaults_include_allow_on_off(self):
        """Water defaults should retain the allow-on-off flag."""
        defaults = water_device_defaults(
            {
                CONF_ENERGY_SENSOR: "sensor.hp1_power",
                CONF_WATER_SENSOR: "sensor.hp1_water",
                CONF_ALLOW_ON_OFF_CONTROL: True,
            },
            None,
        )

        assert defaults[CONF_ALLOW_ON_OFF_CONTROL] is True

    def test_process_water_device_input_keeps_allow_on_off(self):
        """Water device input processing should keep allow-on-off."""
        device, errors = process_water_device_input(
            {
                CONF_ENERGY_SENSOR: "sensor.hp1_power",
                CONF_WATER_SENSOR: "sensor.hp1_water",
                CONF_ALLOW_ON_OFF_CONTROL: True,
            },
            "climate.hp1",
            set(),
        )

        assert errors == {}
        assert device is not None
        assert device[CONF_CLIMATE_ENTITY] == "climate.hp1"
        assert device[CONF_ALLOW_ON_OFF_CONTROL] is True

    def test_room_control_defaults_off_with_role_integral_time(self):
        """New heat pumps do not take part in comfort; Ti depends on the role."""
        water = water_device_defaults(None, None)
        air = air_device_defaults(None, None)

        assert water[CONF_ROOM_CONTROL] is False
        assert air[CONF_ROOM_CONTROL] is False
        assert water[CONF_ROOM_CONTROL_TI_MINUTES] == DEFAULT_ROOM_CONTROL_TI_MINUTES_WATER
        assert air[CONF_ROOM_CONTROL_TI_MINUTES] == DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR

    @pytest.mark.parametrize(
        "build_schema, defaults, sections, processor, climate_entity",
        [
            (
                build_water_device_schema,
                water_device_defaults(None, None),
                {
                    "sensors": {
                        CONF_ENERGY_SENSOR: "sensor.hp1_power",
                        CONF_WATER_SENSOR: "sensor.hp1_water",
                    },
                },
                process_water_device_input,
                "climate.hp1",
            ),
            (
                build_air_device_schema,
                air_device_defaults(None, None),
                {
                    "energy": {CONF_ENERGY_SENSOR: "sensor.hp2_power"},
                    "heating": {},
                    "cooling": {},
                },
                process_air_device_input,
                "climate.hp2",
            ),
        ],
    )
    def test_room_control_is_set_in_the_control_section(
        self, build_schema, defaults, sections, processor, climate_entity
    ):
        submitted = build_schema(defaults)(
            {
                **sections,
                "control": {CONF_ROOM_CONTROL: True, CONF_ROOM_CONTROL_TI_MINUTES: 20},
            }
        )

        device, errors = processor(flatten_section_data(submitted), climate_entity, set())

        assert errors == {}
        assert device[CONF_ROOM_CONTROL] is True
        assert device[CONF_ROOM_CONTROL_TI_MINUTES] == 20

    def test_room_control_keeps_defaults_when_left_untouched(self):
        device, errors = process_air_device_input(
            {CONF_ENERGY_SENSOR: "sensor.hp2_power"}, "climate.hp2", set()
        )

        assert errors == {}
        assert device[CONF_ROOM_CONTROL] is False
        assert device[CONF_ROOM_CONTROL_TI_MINUTES] == DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR
        assert device[CONF_ROOM_CONTROL_TD_MINUTES] == DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR

    def test_derivative_time_can_be_turned_off(self):
        device, errors = process_air_device_input(
            {CONF_ENERGY_SENSOR: "sensor.hp2_power", CONF_ROOM_CONTROL_TD_MINUTES: 0},
            "climate.hp2",
            set(),
        )

        assert errors == {}
        assert device[CONF_ROOM_CONTROL_TD_MINUTES] == 0

    def test_air_power_limit_is_stored_and_can_be_cleared(self):
        stored = {CONF_ENERGY_SENSOR: "sensor.hp2_power", CONF_ROOM_CONTROL_POWER_LIMIT_W: 2400}
        schema = build_air_device_schema(air_device_defaults(stored, None))
        sections = {
            "energy": {CONF_ENERGY_SENSOR: "sensor.hp2_power"},
            "heating": {},
            "cooling": {},
        }

        kept = schema({**sections, "control": {CONF_ROOM_CONTROL_POWER_LIMIT_W: 2400}})
        device, _ = process_air_device_input(flatten_section_data(kept), "climate.hp2", set())
        assert device[CONF_ROOM_CONTROL_POWER_LIMIT_W] == 2400

        # An emptied field is left out of the submitted data: no limit.
        cleared = schema({**sections, "control": {}})
        device, _ = process_air_device_input(flatten_section_data(cleared), "climate.hp2", set())
        assert device[CONF_ROOM_CONTROL_POWER_LIMIT_W] is None

    def test_air_device_temperature_sensor_is_stored_and_can_be_cleared(self):
        stored = {
            CONF_ENERGY_SENSOR: "sensor.hp2_power",
            CONF_DEVICE_TEMPERATURE_SENSOR: "sensor.return_air",
        }
        schema = build_air_device_schema(air_device_defaults(stored, None))
        rest = {"heating": {}, "cooling": {}, "control": {}}

        kept = schema({**rest, "energy": dict(stored)})
        device, _ = process_air_device_input(flatten_section_data(kept), "climate.hp2", set())
        assert device[CONF_DEVICE_TEMPERATURE_SENSOR] == "sensor.return_air"

        # An emptied field is left out of the submitted data: no sensor.
        cleared = schema({**rest, "energy": {CONF_ENERGY_SENSOR: "sensor.hp2_power"}})
        device, _ = process_air_device_input(flatten_section_data(cleared), "climate.hp2", set())
        assert device[CONF_DEVICE_TEMPERATURE_SENSOR] is None

    def test_water_device_temperature_sensor_is_optional(self):
        sensors = {CONF_ENERGY_SENSOR: "sensor.hp1_power", CONF_WATER_SENSOR: "sensor.hp1_water"}
        device, errors = process_water_device_input(dict(sensors), "climate.hp1", set())
        assert errors == {}
        assert device[CONF_DEVICE_TEMPERATURE_SENSOR] is None

        device, _ = process_water_device_input(
            {**sensors, CONF_DEVICE_TEMPERATURE_SENSOR: "sensor.hp1_room"}, "climate.hp1", set()
        )
        assert device[CONF_DEVICE_TEMPERATURE_SENSOR] == "sensor.hp1_room"

    def test_device_defaults_fall_back_for_unset_values(self):
        """A stored None falls back to the role default; stored values are kept."""
        defaults = air_device_defaults(
            {
                CONF_ENERGY_SENSOR: "sensor.hp2_power",
                CONF_LOWER_SETPOINT_OFFSET_HEATING: None,
                CONF_LOWER_SETPOINT_OFFSET_COOLING: -2.0,
            },
            None,
        )

        assert defaults[CONF_ENERGY_SENSOR] == "sensor.hp2_power"
        assert defaults[CONF_LOWER_SETPOINT_OFFSET_HEATING] == DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST
        assert defaults[CONF_LOWER_SETPOINT_OFFSET_COOLING] == -2.0
        assert defaults[CONF_ALLOW_ON_OFF_CONTROL] is False

    def test_air_device_defaults_without_existing_device(self):
        defaults = air_device_defaults(None, None)

        assert defaults[CONF_ENERGY_SENSOR] is None
        assert defaults[CONF_LOWER_SETPOINT_OFFSET_COOLING] == DEFAULT_LOWER_SETPOINT_OFFSET_COOLING

    @pytest.mark.parametrize(
        "processor, input_data, climate_entity",
        [
            (
                process_water_device_input,
                {
                    CONF_ENERGY_SENSOR: "sensor.hp1_power",
                    CONF_WATER_SENSOR: "sensor.hp1_water",
                    CONF_LOWER_SETPOINT_OFFSET_HEATING: 2.0,
                    CONF_UPPER_SETPOINT_OFFSET_HEATING: 0.0,
                },
                "climate.hp1",
            ),
            (
                process_air_device_input,
                {
                    CONF_ENERGY_SENSOR: "sensor.hp2_power",
                    CONF_LOWER_SETPOINT_OFFSET_HEATING: 2.0,
                    CONF_UPPER_SETPOINT_OFFSET_HEATING: 0.0,
                },
                "climate.hp2",
            ),
        ],
    )
    def test_device_input_rejects_reversed_heating_offsets(
        self, processor, input_data, climate_entity
    ):
        """Both device processors should share the same offset validation."""
        device, errors = processor(input_data, climate_entity, set())

        assert device is None
        assert errors["base"] == "invalid_offsets"


class TestAdvancedOptions:
    """Tests for advanced option helpers."""

    def test_process_advanced_input_keeps_maximum_overshoot(self):
        """Advanced input should retain maximum overshoot."""
        processed = process_advanced_input({CONF_MAXIMUM_OVERSHOOT: 1.2})

        assert processed[CONF_MAXIMUM_OVERSHOOT] == 1.2

    def test_advanced_schema_round_trips_defaults(self):
        """Every advanced option is in the form; submitting it unchanged stores the defaults."""
        schema = build_advanced_schema(advanced_form_defaults({}, None))

        processed = process_advanced_input(
            flatten_section_data(schema({"setpoints": {}, "assist": {}}))
        )

        assert processed == {option.key: option.default for option in ADVANCED_OPTIONS}

    def test_validate_advanced_input_accepts_defaults(self):
        assert validate_advanced_input({}) == {}

    def test_validate_advanced_input_rejects_inverted_setpoints(self):
        errors = validate_advanced_input(
            {"min_setpoint_override": 25.0, "max_setpoint_override": 20.0}
        )
        assert errors["base"] == "invalid_setpoint_range"

    def test_validate_advanced_input_rejects_inverted_eta_thresholds(self):
        errors = validate_advanced_input(
            {
                "assist_on_eta_threshold_minutes": 10.0,
                "assist_off_eta_threshold_minutes": 30.0,
            }
        )
        assert errors["base"] == "invalid_eta_thresholds"


class TestAdvancedOptionsStep:
    """The options flow advanced step must validate and save."""

    @staticmethod
    def _make_flow():
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from custom_components.powerclimate.config_flow import (
            PowerClimateOptionsFlowHandler,
        )

        entry = SimpleNamespace(data={}, options={}, title="PowerClimate")
        flow = PowerClimateOptionsFlowHandler(entry)
        flow.async_show_form = MagicMock(return_value="form")
        flow.async_create_entry = MagicMock(return_value="created")
        return flow

    def test_advanced_step_saves_valid_input(self):
        import asyncio

        flow = self._make_flow()
        result = asyncio.run(
            flow.async_step_advanced(
                {"setpoints": {"min_setpoint_override": 17.0, CONF_MAXIMUM_OVERSHOOT: 0.8}}
            )
        )

        assert result == "created"
        saved = flow.async_create_entry.call_args.kwargs["data"]
        assert saved["min_setpoint_override"] == 17.0

    def test_advanced_step_shows_errors(self):
        import asyncio

        flow = self._make_flow()
        result = asyncio.run(
            flow.async_step_advanced(
                {
                    "setpoints": {
                        "min_setpoint_override": 25.0,
                        "max_setpoint_override": 20.0,
                    }
                }
            )
        )

        assert result == "form"
        errors = flow.async_show_form.call_args.kwargs["errors"]
        assert errors["base"] == "invalid_setpoint_range"


class TestOnlyRead:
    """The role is chosen with the heat pumps; an Only read page has sensors only."""

    def test_only_read_must_be_one_of_the_selected_heat_pumps(self):
        observed, errors = process_observed_input(
            {FIELD_OBSERVED_CLIMATES: ["climate.other"]}, "climate.tado", [], []
        )

        assert errors == {"base": "only_read_not_selected"}

    def test_a_followed_thermostat_that_is_controlled_is_refused(self):
        _, refused = process_observed_input({}, "climate.tado", [], ["climate.tado"])
        observed, accepted = process_observed_input(
            {FIELD_OBSERVED_CLIMATES: ["climate.tado"]}, "climate.tado", [], ["climate.tado"]
        )

        assert refused == {"base": "target_source_controlled"}
        assert accepted == {}
        assert observed == {"climate.tado"}

    def test_a_followed_thermostat_that_is_no_heat_pump_is_fine(self):
        _, errors = process_observed_input({}, None, ["climate.airco"], ["climate.tado"])

        assert errors == {}

    def test_stored_roles_and_followed_thermostats_are_ticked(self):
        stored = [
            {CONF_CLIMATE_ENTITY: "climate.tado", "control_mode": "observe"},
            {CONF_CLIMATE_ENTITY: "climate.airco", "control_mode": "controlled"},
            {CONF_CLIMATE_ENTITY: "climate.gone", "control_mode": "observe"},
        ]
        defaults = device_roles_defaults(
            stored,
            ["climate.tado", "climate.airco", "climate.new"],
            ["climate.new"],
            None,
        )

        # A heat pump that is no longer selected is not ticked.
        assert defaults[FIELD_OBSERVED_CLIMATES] == ["climate.tado", "climate.new"]

    def test_a_new_setup_preselects_no_followed_thermostat(self):
        defaults = select_devices_defaults(None, [], None)

        assert FIELD_WATER_CLIMATE not in defaults

    def test_role_step_has_a_checkbox_per_heat_pump(self):
        schema = build_device_roles_schema(
            {FIELD_OBSERVED_CLIMATES: ["climate.tado"]},
            [("climate.tado", "Tado"), ("climate.airco", "Airco")],
        )
        (marker,) = schema.schema
        config = schema.schema[marker].config

        assert marker.description == {"suggested_value": ["climate.tado"]}
        assert config["multiple"] is True
        assert config["mode"] == "list"
        assert [o["label"] for o in config["options"]] == ["Tado", "Airco"]

        # Unticking every box leaves the key out: nothing is Only read.
        observed, errors = process_observed_input(
            schema({}), "climate.tado", ["climate.airco"], []
        )
        assert errors == {}
        assert observed == set()

    def test_only_read_pages_have_their_sensors_only(self):
        water = build_water_device_schema(water_device_defaults(None, None), observed=True)
        air = build_air_device_schema(air_device_defaults(None, None), observed=True)

        assert set(water.schema) == {"sensors"}
        assert set(air.schema) == {"energy"}

    def test_only_read_heat_pumps_store_no_control_settings(self):
        water, _ = process_water_device_input(
            {CONF_ENERGY_SENSOR: "sensor.p", "water_sensor_entity_id": "sensor.t"},
            "climate.tado",
            set(),
            observed=True,
        )
        air, _ = process_air_device_input(
            {CONF_ENERGY_SENSOR: "sensor.p"}, "climate.airco", set(), observed=True
        )

        for device in (water, air):
            assert device["control_mode"] == "observe"
            assert "allow_on_off_control" not in device
            assert "room_control" not in device
            assert "lower_setpoint_offset_heating" not in device

    def test_controlled_heat_pumps_store_their_role(self):
        air, _ = process_air_device_input({CONF_ENERGY_SENSOR: "sensor.p"}, "climate.airco", set())

        assert air["control_mode"] == "controlled"
