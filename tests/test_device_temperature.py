"""Tests for the device temperature window."""

from datetime import UTC, datetime, timedelta

from custom_components.powerclimate.device_temperature import DeviceTemperatureWindow

T0 = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def _at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def test_empty_window_has_no_value() -> None:
    assert DeviceTemperatureWindow(300).value(T0) is None


def test_heating_uses_the_highest_reading_of_a_flipping_sensor() -> None:
    window = DeviceTemperatureWindow(300)
    for i, value in enumerate([23, 24, 23, 24, 23]):
        window.add(_at(i * 5), value)
    assert window.value(_at(25)) == 24


def test_cooling_uses_the_lowest_reading() -> None:
    window = DeviceTemperatureWindow(300)
    for i, value in enumerate([23, 24, 23]):
        window.add(_at(i * 5), value)
    assert window.value(_at(15), cooling=True) == 23


def test_a_peak_leaves_the_window_after_its_length() -> None:
    window = DeviceTemperatureWindow(300)
    window.add(_at(0), 24)
    window.add(_at(10), 23)
    assert window.value(_at(305)) == 24  # 24 still held at the window start
    assert window.value(_at(320)) == 23


def test_an_unchanged_reading_stays_known_beyond_the_window() -> None:
    window = DeviceTemperatureWindow(300)
    window.add(_at(0), 22.5)
    assert window.value(_at(3600)) == 22.5


def test_unavailable_reading_is_ignored() -> None:
    window = DeviceTemperatureWindow(300)
    window.add(_at(0), 23)
    window.add(_at(5), None)
    assert window.value(_at(10)) == 23
