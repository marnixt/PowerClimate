from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_DEVICE_TEMPERATURE_SENSOR,
    CONF_DEVICES,
    CONF_ENERGY_SENSOR,
    CONF_ROOM_SENSOR_VALUES,
    CONF_ROOM_SENSORS,
    CONF_ROOM_TEMPERATURE_KEY,
    CONF_WATER_SENSOR,
    DEFAULT_SCAN_INTERVAL,
    DERIVATIVE_MIN_SPAN_SECONDS,
    DERIVATIVE_WATER_WINDOW_SECONDS,
    DERIVATIVE_WINDOW_SECONDS,
    DEVICE_TEMPERATURE_WINDOW_SECONDS,
    SUPPLY_FILTER_TAU_SECONDS,
    SUPPLY_SPIKE_KELVIN,
    SUPPLY_SPIKE_MAX_SECONDS,
)
from .device_temperature import DeviceTemperatureWindow
from .helpers import merged_entry_data
from .supply_filter import SupplyFilter
from .utils import power_to_watts, safe_float


class OSDataUpdateCoordinator(DataUpdateCoordinator):
    """Coordinator that polls Home Assistant states for device data.

    This coordinator is responsible for:
    - Polling configured sensors at regular intervals (default: 60s)
    - Reading room temp, device states, energy, and water temperature
    - Computing temperature derivatives using regression with outlier trimming
    - Smoothing the water temperature and flagging spikes (for example a boiler
      making hot water through the same pipe)
    - Maintaining temperature history for derivative calculations

    The derivative uses the oldest→newest slope over configurable time windows:
    - Room: DERIVATIVE_WINDOW_SECONDS (default: 900s / 15 minutes)
    - Water: DERIVATIVE_WATER_WINDOW_SECONDS (default: 900s / 15 min)

    Derivatives are returned in °C/hour units.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        logger,
    ) -> None:
        """Initialize the coordinator.

        Args:
            hass: Home Assistant instance.
            entry: Config entry for this integration instance.
            logger: Logger for debug/error output.
        """
        self.entry = entry
        self._room_temp_history: list[tuple[datetime, float]] = []
        self._device_temp_history: dict[
            str,
            list[tuple[datetime, float]],
        ] = {}
        self._water_temp_history: dict[
            str,
            list[tuple[datetime, float]],
        ] = {}
        # Readings of each heat pump's own temperature sensor, see
        # device_temperature.py.
        self._device_temp_windows: dict[str, DeviceTemperatureWindow] = {}
        self._water_filter = SupplyFilter(
            SUPPLY_FILTER_TAU_SECONDS, SUPPLY_SPIKE_KELVIN, SUPPLY_SPIKE_MAX_SECONDS
        )
        super().__init__(
            hass,
            logger,
            name="powerclimate_coordinator",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from Home Assistant states.

        Returns:
            Dictionary containing:
            - room_temperature: Averaged room temperature from configured sensors
            - room_derivative: Room temperature change rate (°C/hour)
            - water_derivative: Water temperature change rate (°C/hour)
            - water_temperature: Measured water temperature (°C)
            - water_temperature_filtered: Smoothed water temperature (°C)
            - water_spike: True while the water reading is a spike
            - devices: List of device payloads with state and temps
        """
        data: dict[str, Any] = {
            "devices": [],
        }
        entry_data = merged_entry_data(self.entry)

        room_sensors = entry_data.get(CONF_ROOM_SENSORS) or []
        room_values: list[float] = []
        for sensor_id in room_sensors:
            value = self._read_float(sensor_id)
            if value is not None:
                room_values.append(value)

        room_average: float | None
        if room_values:
            room_average = round(sum(room_values) / len(room_values), 1)
        else:
            room_average = None

        rounded_samples = [round(value, 1) for value in room_values]
        data[CONF_ROOM_SENSOR_VALUES] = rounded_samples
        data[CONF_ROOM_TEMPERATURE_KEY] = room_average
        derivative = self._compute_derivative(
            self._room_temp_history,
            room_average,
            DERIVATIVE_WINDOW_SECONDS,
        )
        if derivative is not None:
            derivative = round(derivative, 1)
        data["room_derivative"] = derivative

        devices = entry_data.get(CONF_DEVICES, [])
        hass = self.hass
        water_derivative: float | None = None
        water_temp: float | None = None
        water_reading = None

        for device in devices:
            climate_id = device.get("climate_entity_id")
            climate_state = hass.states.get(climate_id) if climate_id else None
            energy_id = device.get(CONF_ENERGY_SENSOR)
            water_id = device.get(CONF_WATER_SENSOR)

            device_payload: dict[str, Any] = dict(device)
            if climate_state:
                device_payload["hvac_mode"] = climate_state.state
                device_payload["hvac_modes"] = list(
                    climate_state.attributes.get("hvac_modes") or []
                )
                # A configured device temperature sensor replaces the climate
                # entity's own temperature; while it is unavailable the
                # climate entity's temperature is used.
                device_temp = self._device_temperature(
                    device.get(CONF_DEVICE_TEMPERATURE_SENSOR),
                    cooling=climate_state.state == "cool",
                )
                if device_temp is None:
                    device_temp = climate_state.attributes.get("current_temperature")
                device_payload["current_temperature"] = device_temp
                device_payload[
                    "target_temperature"
                ] = climate_state.attributes.get("temperature")
                device_history = self._device_temp_history.setdefault(
                    climate_id, []
                )
                temp_derivative = self._compute_derivative(
                    device_history,
                    device_payload["current_temperature"],
                    DERIVATIVE_WINDOW_SECONDS,
                )
                if temp_derivative is not None:
                    temp_derivative = round(temp_derivative, 1)
                device_payload["temperature_derivative"] = temp_derivative

            device_payload["energy"] = self._read_power(energy_id)
            if water_id:
                device_payload["water_temperature"] = self._read_float(
                    water_id
                )
                if water_reading is None and device_payload["water_temperature"] is not None:
                    water_temp = device_payload["water_temperature"]
                    water_reading = self._water_filter.update(water_temp, datetime.now(UTC))
                if water_derivative is None:
                    water_history = self._water_temp_history.setdefault(
                        water_id, []
                    )
                    water_derivative = self._compute_derivative(
                        water_history,
                        device_payload["water_temperature"],
                        DERIVATIVE_WATER_WINDOW_SECONDS,
                    )
                    if water_derivative is not None:
                        water_derivative = round(water_derivative, 1)

            data["devices"].append(device_payload)

        if water_derivative is not None:
            water_derivative = round(water_derivative, 1)
        data["water_derivative"] = water_derivative
        data["water_temperature"] = water_temp
        data["water_temperature_filtered"] = (
            round(water_reading.filtered, 2) if water_reading else None
        )
        data["water_spike"] = water_reading.spike if water_reading else False

        return data

    def async_track_device_temperatures(self) -> None:
        """Record every change of the heat pumps' own temperature sensors.

        Such a sensor can flip every few seconds, faster than the poll: each
        change goes into its window so the peak is not missed. The listeners
        end with the config entry (a changed setup reloads it).
        """
        sensors = {
            device.get(CONF_DEVICE_TEMPERATURE_SENSOR)
            for device in merged_entry_data(self.entry).get(CONF_DEVICES, [])
        } - {None, ""}
        if sensors:
            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, list(sensors), self._handle_device_temperature
                )
            )

    @callback
    def _handle_device_temperature(self, event: Event) -> None:
        """Add a device temperature sensor's new reading to its window."""
        entity_id = event.data.get("entity_id")
        new_state = event.data.get("new_state")
        if not entity_id or new_state is None:
            return
        if new_state.state in ("unknown", "unavailable"):
            return
        self._device_temp_window(entity_id).add(
            datetime.now(UTC), safe_float(new_state.state)
        )

    def _device_temp_window(self, entity_id: str) -> DeviceTemperatureWindow:
        """Return a device temperature sensor's window, creating it when needed."""
        window = self._device_temp_windows.get(entity_id)
        if window is None:
            window = DeviceTemperatureWindow(DEVICE_TEMPERATURE_WINDOW_SECONDS)
            self._device_temp_windows[entity_id] = window
        return window

    def _device_temperature(self, entity_id: str | None, cooling: bool) -> float | None:
        """Return a heat pump's own temperature from its sensor, or None.

        The peak of the sensor's recent readings: the highest when heating,
        the lowest when cooling. None while the sensor is unavailable, so the
        climate entity's temperature is used instead.
        """
        if not entity_id:
            return None
        current = self._read_float(entity_id)
        if current is None:
            return None
        window = self._device_temp_window(entity_id)
        now = datetime.now(UTC)
        window.add(now, current)
        return window.value(now, cooling=cooling)

    def _read_float(self, entity_id: str | None) -> float | None:
        """Read a numeric state from an entity.

        Args:
            entity_id: Entity ID to read from.

        Returns:
            Float value or None if unavailable/invalid.
        """
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if not state or state.state in ("unknown", "unavailable"):
            return None
        return safe_float(state.state)

    def _read_power(self, entity_id: str | None) -> float | None:
        """Read a power sensor and normalize kW readings to watts."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if not state or state.state in ("unknown", "unavailable"):
            return None
        return power_to_watts(state.state, state.attributes.get("unit_of_measurement"))

    def _compute_derivative(
        self,
        history: list[tuple[datetime, float]],
        temperature: float | None,
        window_seconds: int,
    ) -> float | None:
        """Compute temperature derivative using linear regression.

        Uses a sliding window of recent samples and fits a least-squares line
        over the timestamps to estimate the slope. A small median-absolute
        deviation filter is applied when at least three samples exist to drop
        obvious spikes before regression. History is pruned in-place to keep
        only windowed samples (and any discarded outliers are removed from the
        retained history).

        Args:
            history: List of (timestamp, temp) tuples. Modified in-place.
            temperature: Current temperature reading to add to history.
            window_seconds: Size of the sliding window in seconds.

        Returns:
            Derivative in °C/hour, or None if insufficient data.
        """
        if temperature is None:
            return None

        try:
            current = float(temperature)
        except (TypeError, ValueError):
            return None

        now = datetime.now(UTC)
        window = timedelta(seconds=window_seconds)

        # Prune old entries and add new reading
        history[:] = [(ts, temp) for ts, temp in history if now - ts <= window]
        history.append((now, current))

        if len(history) < 2:
            return None

        # Drop single-sample spikes when we have enough data to estimate noise
        if len(history) >= 3:
            temps = [temp for _, temp in history]
            temps_sorted = sorted(temps)
            mid = len(temps_sorted) // 2
            if len(temps_sorted) % 2 == 1:
                median_temp = temps_sorted[mid]
            else:
                median_temp = (temps_sorted[mid - 1] + temps_sorted[mid]) / 2

            deviations = [abs(temp - median_temp) for temp in temps]
            deviations_sorted = sorted(deviations)
            d_mid = len(deviations_sorted) // 2
            if len(deviations_sorted) % 2 == 1:
                mad = deviations_sorted[d_mid]
            else:
                mad = (deviations_sorted[d_mid - 1] + deviations_sorted[d_mid]) / 2

            threshold = 0.5 if mad == 0 else 3 * mad
            filtered_history = [
                sample for sample in history if abs(sample[1] - median_temp) <= threshold
            ]
            if len(filtered_history) >= 2:
                history[:] = filtered_history

        n = len(history)
        if n < 2:
            return None
        # Right after a (re)start the samples are seconds apart: a flat line
        # over them says nothing, but would read as "not rising" (0 °C/h).
        if (history[-1][0] - history[0][0]).total_seconds() < DERIVATIVE_MIN_SPAN_SECONDS:
            return None

        base_ts = history[0][0]
        xs = [(ts - base_ts).total_seconds() for ts, _ in history]
        ys = [temp for _, temp in history]

        sum_x = sum(xs)
        sum_y = sum(ys)
        sum_xy = sum(x * y for x, y in zip(xs, ys, strict=True))
        sum_x2 = sum(x * x for x in xs)

        denom = n * sum_x2 - sum_x * sum_x
        if denom == 0:
            return None

        slope = (n * sum_xy - sum_x * sum_y) / denom
        return slope * 3600.0
