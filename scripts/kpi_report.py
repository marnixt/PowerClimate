"""Measure how well PowerClimate keeps each room at its target, per day.

Reads the recorder history of every PowerClimate entry through the Home
Assistant REST API and writes, per entry, a Markdown report and a CSV with
one row per day:

Room (only while PowerClimate is on):
  err_mean     mean absolute room error (room - target), °C
  within_0_3   share of the time within ±0.3 °C of the target
  above_0_5    share of the time more than 0.5 °C above the target
  below_0_3    share of the time more than 0.3 °C below the target
  setback_h    hours left out of these: after the target was lowered (a night
               setback) until the room has come down to within 0.3 °C of it.
               No control can cool a room faster, so it says nothing about
               the control.

Per heat pump (from its power sensor):
  starts       compressor starts (power at or above the threshold; a stop
               counts after 2 minutes below it)
  short_runs   runs shorter than 15 minutes
  short_by_unit / short_by_pc
               who ended those short runs: the unit itself (it stayed on) or
               PowerClimate (the climate entity was off a minute later)
  median_run   median run length, minutes
  kwh          energy from the power sensor
  switch_ons   times the climate entity went from off to heating or cooling
  sp_changes   setpoint changes

Per entry:
  restarts     times PowerClimate became unavailable (restart or reload)
  presets      share of each preset while on
  outdoor      mean outdoor temperature (with --outdoor)

Usage (needs HA_URL and HA_TOKEN in the environment):

  python scripts/kpi_report.py --days 7 --outdoor sensor.outside_temperature

Reports go to kpi-reports/ (ignored by git: they hold data of your home).
Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import os
import statistics
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SHORT_RUN_MINUTES = 15.0
STOP_HOLD_SECONDS = 120.0
DEFAULT_THRESHOLD_W = 100.0
WATER_THRESHOLD_W = 200.0
STEP_SECONDS = 60

# Acceptance criteria agreed before a change is judged (phase 0). A day that
# misses one is marked in the report. Adjust here, not after the fact.
CRITERIA = {
    "within_0_3": (">=", 80.0),
    "above_0_5": ("<=", 5.0),
    "short_runs": ("<=", 4),
}


# --- Home Assistant access ---------------------------------------------------


class HomeAssistant:
    """Minimal REST client."""

    def __init__(self, url: str, token: str) -> None:
        self._url = url.rstrip("/")
        self._token = token

    def get(self, path: str):
        req = urllib.request.Request(
            self._url + path, headers={"Authorization": f"Bearer {self._token}"}
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.load(resp)

    def entries(self) -> list[dict]:
        return [
            e for e in self.get("/api/config/config_entries/entry") if e["domain"] == "powerclimate"
        ]

    def diagnostics(self, entry_id: str) -> dict:
        return self.get(f"/api/diagnostics/config_entry/{entry_id}")["data"]

    def history(
        self, entity_id: str, start: datetime, end: datetime, attributes: bool
    ) -> list[tuple[datetime, str, dict]]:
        """Return (time, state, attributes) rows, fetched one day at a time.

        The history API returns only one day when no end time is given, and
        large windows are slow, so the window is split.
        """
        rows: list[tuple[datetime, str, dict]] = []
        day_start = start
        while day_start < end:
            day_end = min(day_start + timedelta(days=1), end)
            params = {
                "filter_entity_id": entity_id,
                "end_time": day_end.isoformat(),
                "significant_changes_only": "0",
            }
            if not attributes:
                params["no_attributes"] = "1"
            query = urllib.parse.urlencode(params)
            data = self.get(
                f"/api/history/period/{urllib.parse.quote(day_start.isoformat())}?{query}"
            )
            part = data[0] if data else []
            if rows and part:
                part = part[1:]  # the first row is the state at the window start
            for row in part:
                when = datetime.fromisoformat(row.get("last_updated") or row["last_changed"])
                rows.append((when, row["state"], row.get("attributes") or {}))
            day_start = day_end
        rows.sort(key=lambda r: r[0])
        return rows


# --- Pure helpers (tested) ---------------------------------------------------


def to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def resample(
    series: list[tuple[datetime, object]], start: datetime, end: datetime, step: int = STEP_SECONDS
) -> list[object]:
    """Return the value of a step series at every step from start to end."""
    out: list[object] = []
    index, value = 0, None
    when = start
    while when < end:
        while index < len(series) and series[index][0] <= when:
            value = series[index][1]
            index += 1
        out.append(value)
        when += timedelta(seconds=step)
    return out


def compressor_runs(
    power: list[tuple[datetime, float | None]],
    threshold_w: float,
    hold_seconds: float = STOP_HOLD_SECONDS,
) -> list[tuple[datetime, datetime]]:
    """Return (start, stop) of each compressor run.

    A run starts when the power reaches the threshold and stops once it has
    stayed below it for hold_seconds; the stop is when it first fell below.
    Unknown readings are skipped. A run still going at the end is left out.
    """
    runs: list[tuple[datetime, datetime]] = []
    running, started, below = False, None, None
    for when, value in power:
        if value is None:
            continue
        if not running:
            if value >= threshold_w:
                running, started, below = True, when, None
            continue
        if value >= threshold_w:
            below = None
        elif below is None:
            below = when
        elif (when - below).total_seconds() >= hold_seconds:
            runs.append((started, below))
            running = False
    return runs


def state_at(series: list[tuple[datetime, object]], when: datetime) -> object:
    """Return the value of a step series at a moment."""
    value = None
    for moment, val in series:
        if moment > when:
            break
        value = val
    return value


def setback_mask(
    rooms: list[float | None], targets: list[float | None], modes: list[str | None]
) -> list[bool]:
    """Return for each moment whether the room still comes down to a lowered target.

    While heating only: from a drop of the target until the room is within
    0.3 °C of it or the target rises again.
    """
    mask: list[bool] = []
    settling, last = False, None
    for room, target, mode in zip(rooms, targets, modes, strict=True):
        if mode != "heat":
            settling = False
        elif target is not None and last is not None and target != last:
            settling = target < last
        if target is not None:
            last = target
        if settling and room is not None and target is not None and room <= target + 0.3 + 1e-9:
            settling = False
        mask.append(settling)
    return mask


@dataclass
class RoomDay:
    minutes: int = 0
    err_sum: float = 0.0
    within: int = 0
    above: int = 0
    below: int = 0
    setback: int = 0
    presets: dict[str, int] = field(default_factory=dict)

    def add(
        self,
        room: float | None,
        target: float | None,
        preset: str | None,
        setback: bool = False,
    ) -> None:
        if preset:
            self.presets[preset] = self.presets.get(preset, 0) + 1
        if room is None or target is None:
            return
        if setback:
            self.setback += 1
            return
        error = room - target
        self.minutes += 1
        self.err_sum += abs(error)
        self.within += abs(error) <= 0.3 + 1e-9
        self.above += error > 0.5 + 1e-9
        self.below += error < -0.3 - 1e-9

    def share(self, count: int) -> float | None:
        return round(100.0 * count / self.minutes, 1) if self.minutes else None


def check(name: str, value) -> bool:
    """Return True when a value meets its acceptance criterion (or has none)."""
    rule = CRITERIA.get(name)
    if rule is None or value is None:
        return True
    op, limit = rule
    return value >= limit if op == ">=" else value <= limit


# --- Report ------------------------------------------------------------------


def local_days(start: datetime, end: datetime, tz: ZoneInfo) -> list[date]:
    day = start.astimezone(tz).date()
    last = (end - timedelta(seconds=1)).astimezone(tz).date()
    days = []
    while day <= last:
        days.append(day)
        day += timedelta(days=1)
    return days


def day_bounds(day: date, tz: ZoneInfo, start: datetime, end: datetime):
    lo = datetime.combine(day, datetime.min.time(), tz).astimezone(UTC)
    hi = datetime.combine(day + timedelta(days=1), datetime.min.time(), tz).astimezone(UTC)
    return max(lo, start), min(hi, end)


def report_entry(ha: HomeAssistant, entry: dict, args, tz: ZoneInfo, start, end) -> list[dict]:
    diag = ha.diagnostics(entry["entry_id"])
    pc_entity = (diag.get("climate") or {}).get("entity_id")
    if not pc_entity:
        print(f"skip {entry['title']}: no climate entity in diagnostics", file=sys.stderr)
        return []
    options = diag["entry"]["options"]
    devices = options.get("devices") or diag["entry"]["data"].get("devices") or []

    pc_rows = ha.history(pc_entity, start, end, attributes=True)
    pc_state = [(t, s) for t, s, _ in pc_rows]
    room = [(t, to_float(a.get("current_temperature"))) for t, _, a in pc_rows]
    target = [(t, to_float(a.get("temperature"))) for t, _, a in pc_rows]
    preset = [(t, a.get("preset_mode")) for t, _, a in pc_rows]
    outdoor = []
    if args.outdoor:
        outdoor = [(t, to_float(s)) for t, s, _ in ha.history(args.outdoor, start, end, False)]

    device_data = []
    for device in devices:
        climate = device.get("climate_entity_id")
        power_entity = device.get("energy_sensor_entity_id")
        if not climate:
            continue
        water = device.get("device_role") == "water" or device.get("water_sensor_entity_id")
        threshold = to_float(device.get("anti_cycle_power_threshold_w")) or (
            WATER_THRESHOLD_W if water else DEFAULT_THRESHOLD_W
        )
        hp_rows = ha.history(climate, start, end, attributes=True)
        power = (
            [(t, to_float(s)) for t, s, _ in ha.history(power_entity, start, end, False)]
            if power_entity
            else []
        )
        device_data.append({
            "name": climate.split(".", 1)[1],
            "observed": device.get("control_mode") == "observe",
            "state": [(t, s) for t, s, _ in hp_rows],
            "setpoint": [(t, a.get("temperature")) for t, _, a in hp_rows],
            "power": power,
            "runs": compressor_runs(power, threshold),
            "threshold": threshold,
        })

    # Over the whole period, so a setback carries on past midnight.
    mask = setback_mask(
        resample(room, start, end), resample(target, start, end), resample(pc_state, start, end)
    )
    setback = [(start + timedelta(seconds=i * STEP_SECONDS), m) for i, m in enumerate(mask)]

    rows = []
    for day in local_days(start, end, tz):
        lo, hi = day_bounds(day, tz, start, end)
        if lo >= hi:
            continue
        room_day = RoomDay()
        for r, tg, st, pr, sb in zip(
            resample(room, lo, hi), resample(target, lo, hi),
            resample(pc_state, lo, hi), resample(preset, lo, hi),
            resample(setback, lo, hi), strict=True,
        ):
            if st in ("heat", "cool"):
                room_day.add(r, tg, pr, bool(sb))
        restarts = sum(
            1 for (_, a), (t1, b) in itertools.pairwise(pc_state)
            if lo <= t1 < hi and b == "unavailable" and a != "unavailable"
        )
        out_values = [v for t, v in outdoor if lo <= t < hi and v is not None]
        row = {
            "entry": entry["title"],
            "day": day.isoformat(),
            "hours": round((hi - lo).total_seconds() / 3600, 1),
            "outdoor": round(statistics.mean(out_values), 1) if out_values else None,
            "restarts": restarts,
            "err_mean": (
                round(room_day.err_sum / room_day.minutes, 2) if room_day.minutes else None
            ),
            "within_0_3": room_day.share(room_day.within),
            "above_0_5": room_day.share(room_day.above),
            "below_0_3": room_day.share(room_day.below),
            "setback_h": round(room_day.setback / 60, 1),
            "presets": " ".join(
                f"{k}:{round(100 * v / sum(room_day.presets.values()))}%"
                for k, v in sorted(room_day.presets.items(), key=lambda kv: -kv[1])
            ),
            "devices": [],
        }
        for dev in device_data:
            runs = [(s, e) for s, e in dev["runs"] if lo <= s < hi]
            lengths = [(e - s).total_seconds() / 60 for s, e in runs]
            short = [(s, e) for s, e in runs if (e - s).total_seconds() / 60 < SHORT_RUN_MINUTES]
            by_pc = sum(
                1 for _, e in short if state_at(dev["state"], e + timedelta(seconds=60)) == "off"
            )
            power_minutes = [to_float(v) for v in resample(dev["power"], lo, hi)]
            kwh = sum(v for v in power_minutes if v is not None) / 1000 / 60
            states = dev["state"]
            switch_ons = sum(
                1 for (_, a), (t1, b) in itertools.pairwise(states)
                if lo <= t1 < hi and a == "off" and b in ("heat", "cool")
            )
            sp = [(t, v) for t, v in dev["setpoint"] if v is not None]
            sp_changes = sum(
                1 for (_, a), (t1, b) in itertools.pairwise(sp) if lo <= t1 < hi and a != b
            )
            row["devices"].append({
                "name": dev["name"] + (" (only read)" if dev["observed"] else ""),
                "threshold_w": dev["threshold"],
                "starts": len(runs),
                "short_runs": len(short),
                "short_by_unit": len(short) - by_pc,
                "short_by_pc": by_pc,
                "median_run": round(statistics.median(lengths)) if lengths else None,
                "kwh": round(kwh, 1),
                "switch_ons": switch_ons,
                "sp_changes": sp_changes,
            })
        rows.append(row)
    return rows


def fmt(value, name: str | None = None) -> str:
    text = "–" if value is None else str(value)
    if name and not check(name, value):
        text += " ✗"
    return text


def write_reports(rows: list[dict], out_dir: Path, stamp: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for title in dict.fromkeys(r["entry"] for r in rows):
        entry_rows = [r for r in rows if r["entry"] == title]
        slug = title.lower().replace(" ", "_")
        lines = [
            f"# KPI {title} — {stamp}",
            "",
            "Criteria (✗ = missed): "
            + ", ".join(f"{k} {op} {v}" for k, (op, v) in CRITERIA.items()),
            "",
            "## Room",
            "",
            "| day | hours | outdoor °C | restarts | mean err | within ±0.3 % "
            "| above +0.5 % | below −0.3 % | setback h | presets |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in entry_rows:
            lines.append(
                f"| {r['day']} | {r['hours']} | {fmt(r['outdoor'])} | {r['restarts']} "
                f"| {fmt(r['err_mean'])} | {fmt(r['within_0_3'], 'within_0_3')} "
                f"| {fmt(r['above_0_5'], 'above_0_5')} | {fmt(r['below_0_3'])} "
                f"| {r['setback_h']} | {r['presets']} |"
            )
        names = [d["name"] for d in entry_rows[0]["devices"]] if entry_rows else []
        for i, name in enumerate(names):
            threshold = entry_rows[0]["devices"][i]["threshold_w"]
            lines += [
                "",
                f"## {name} (compressor ≥ {threshold:g} W)",
                "",
                "| day | starts | short runs | by unit | by PowerClimate | median run min "
                "| kWh | switch-ons | setpoint changes |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
            for r in entry_rows:
                d = r["devices"][i]
                lines.append(
                    f"| {r['day']} | {d['starts']} | {fmt(d['short_runs'], 'short_runs')} "
                    f"| {d['short_by_unit']} | {d['short_by_pc']} | {fmt(d['median_run'])} "
                    f"| {d['kwh']} | {d['switch_ons']} | {d['sp_changes']} |"
                )
        md_path = out_dir / f"{stamp}_{slug}.md"
        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(md_path)

        csv_path = out_dir / f"{stamp}_{slug}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            room_keys = ["day", "hours", "outdoor", "restarts", "err_mean", "within_0_3",
                         "above_0_5", "below_0_3", "setback_h", "presets"]
            dev_keys = ["starts", "short_runs", "short_by_unit", "short_by_pc", "median_run",
                        "kwh", "switch_ons", "sp_changes"]
            writer.writerow(room_keys + [f"{n}:{k}" for n in names for k in dev_keys])
            for r in entry_rows:
                writer.writerow(
                    [r[k] for k in room_keys]
                    + [d[k] for d in r["devices"] for k in dev_keys]
                )
        written.append(csv_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=7, help="days back from --end (default 7)")
    parser.add_argument(
        "--end", help="end date YYYY-MM-DD (exclusive, local time); default now"
    )
    parser.add_argument("--entry", action="append", help="only entries with this title")
    parser.add_argument("--outdoor", help="outdoor temperature sensor entity")
    parser.add_argument("--tz", default="Europe/Amsterdam", help="time zone for days")
    parser.add_argument("--out", default="kpi-reports", help="output folder")
    parser.add_argument("--label", help="name for this report (default: the dates)")
    args = parser.parse_args(argv)

    url, token = os.environ.get("HA_URL"), os.environ.get("HA_TOKEN")
    if not url or not token:
        print("Set HA_URL and HA_TOKEN.", file=sys.stderr)
        return 2
    tz = ZoneInfo(args.tz)
    if args.end:
        end = datetime.combine(date.fromisoformat(args.end), datetime.min.time(), tz)
        end = end.astimezone(UTC)
    else:
        end = datetime.now(UTC).replace(microsecond=0)
    start = end - timedelta(days=args.days)

    ha = HomeAssistant(url, token)
    rows: list[dict] = []
    for entry in ha.entries():
        if args.entry and entry["title"] not in args.entry:
            continue
        print(f"reading {entry['title']} ...", file=sys.stderr)
        rows += report_entry(ha, entry, args, tz, start, end)

    stamp = args.label or (
        f"{start.astimezone(tz):%Y%m%d}-{(end - timedelta(seconds=1)).astimezone(tz):%Y%m%d}"
    )
    for path in write_reports(rows, Path(args.out), stamp):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
