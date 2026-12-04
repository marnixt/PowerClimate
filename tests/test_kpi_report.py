"""Tests for the KPI report helpers (scripts/kpi_report.py)."""

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "kpi_report", Path(__file__).parent.parent / "scripts" / "kpi_report.py"
)
kpi = importlib.util.module_from_spec(_SPEC)
sys.modules["kpi_report"] = kpi
_SPEC.loader.exec_module(kpi)

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def _at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def test_run_stops_after_hold_at_first_low_reading():
    power = [(_at(0), 500.0), (_at(10), 50.0), (_at(11), 50.0), (_at(12), 50.0)]
    assert kpi.compressor_runs(power, 100.0) == [(_at(0), _at(10))]


def test_short_dip_does_not_end_a_run():
    power = [(_at(0), 500.0), (_at(5), 50.0), (_at(6), 500.0), (_at(30), 0.0), (_at(33), 0.0)]
    assert kpi.compressor_runs(power, 100.0) == [(_at(0), _at(30))]


def test_unknown_readings_are_skipped_and_open_run_left_out():
    power = [(_at(0), None), (_at(1), 300.0), (_at(2), None)]
    assert kpi.compressor_runs(power, 100.0) == []


def test_resample_holds_the_last_value():
    series = [(_at(0), 1), (_at(2), 2)]
    assert kpi.resample(series, _at(0), _at(4)) == [1, 1, 2, 2]


def test_room_day_shares():
    day = kpi.RoomDay()
    day.add(21.0, 21.0, "comfort")  # within
    day.add(21.6, 21.0, "comfort")  # above +0.5
    day.add(20.5, 21.0, "none")  # below -0.3
    day.add(None, 21.0, "none")  # no room: preset counted, error not
    assert day.minutes == 3
    assert day.share(day.within) == 33.3
    assert day.share(day.above) == 33.3
    assert day.share(day.below) == 33.3
    assert day.presets == {"comfort": 2, "none": 2}


def test_criteria():
    assert kpi.check("within_0_3", 85.0)
    assert not kpi.check("within_0_3", 70.0)
    assert not kpi.check("above_0_5", 6.0)
    assert kpi.check("unknown_kpi", 1)
    assert kpi.check("above_0_5", None)
