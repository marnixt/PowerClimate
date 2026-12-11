# Changelog

This file consolidates release notes and highlights useful for HACS and users.

## Unreleased

**Summary**
One simple control model for air heat pumps in the comfort preset, instead of a stack of mechanisms that undid each other. Read **Removed** and **Upgrading**: there is no migration.

**Changed**
- **Minimum push**: the lower heating offset of a heat pump is now the only floor of its setpoint. Set high enough (about 1 °C for many air heat pumps), it keeps the compressor running at low power while the heat pump is on.
- **On/off of an air heat pump in comfort** follows a plain band on the room temperature: on below target minus the **Stall temperature difference**, off at target plus the **Maximum overshoot** (both existing advanced options). ETA, water temperature and the room's trend no longer count there. A water heat pump that takes part in comfort still pushes to its limit first.

**Removed**
- **Anti-cycling** with its learned offset. The offset rose to its cap within hours and stayed there.
- **Room control derivative time**, the **Room control power limit** and the learned power ceiling, and the gentle start (0.1 °C per minute). Their diagnostics attributes disappear as well.

**Upgrading**
- Stored settings of the removed options are ignored.
- For an air heat pump in comfort: set the lower heating offset to about 1 °C, and turn on its on/off control so it can stop when the room is warm enough.

## 0.10.0-alpha.2 — 2026-12-04

**Summary**
Second alpha of 0.10.0: anti-cycling steps aside near the target, so an assist pump with a learned offset no longer cycles on and off through on/off control.

**Changed**
- **Anti-cycling steps aside near the target**: the learned offset no longer applies once the room is less than 0.2 °C below the target or above it (before: only above target plus the maximum overshoot). Near the target the setpoint may follow the room down, so an assist pump with a learned offset no longer keeps heating hard past the target until it overshoots and on/off control turns it off, again and again. A compressor stop near the target is not learned from: the room is warm enough anyway.

## 0.10.0-alpha.1 — 2026-12-03

**Summary**
First alpha of 0.10.0: anti-cycling per heat pump with a learned minimum setpoint offset (replacing the fixed +0.5 °C comfort floor of an air heat pump), an optional device temperature sensor per heat pump (for example the return air an air conditioner controls on), and Only read chosen with a checkbox per heat pump. Read **Removed**: an air heat pump in comfort only keeps its compressor running near the target with anti-cycling on.

