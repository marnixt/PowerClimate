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


def test_setback_lasts_until_the_room_has_come_down():
    rooms = [22.0, 22.0, 21.5, 21.3, 21.6]
    targets = [22.0, 21.0, 21.0, 21.0, 21.0]
    # Once settled, a warm room counts again.
    assert kpi.setback_mask(rooms, targets, ["heat"] * 5) == [False, True, True, False, False]


def test_setback_ends_when_the_target_rises():
    rooms, targets = [22.0] * 4, [22.0, 20.0, 21.0, 21.0]
    assert kpi.setback_mask(rooms, targets, ["heat"] * 4) == [False, True, False, False]


def test_setback_only_counts_while_heating():
    assert kpi.setback_mask([22.0] * 2, [22.0, 20.0], ["cool"] * 2) == [False, False]


def test_setback_minutes_are_left_out_of_the_shares():
    day = kpi.RoomDay()
    day.add(22.0, 20.0, "comfort", setback=True)
    day.add(20.0, 20.0, "comfort")
    assert (day.minutes, day.setback, day.above) == (1, 1, 0)
