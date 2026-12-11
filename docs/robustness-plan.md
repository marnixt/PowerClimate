# Robustness plan

PowerClimate grew quickly during the 0.9 and 0.10 cycles: each incident got its own fix, and
several fixes undid earlier ones. This plan replaces that with fewer mechanisms, measured
results and a fixed way of changing behaviour.

## What a week of history showed

- **No version ran long enough to judge.** Behaviour changed almost daily and each deploy
  restarted the integration, so every evaluation mixed versions and conditions.
- **The weather moved the operating point.** Over the same week the outdoor temperature rose by
  about 10 °C and the assist air conditioner's energy dropped by roughly three quarters. "Too
  little power" on cold days and "cycling and overshoot" on mild days are the two ends of one
  load range, not separate bugs. A fix tuned for one end made the other worse.
- **Short cycles come from the unit itself.** Nearly all compressor runs shorter than 15
  minutes ended with the air conditioner still on: its own thermostat stopped the compressor
  once the setpoint was about equal to its return air, with the room near target. Demand was
  below the unit's minimum power. Then the only choice is between cycling and overshooting;
  no rule removes that.
- **The learned anti-cycling offset saturated.** It rose to its cap within one to three hours
  on every unit and stayed there, acting as a fixed floor several times larger than the fixed
  floor it replaced. That caused overshoot, after which a near-target exception brought the
  cycling back.
- **Mechanisms are stacked.** An assist with room control passes through the unit's own
  thermostat, a PID with prediction, a setpoint ramp, a learned floor, a learned power ceiling
  and a peak filter on the device temperature, plus on/off rules based on ETA, stall, overshoot
  margin, timers and minimum on/off times. The integral has five separate conditions that stop
  it growing or shrinking. Interactions between these, not any single rule, explain most of the
  observed behaviour.
- **Setpoints changed tens to hundreds of times a day** on a single unit.

## Target model

One control model for every air heat pump, based on two facts that hold for any unit: it has a
minimum power, and it runs its own thermostat on the setpoint it receives.

- **While running:** setpoint = device temperature + correction from a PI controller on the
  room error. Anti-windup only by stopping the integral when the output is saturated. No
  prediction term, ramp, learned floor or learned power ceiling.
- **Minimum push:** one fixed, explicit setting that keeps the setpoint a little above the
  device temperature while running, so the unit runs at low power instead of stopping.
- **On/off:** a hysteresis band on the room temperature (on below target − a, off above
  target + b) with minimum run and off times. This is the only anti-cycling mechanism. The band
  makes the comfort-versus-starts trade-off one visible choice.
- **Presets** change targets or limits (boost: upper limit, away: lower limit) instead of
  having their own staging rules.
- **The water heat pump** carries the base load; air units assist.

## Phases

0. **Freeze and measure.** One week without deploys or option changes. Record the baseline
   with `scripts/kpi_report.py` and agree on the acceptance criteria before looking at
   results.
1. **Simplify the air heat pump control** to the target model. Remove the mechanisms it
   replaces; settings without a code path are dropped (no migration, see AGENTS.md).
2. **Fewer branches.** Fold the preset-specific staging rules into the single model.
3. **Test against reality.** Extend `tests/room_sim.py` with a realistic unit (minimum power,
   own thermostat on return air with whole-degree resolution, sensor in the air stream) and
   run it from frost to mild weather. Replay recorded weeks as regression cases. A change
   passes only if it does not worsen the KPIs anywhere in that range.
4. **Change discipline** as written in AGENTS.md: hypothesis and expected KPI first, at most one
   behaviour change per week, settings before code, no device-specific exceptions.

## KPIs

`scripts/kpi_report.py` reports per day, while PowerClimate is on:

| KPI | Meaning |
|---|---|
| within ±0.3 | share of the time the room is within 0.3 °C of the target |
| above +0.5 | share of the time the room is more than 0.5 °C above the target |
| below −0.3 | share of the time the room is more than 0.3 °C below the target |
| starts, short runs | compressor starts and runs under 15 minutes, per heat pump |
| short runs by unit / by PowerClimate | who ended the short runs |
| kWh, setpoint changes, restarts | energy, setpoint churn, integration restarts |

After the target is lowered (a night setback), the room shares leave out the time until the
room has come down to within 0.3 °C of it; the report shows those hours. This was corrected
after the first measurement week, when nearly all "overshoot" turned out to be setback. The
limits themselves did not change.

The acceptance criteria are in `CRITERIA` at the top of the script. Compare weeks with similar
outdoor temperatures and the same preset; a mild week is not better control than a cold one.
