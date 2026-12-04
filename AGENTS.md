## Workspace Notes
- PowerClimate currently assumes a clean configuration and does not include migration logic for legacy entries.
- Keep user documentation generic (no local paths, no private server references).

## Changing control behaviour
These rules apply to any change in how PowerClimate drives heat pumps (staging, setpoints,
room control, on/off). See [docs/robustness-plan.md](docs/robustness-plan.md) for the reasons
and the current plan.

- Measure before and after with `scripts/kpi_report.py`. Write down the hypothesis and the KPI
  you expect to move before you change code; a change is judged on several days of data, never
  on a single incident.
- At most one behaviour change per week per installation, and no deploys or option changes
  during a measurement week.
- Try a setting first, code second. Prefer removing or merging a mechanism over adding one.
- No rules for one device, one house or one incident. A change must hold across the whole
  load range (frost to mild weather); check it in the room simulation (`tests/room_sim.py`)
  over that range, not only for yesterday's example.
- Short compressor cycles at low load are physics (demand below the unit's minimum power), not
  a bug to be learned away: the choice is between cycling and overshoot, and it belongs in one
  explicit setting.
- Do not change the acceptance criteria (`CRITERIA` in `scripts/kpi_report.py`) after seeing
  the results.