**Added**
- **Anti-cycling per heat pump**: a heat pump that is on but stops its compressor at its setpoint and starts it again minutes later now gets a learned minimum setpoint offset. A compressor run shorter than 15 minutes (power at or above a per-pump threshold, default 100 W; two minutes below it is a stop) raises it by 0.5 °C, to at most 2 °C above the lower heating offset and never above the upper offset; every 2 hours of uninterrupted running in which the offset was not needed (PowerClimate's own setpoint lay above the floor) lowers it one step, so a pump held running by the floor keeps it. The setpoint stays at least that far above the heat pump's own temperature, so the compressor keeps turning slowly. Heating only, every preset but Boost; it steps aside while the room is above target plus the maximum overshoot. Off by default: **Anti-cycling** and **Anti-cycling compressor power threshold** in the heat pump's Control behavior section. The learned offset is kept across restarts; the HPx Mode sensor shows it with the compressor state, the last run and the number of short cycles.
- **Device temperature sensor per heat pump** (optional): replaces the temperature the heat pump's climate entity reports as the heat pump's own temperature, the base of its offsets, anti-cycling and room control. For a heat pump that controls on a temperature its climate entity does not show, such as the return air of an air conditioner that runs 1–2 °C above the room: a floor relative to the room sensor then still lands below what the unit measures, and its compressor stops. Such a sensor may report whole degrees that flip every few seconds: PowerClimate follows every change and uses the highest reading of the last 5 minutes when heating (the lowest when cooling). Empty means the climate entity's temperature, as before; while the sensor is unavailable that temperature is used too. In the **Sensors** section of the water heat pump and the **Energy monitoring** section of an air heat pump.

**Changed**
- **Only read is a checkbox per heat pump**: the role is no longer chosen in a third field on the heat pump selection, but on its own page right after it, with a checkbox per selected heat pump under its name. Stored Only read heat pumps and a selected thermostat you follow the target from are ticked already; a followed thermostat left unticked is refused there.
- **Offset fields are input boxes** instead of sliders. The upper heating offset is labelled **Maximum push above own temperature** and explains what it is for (keeping a hybrid heat pump from firing its gas boiler early, limiting overshoot); the lower heating offset mentions that anti-cycling can lift it.

**Removed**
- **Fixed +0.5 °C floor of an air heat pump in comfort**: the room control of an air heat pump no longer keeps its setpoint at least 0.5 °C above the pump's own temperature. Anti-cycling replaces it: turn it on for a pump whose compressor should keep running near the target; its learned offset is then the room control's floor. Without anti-cycling an air heat pump in comfort may stop its compressor at the target again. The gentle start (0.1 °C per minute) stays and now starts at the lower offset.

## 0.9.0 — 2026-11-29

**Summary**
First stable release since 0.8.0, bringing together the five 0.9.0 alphas: a `comfort` preset with room control per heat pump (look-ahead, learned power ceiling, kept across restarts, an air heat pump that keeps running at low power and starts gently), a role per heat pump (Controlled or Only read), the Supply advice preset with PI supply-temperature control, the Main only preset, staggered assist starts and simpler HPx Mode sensors. The Thermal and Solar presets are removed. Upgrading from 0.8.0 breaks some setups: read the **Changed** and **Removed** sections of the alphas below, in particular 0.9.0-alpha.1 and 0.9.0-alpha.5. There is no migration.

**Changed**
- **Offset ranges**: the lower setpoint offset now ranges from −6 to +3 °C (was −10 to 0) and the upper from −3 to +6 °C (was 0 to 10), for heating and cooling. Only the form limits the range: a stored offset outside it keeps working until the heat pump's page is saved again.
- **Default lower heating offset of an air heat pump is 0 °C** (was −4). An air heat pump without its own lower offset now uses 0. The water heat pump keeps −0.3 / +1.5, cooling keeps −4 / 0.

**Compatibility**
- Target Home Assistant: 2024.11.0+

## 0.9.0-alpha.5 — 2026-11-28

**Summary**
Fifth alpha of 0.9.0: a `comfort` preset with room control per heat pump (air heat pumps included) that looks ahead, learns an air heat pump's power ceiling and survives restarts; an air heat pump in comfort keeps running at low power and starts gently instead of switching off and back on flat out; and a role per heat pump (Controlled or Only read).

**Added**
- **Comfort preset with room control per heat pump**: the room control that was an experimental option for the water heat pump now works for every heat pump, air heat pumps included, and runs in a new `comfort` preset. Each heat pump has **Room control (Comfort preset)** and **Room control integral time** in its Control behavior section (off for new heat pumps; integral time 30 minutes for the water heat pump, 15 for an air heat pump). In comfort a heat pump that takes part gets device temperature + room error + an integral that grows while the room stays below target, within its heating offsets. The water heat pump keeps its extra rules (supply threshold, assist heating, stalled-room condition); an air heat pump starts its integral afresh after it has been off for 5 minutes. Heating only; in cool mode comfort behaves like `none`. The preset appears once a heat pump has room control on.
- **Room correction per heat pump**: an **HPx Room Correction** sensor per heat pump replaces the single Room Correction sensor, with the same attributes. The HPx Mode sensor reports `comfort`.
- **Power limit for an air heat pump's room control**: an optional **Room control power limit** (W) per air heat pump. Once its power has stayed at or above the limit for 2 minutes, the room control integral stops growing: the pump delivers all it can, so a higher setpoint gives no extra heat and the push would only cause an overshoot later. The integral may still shrink. The room correction sensor shows this as `room_pi_power_limited`, and the pump then counts as at its limit.
- **Role per heat pump: Controlled or Only read**: a heat pump set to **Only read** gets nothing from PowerClimate, in any preset (boost, away and comfort included); PowerClimate only uses its readings (supply temperature for the water-hot assist condition, power, whether it runs). For a thermostat whose schedule people use and that also drives the water heat pump: PowerClimate used to send it setpoints clamped to its offsets, which the thermostat counted as manual changes and left its schedule. The role is chosen in the heat pump selection (**Only read**), and the page of an Only read heat pump asks for its sensors only. The selection refuses a heat pump that sets the target (followed thermostat) and is also controlled, and suggests Only read for it. The mode sensor shows `observe`.

- **An air heat pump in comfort keeps running at low power and starts gently**: it used to drop to minimal at target, switch off on reaching it, stay off 10–17 minutes and come back flat out. Now its setpoint stays at least 0.5 °C above the temperature it measures, so near the target the compressor keeps turning slowly (the integral does not shrink at that floor), and the setpoint rises at most 0.1 °C per minute from there (the integral does not grow while that ramp holds it back). It stays in comfort at target and while its off timer runs, which also ends a quick flapping between minimal and comfort around the target. With on/off control it turns on as soon as the room is below target and not warming, and only turns off once the room is 0.5 °C above target; *ETA below the off-threshold* and *Stalled at target* no longer turn it off. Without on/off control nothing turns it off, so it keeps heating gently even when the room is warm: turn on/off control on for an air heat pump in comfort. The room correction sensor shows the ramp as `room_pi_ramp_limited`. Tested against the simulated room: overshoot below 0.3 °C, and less power in the first minutes than without the ramp.

**Fixed**
- **Room control kept across restarts, also when start-up is bumpy**: no staging runs before the stored HVAC mode, target and preset are back (a coordinator update during start-up used to run with preset none and drop the stored integral), and a heat pump's integral is only dropped after 5 minutes out of comfort, so a moment of minimal right after a restart (room sensors not all available yet) keeps it.
- **Optional fields can be cleared**: in the options flow the water heat pump, the last air heat pump, the mirrored thermostats and the supply advice sensor could not be removed, because an emptied field got the stored value back. The options flow also no longer suggests the first mirrored thermostat as water heat pump.
- **A new setup preselects no followed thermostat**: the first thermostat the target is followed from was preselected as water heat pump and as Only read, and had to be cleared by hand when it is a plain room thermostat or radiator valve. Only stored devices are preselected now.

**Changed**
- **"Mirrored thermostats" is now "Follow target from thermostat"**: same setting (`mirror_climate_entity_ids`), clearer name and description: one way only, PowerClimate never writes its target back.
- **Room control looks ahead (derivative time)**: the room control now works on the room temperature expected a derivative time ahead at the current rate (a PID with the derivative on the measurement), for the proportional part and the integral. While the room warms up quickly it eases off and the integral shrinks before the target, so the push built up during a long warm-up no longer overshoots, and a steady room keeps the push it needs. New per heat pump option **Room control derivative time**: 30 minutes for an air heat pump, off for the water heat pump. Tested against a simulated room with several kinds of air heat pump (linear, scaling up only at a large setpoint gap, own sensor in whole degrees, weak, strong, slow): overshoot stays below 0.25 °C. The default integral time of an air heat pump is now 10 minutes (was 15).
- **Learned power ceiling**: the power at which an air heat pump runs flat out is learned from the moments the room control pushes it to its upper offset, and kept across restarts; the integral stops growing from 95% of it. **Room control power limit** remains as a fixed override. The room correction sensor shows `room_pi_power_ceiling_w` and the derivative part as `room_pi_d`.
- **Room control survives a restart or reload**: each room controller's integral is saved every minute and when the integration stops, and continues after a Home Assistant restart or an integration reload (saving the options) when it was saved at most 30 minutes before and the preset and room target are unchanged. Before, every restart started the integral at zero, and a heat pump needed up to an hour to build its push up again. A preset or HVAC mode change, minimal and a pump turning off still start it afresh.
- **Room control starts afresh after a pump stops**: an assist that is off for 5 minutes loses its integral, and so does the water heat pump when PowerClimate turns it off. Back in comfort, the old push no longer returns at full strength.

**Removed**
- **Room control under Experimental**: the `room_pi_enabled` and `room_pi_ti_minutes` options and the Room Correction sensor are gone. There is no migration: turn room control on again on the heat pump's page and choose the comfort preset. The climate entity no longer carries `room_pi_*` attributes; they are on the per-heat-pump sensors.

## 0.9.0-alpha.4 — 2026-10-26

**Summary**
Fourth alpha of 0.9.0: assist pumps start one at a time, and setpoints stay within the range a device accepts.

**Fixed**
- **Setpoints within the device range**: a setpoint is kept within the `min_temp` and `max_temp` the device reports before it is sent. An air conditioner that accepts 16–30 °C used to reject a 31 °C setpoint ("Provided temperature 31.0 is not valid"), so its setpoint was not updated at all; it now gets 30 °C.

**Changed**
- **Assist pumps start one at a time**: the ON conditions are the same for every assist pump, so they all reached their timer in the same cycle and started together, even for a small shortage. An assist pump now waits until every other running assist has been on for the minimum ON time. If the shortage is gone by then, it stays off. While it waits, the heat pump status shows `blocked_by: stagger <seconds>s`.

## 0.9.0-alpha.3 — 2026-10-26

**Summary**
Third alpha of 0.9.0: experimental room control of the water heat pump, a Room Correction sensor, and fixes for what happened after a Home Assistant restart (assists switched on, a mirrored thermostat's setpoint taken over as the target).

**Fixed**
- **A mirrored thermostat coming back is not a setpoint change**: a mirrored thermostat that appeared or came back after a restart (no previous state, or unavailable) was treated as a new setpoint. When that thermostat also drives the water heat pump, its setpoint was PowerClimate's own, so every restart moved the target. Only a change between two known setpoints is forwarded now.
- **Assists are not switched on after a restart**: an assist pump that was still unavailable while Home Assistant started (for example an ESPHome device reconnecting) counted as running in the wrong mode and was switched to heat. PowerClimate now leaves a pump whose state is unavailable or unknown alone until it reports a mode.

**Added**
- **Room control of the water heat pump (experimental)**: an option under Options → Experimental passes the room error PowerClimate measures on to the water heat pump and raises its setpoint while a shortage lasts (integral time, default 30 minutes), within its heating offsets, in the None and Main only presets. The integral stops growing once the smoothed supply reaches the assist water temperature threshold and does not shrink while an assist pump heats, so the water heat pump keeps its push when the assist turns off. With room control the "stalled below target" assist condition waits until the water heat pump cannot push harder. The Room Correction sensor shows the correction, with the controller state as attributes (also on the climate entity as `room_pi_*`). Off by default. Meant for a water heat pump driven by a thermostat nobody sets by hand: its setpoint differs from the target on purpose, which a thermostat people use (and its schedule) would see as a manual change.

## 0.9.0-alpha.2 — 2026-10-25

**Summary**
Second alpha of 0.9.0: fixes for assists switching on or off at the wrong moment and for setpoints being resent to devices that round them.

**Fixed**
- **No assist start just before the room reaches target**: the "water hot" assist condition no longer starts an assist pump when the room reaches its target within the assist OFF ETA threshold. The pump used to start only to overshoot and switch off again minutes later.
- **Setpoints a device rounds are not resent**: setpoints are rounded to the device's temperature step before they are compared and sent, so a device's own rounding no longer looks like an external change.
- **No temperature slope right after a restart**: the room temperature slope is only reported once its samples span five minutes. Two flat samples seconds apart used to read as "not rising" and could switch an assist off.
- **Fan only and dry mode are left alone**: an assist set to fan only or dry by hand is no longer switched back to heating or cooling, also in the Main only preset.

**Changed**
- **Assists ignore water temperature spikes**: the "water at or above the threshold" assist condition uses the smoothed water temperature, the same one the supply advice control uses, so a boiler making hot water through the same pipe no longer turns assists on. The smoothing now runs on every update instead of only in the Supply advice preset; the climate attributes show it as `water_temperature_filtered` and `water_spike`.
- **Water temperature attribute is always filled**: `water_temperature` on the climate entity shows the measured water temperature whenever the sensor reports, also while PowerClimate is off or in the Boost preset.

## 0.9.0-alpha.1 — 2026-10-18

**Summary**
Alpha of 0.9.0: the Supply advice preset steers the water heat pump's supply temperature with a PI controller, a new Main only preset, and simpler sensors. The Thermal and Solar presets are removed. Several changes break existing setups; read **Changed** and **Removed** before upgrading.

**Changed**
- **MPC preset is now the Supply advice preset**: the preset (`supply_advice`), its sensor option (`supply_advice_sensor_entity_id`) and the climate attributes (`supply_advice_*`) are renamed, because any source of an advised supply temperature works — an MPC integration or a heating-curve template sensor. The source-specific `mpc_*` attributes are gone. Select the sensor again under Options → Experimental and update automations that select the `mpc` preset.
- **Supply advice preset steers the supply temperature**: the advised supply temperature is no longer sent as the water heat pump's setpoint. A PI controller moves the room setpoint within the device's heating offsets until the measured supply temperature follows the advice. Tuning (gain, integral time, minimum compressor power) lives under Options → Experimental.
- **Supply-temperature control is calm and spike-proof**: the controller uses a moving average of the supply temperature, holds its correction during a sudden supply spike (such as a boiler making hot water through the same pipe) and only moves the setpoint by at least 0.2 °C.
- **Assist pumps in the Supply advice preset** follow room demand instead of receiving the advised supply temperature as their setpoint.
- **HPx Behavior sensors are now HPx Mode sensors**: the state is the mode PowerClimate runs the pump in (`off`, `minimal`, `setpoint`, `boost`, `supply_advice`) instead of a long text; the pump's status is in the attributes, without the `hpX_` prefix. The entity IDs stay the same.
- **Diagnostics use the option names**: the `config` section of the diagnostics download lists every numeric option under its stored name (for example `min_setpoint_override` instead of `min_setpoint`).

**Added**
- **Main only preset**: PowerClimate runs as in `none`, but with only the main heat pump — the water heat pump, or the first air heat pump without one. Other heat pumps with on/off control are turned off and stay off; the rest are left untouched.
- **Target Temperature sensor**: PowerClimate's room target as a sensor, for integrations that only accept a sensor — for example as the comfort target of an external advice source, which avoids a feedback loop through the thermostat setpoint.
- **Supply Correction sensor**: the controller's correction with advice, measured supply temperature, error and P/I parts as attributes.

**Removed**
- **Thermal preset and internal thermal model**: the `Thermal` preset, the outdoor temperature sensor option and the `Internal MPC`, `Thermal Model Status` and `Thermal Advised Temperature` sensors are gone. Without an outdoor sensor the model's advice stayed at its 55 °C maximum. Use an external source for the advised supply temperature instead. A saved `Thermal` preset falls back to `none`; remove the orphaned entities by hand. The model's storage file is no longer used.
- **Solar preset and power budgets**: the `Solar` preset, the house net power sensor option, the `Power Budget` sensor and the `powerclimate.set_power_budget` / `powerclimate.clear_power_budget` services are gone. A saved `Solar` preset falls back to `none`; remove the orphaned `Power Budget` entity by hand.
- **Thermal Summary and Assist Summary sensors**: the same information is in the climate entity's attributes and in the HPx Mode sensors. Remove the orphaned entities by hand. The assist threshold settings are no longer repeated in the climate attributes.

**Internal**
- The numeric options are defined in one table; supply-temperature control and the staging rules moved out of the climate entity into separately tested modules.

**Compatibility**
- Target Home Assistant: 2024.11.0+

## 0.8.0 — 2026-10-04

**Summary**
Dutch translation, diagnostics download, translated entity names and an options flow fix.

**Highlights**
- **Dutch translation** of the config flow, options and entity names.
- **Diagnostics download**: "Download diagnostics" now includes the configuration, effective settings, coordinator data, thermal model, climate state and assist timers.
- **Translated entity names**: entities use Home Assistant's entity naming, so names follow device renames and can be translated. Existing entity IDs do not change.

**Fixes**
- Editing an existing PowerClimate entry ("Configure" → "Edit setup") no longer fails with "Unknown error occurred".
- A non-numeric heat pump temperature no longer breaks the ETA in the heat pump status.

**Internal**
- Device commands, mode target calculation and summary building moved out of the climate entity into separately tested modules; `sensor.py` is split into a `sensors` package.
- Config and options flows are tested end to end.

**Compatibility**
- Target Home Assistant: 2024.11.0+

## 0.7.0 — 2026-10-04

**Summary**
Adds cooling (air conditioning) support for air-based heat pumps.

**Highlights**
- **Cool HVAC mode**: PowerClimate now exposes `HVACMode.COOL` alongside `OFF` and `HEAT`. Air-based heat pumps that support cooling can be driven in cooling mode.
- **Heating/cooling offset separation**: The per-device setpoint offsets are now split into `lower_setpoint_offset_heating`/`upper_setpoint_offset_heating` and `lower_setpoint_offset_cooling`/`upper_setpoint_offset_cooling`.
- **Cooling defaults**: Lower cooling offset default is −4 °C, upper cooling offset default is 0 °C.
- **Water HP excluded from cooling**: The water-based heat pump is automatically turned off when PowerClimate is in Cool mode.
- **Preset behaviour in Cool mode**: Boost maximises cooling; Away raises target to max setpoint (effectively disabling cooling); Solar and MPC are heating-only and remain unaffected.
- **Assist control for cooling**: The assist controller and condition checks are mode-aware; ETA, overshoot detection, and stall detection all invert correctly for cooling.

**Fixes**
- Saving the Advanced options no longer fails; the minimum/maximum setpoint and ON/OFF ETA thresholds are now validated.
- `set_power_budget` now takes effect: service budgets are kept separate from Solar budgets and are applied immediately. Invalid targets raise an error instead of being silently ignored, and negative budgets are rejected.
- With multiple assist heat pumps, every pump now runs its own ON/OFF timer (previously only the first one switched automatically).
- HVAC modes and setpoints are compared with the device's actual state, so manual changes on a device are corrected and failed service calls are retried.
- Mirror thermostat setpoint changes are no longer dropped while a refresh is pending.
- The thermal model learns once per poll interval instead of on every heat pump state change.
- Air-only setups: the first air heat pump now shows assist information instead of being treated as the water heat pump.
- Total Power sensor reports watts (kW sources are converted) with power device and state classes.
- Power mode steers in the right direction while cooling (a lower setpoint draws more power).
- Per-device power readings in kW are converted to W for power mode and the thermal model.
- Assist pumps are only recorded as switched on/off when the mode change succeeded.
- When a heat pump reports no temperature, its current setpoint is kept instead of dropping to the minimum.
- Experimental sensors can be cleared again in the options.
- Large diagnostic attributes of the climate entity are excluded from the recorder; the broken entity picture was removed.
- Timer and thermal model state now use Home Assistant's storage helper, are saved on unload and are removed when the entry is deleted.

**Breaking Changes**
- The legacy `lower_setpoint_offset` / `upper_setpoint_offset` keys and devices without a role are no longer read; reconfigure the devices if they predate the heating/cooling split.
- Assist timer and thermal model state move to new storage files and start fresh.

**Compatibility**
- Target Home Assistant: 2024.11.0+
- No external Python package requirements.

---

## 0.6.0 — 2026-02-01

**Summary**
Major refactoring release with improved code organization, persistent timer state, and better maintainability.

**Highlights**
- **Persistent timer state**: Assist pump timer states now survive Home Assistant restarts (stored in `.storage/powerclimate_timers_*.json`).
- **Refactored config flow**: ConfigFlow and OptionsFlow now share step handlers, reducing code duplication by ~50%.
- **Cleaned up codebase**: Removed unused `device_config.py`, simplified `models.py`, consolidated duplicate utility functions.
- **HACS metadata**: Added `homeassistant` minimum version requirement to `hacs.json`.

**Breaking Changes**
- None. This release is fully backward compatible.

**Compatibility**
- Target Home Assistant: 2024.1.0+
- No external Python package requirements.

---

## 0.5.2 — 2026-01-25

**Fixes**
- Minor bug fixes and stability improvements.

---

## 0.5.1 — 2026-01-20

**Fixes**
- Ensure HACS installs from the default branch (no release zip required).
- Align release metadata with `hacs.json` to prevent missing manifest errors.

---

## 0.5.0 — 2026-01-15

**Summary**
Initial public release of PowerClimate. This integration orchestrates multiple heat pumps (water- and air-based) around a shared hydronic system to provide a single combined climate entity and diagnostic sensors.

**Highlights**
- Adds a central `climate` entity representing the combined system.
- Diagnostic `sensor` entities for temperature derivatives, thermal summary, assist behavior, and aggregated power.
- Config flow for easy setup via the Home Assistant UI.
- Services: `powerclimate.set_power_budget` and `powerclimate.clear_power_budget` for per-device power budgeting.
- **Thermostat mirroring:** Select thermostats whose setpoint changes will be mirrored into PowerClimate.

**Compatibility**
- Target Home Assistant: 2024.1.0+
- No external Python package requirements.

---

For full details, see GitHub Releases and the commit history.
