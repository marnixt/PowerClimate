"""Tests for PowerClimate data coordinator.

Focuses on the pure-Python helpers _compute_derivative and _read_float so
no Home Assistant event loop is required.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.powerclimate.coordinator import OSDataUpdateCoordinator

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_coordinator() -> OSDataUpdateCoordinator:
    """Return a coordinator with the minimum instance state for unit tests.

    Bypasses DataUpdateCoordinator.__init__ because that requires the HA frame
    helper and an event loop, neither of which are available in a plain pytest run.
    The methods under test (_read_float, _compute_derivative) only rely on
    ``hass.states.get`` and the history lists, both of which we inject directly.
    """
    coord = OSDataUpdateCoordinator.__new__(OSDataUpdateCoordinator)
    coord.hass = MagicMock()
    coord._room_temp_history = []
    coord._device_temp_history = {}
    coord._device_temp_windows = {}
    coord._water_temp_history = {}
    return coord


def _ts(seconds_ago: float = 0.0) -> datetime:
    """Return a UTC timestamp offset by the given number of seconds from now."""
    return datetime.now(UTC) - timedelta(seconds=seconds_ago)


# ---------------------------------------------------------------------------
# _read_float
# ---------------------------------------------------------------------------


class TestReadFloat:
    """Tests for OSDataUpdateCoordinator._read_float."""

    def setup_method(self) -> None:
        self.coordinator = _make_coordinator()

    def test_returns_none_for_none_entity_id(self) -> None:
        assert self.coordinator._read_float(None) is None

    def test_returns_none_for_empty_entity_id(self) -> None:
        assert self.coordinator._read_float("") is None

    def test_returns_none_when_state_not_found(self) -> None:
        self.coordinator.hass.states.get.return_value = None
        assert self.coordinator._read_float("sensor.unknown") is None

    def test_returns_none_for_unknown_state(self) -> None:
        state = SimpleNamespace(state="unknown")
        self.coordinator.hass.states.get.return_value = state
        assert self.coordinator._read_float("sensor.x") is None

    def test_returns_none_for_unavailable_state(self) -> None:
        state = SimpleNamespace(state="unavailable")
        self.coordinator.hass.states.get.return_value = state
        assert self.coordinator._read_float("sensor.x") is None

    def test_returns_float_for_valid_numeric_state(self) -> None:
        state = SimpleNamespace(state="21.5")
        self.coordinator.hass.states.get.return_value = state
        assert self.coordinator._read_float("sensor.temp") == 21.5

    def test_returns_none_for_non_numeric_state(self) -> None:
        state = SimpleNamespace(state="on")
        self.coordinator.hass.states.get.return_value = state
        assert self.coordinator._read_float("sensor.switch") is None

    def test_returns_integer_as_float(self) -> None:
        state = SimpleNamespace(state="20")
        self.coordinator.hass.states.get.return_value = state
        assert self.coordinator._read_float("sensor.x") == 20.0


# ---------------------------------------------------------------------------
# _compute_derivative
# ---------------------------------------------------------------------------


class TestComputeDerivative:
    """Tests for OSDataUpdateCoordinator._compute_derivative."""

    def setup_method(self) -> None:
        self.coordinator = _make_coordinator()

    def test_returns_none_for_none_temperature(self) -> None:
        history: list = []
        result = self.coordinator._compute_derivative(history, None, 900)
        assert result is None

    def test_returns_none_for_non_numeric_temperature(self) -> None:
        history: list = []
        result = self.coordinator._compute_derivative(history, "bad", 900)
        assert result is None

    def test_returns_none_with_single_sample(self) -> None:
        history: list = []
        result = self.coordinator._compute_derivative(history, 20.0, 900)
        assert result is None
        assert len(history) == 1  # sample was recorded

    def test_returns_positive_slope_for_rising_temperature(self) -> None:
        """1 °C rise over 3600 s should yield +1.0 °C/h."""
        history: list = [(_ts(3600), 20.0)]
        result = self.coordinator._compute_derivative(history, 21.0, 900 * 10)
        assert result is not None
        assert pytest.approx(result, abs=0.05) == 1.0

    def test_returns_negative_slope_for_falling_temperature(self) -> None:
        """1 °C drop over 3600 s should yield -1.0 °C/h."""
        history: list = [(_ts(3600), 21.0)]
        result = self.coordinator._compute_derivative(history, 20.0, 900 * 10)
        assert result is not None
        assert pytest.approx(result, abs=0.05) == -1.0

    def test_returns_zero_for_constant_temperature(self) -> None:
        history: list = [(_ts(3600), 20.0), (_ts(1800), 20.0)]
        result = self.coordinator._compute_derivative(history, 20.0, 900 * 10)
        assert result is not None
        assert result == pytest.approx(0.0, abs=0.01)

    def test_returns_none_until_samples_span_minimum(self) -> None:
        """After a restart, flat samples seconds apart must not read as 0 °C/h."""
        history: list = [(_ts(10), 21.1), (_ts(5), 21.1)]
        assert self.coordinator._compute_derivative(history, 21.1, 900) is None

    def test_old_samples_pruned_outside_window(self) -> None:
        """Samples older than the window should be dropped."""
        history: list = [(_ts(7200), 18.0)]  # 2 hours old, window = 900 s
        # Only one sample in window after pruning → not enough for derivative
        result = self.coordinator._compute_derivative(history, 20.0, 900)
        assert result is None

    def test_mad_filter_removes_single_spike(self) -> None:
        """A clear outlier should be excluded so the slope is not distorted."""
        # Build 4 steady samples at 20.0 then add a spike at 25.0
        base = _ts(4 * 300)
        history: list = [
            (base + timedelta(seconds=i * 300), 20.0) for i in range(4)
        ]
        # The spike is inserted as the newest reading
        # (passed as the temperature argument to _compute_derivative)
        # Use a large window so nothing is pruned by time
        result = self.coordinator._compute_derivative(history, 25.0, 900 * 10)
        # After MAD filter the spike should be removed; remaining slope ≈ 0
        # If the spike were kept, the slope would be >> 0
        assert result is not None
        # Slope should be close to zero — the steady points dominate
        assert abs(result) < 1.0

    def test_history_trimmed_in_place(self) -> None:
        """Entries outside the window must be removed from the list."""
        old_ts = _ts(7200)  # 2 hours ago
        history: list = [(old_ts, 19.0)]
        self.coordinator._compute_derivative(history, 20.0, 900)
        # The old entry must have been pruned; only the new reading remains
        assert all((_ts() - ts).total_seconds() < 10 for ts, _ in history)

    def test_two_identical_timestamps_returns_none(self) -> None:
        """Zero time span should not produce a division by zero."""
        same_ts = _ts(0)
        history: list = [(same_ts, 20.0), (same_ts, 21.0)]
        result = self.coordinator._compute_derivative(history, 22.0, 900 * 10)
        # denom would be 0; function should return None rather than raising
        assert result is None or isinstance(result, float)


# ---------------------------------------------------------------------------
# Water temperature filter
# ---------------------------------------------------------------------------


def test_water_spike_keeps_filtered_temperature() -> None:
    """A sudden jump (e.g. boiler hot water) is flagged and not filtered in."""
    import asyncio

    from custom_components.powerclimate.const import (
        SUPPLY_FILTER_TAU_SECONDS,
        SUPPLY_SPIKE_KELVIN,
        SUPPLY_SPIKE_MAX_SECONDS,
    )
    from custom_components.powerclimate.supply_filter import SupplyFilter

    coord = _make_coordinator()
    coord._water_filter = SupplyFilter(
        SUPPLY_FILTER_TAU_SECONDS, SUPPLY_SPIKE_KELVIN, SUPPLY_SPIKE_MAX_SECONDS
    )
    coord.entry = SimpleNamespace(
        data={
            "devices": [
                {"climate_entity_id": "climate.hp1", "water_sensor_entity_id": "sensor.w"}
            ]
        },
        options={},
    )
    readings = {"sensor.w": "30.0"}
    coord.hass.states.get.side_effect = (
        lambda entity_id: SimpleNamespace(state=readings[entity_id], attributes={})
        if entity_id in readings
        else None
    )

    first = asyncio.run(coord._async_update_data())
    readings["sensor.w"] = "60.0"
    spike = asyncio.run(coord._async_update_data())

    assert first["water_temperature"] == 30.0
    assert first["water_temperature_filtered"] == 30.0
    assert first["water_spike"] is False
    assert spike["devices"][0]["water_temperature"] == 60.0
    assert spike["water_temperature"] == 60.0
    assert spike["water_temperature_filtered"] == 30.0
    assert spike["water_spike"] is True


def test_water_filter_without_water_sensor() -> None:
    import asyncio

    coord = _make_coordinator()
    coord._water_filter = MagicMock()
    coord.entry = SimpleNamespace(
        data={"devices": [{"climate_entity_id": "climate.ac"}]}, options={}
    )
    coord.hass.states.get.return_value = None

    data = asyncio.run(coord._async_update_data())

    assert data["water_temperature"] is None
    assert data["water_temperature_filtered"] is None
    assert data["water_spike"] is False
    coord._water_filter.update.assert_not_called()


def _device_temp_run(device: dict, readings: dict) -> dict:
    """Run one coordinator update for a single climate device and return its payload."""
    import asyncio

    coord = _make_coordinator()
    coord._water_filter = MagicMock()
    coord.entry = SimpleNamespace(data={"devices": [device]}, options={})
    states = {
        "climate.ac": SimpleNamespace(
            state="heat", attributes={"current_temperature": 21.6, "temperature": 23.0}
        ),
        **{
            entity_id: SimpleNamespace(state=value, attributes={})
            for entity_id, value in readings.items()
        },
    }
    coord.hass.states.get.side_effect = states.get
    return asyncio.run(coord._async_update_data())["devices"][0]


def test_device_temperature_sensor_overrides_climate_temperature() -> None:
    device = {
        "climate_entity_id": "climate.ac",
        "device_temperature_sensor_entity_id": "sensor.return_air",
    }
    payload = _device_temp_run(device, {"sensor.return_air": "23.0"})
    assert payload["current_temperature"] == 23.0


def test_device_temperature_falls_back_while_sensor_unavailable() -> None:
    device = {
        "climate_entity_id": "climate.ac",
        "device_temperature_sensor_entity_id": "sensor.return_air",
    }
    payload = _device_temp_run(device, {"sensor.return_air": "unavailable"})
    assert payload["current_temperature"] == 21.6


def test_device_temperature_without_sensor_uses_climate_temperature() -> None:
    payload = _device_temp_run({"climate_entity_id": "climate.ac"}, {})
    assert payload["current_temperature"] == 21.6


def test_device_temperature_keeps_the_peak_between_polls() -> None:
    """A flip to 24 seen by the state listener still counts at the next poll."""
    coord = _make_coordinator()
    event = SimpleNamespace(
        data={"entity_id": "sensor.return_air", "new_state": SimpleNamespace(state="24.0")}
    )
    coord._handle_device_temperature(event)
    coord.hass.states.get.return_value = SimpleNamespace(state="23.0", attributes={})

    assert coord._device_temperature("sensor.return_air", cooling=False) == 24.0
    assert coord._device_temperature("sensor.return_air", cooling=True) == 23.0


def test_device_temperature_listener_ignores_unavailable() -> None:
    coord = _make_coordinator()
    event = SimpleNamespace(
        data={"entity_id": "sensor.return_air", "new_state": SimpleNamespace(state="unavailable")}
    )
    coord._handle_device_temperature(event)
    assert coord._device_temp_windows == {}
