# PowerClimate

[![HACS Integration](https://img.shields.io/badge/HACS-Integration-blue?logo=hacs)](https://github.com/hacs/integration)

Home Assistant custom integration that lets one virtual thermostat run several
heat pumps together and coordinates their setpoints with per-device
temperature offsets. Release notes are in the [CHANGELOG](../CHANGELOG.md).

![PowerClimate on the Home Assistant integrations page.](images/integration-page.png)

## Features

- **Multi-heat-pump orchestration**: one virtual thermostat drives an optional water-based heat pump and any number of air-based assist heat pumps.
- **Offsets and limits**: lower/upper offsets per device for heating and cooling, and global minimum/maximum setpoints.
- **Assists: manual or automatic on/off**: optional timers and anti-short-cycle protection.
- **Anti-cycling per heat pump**: a learned minimum setpoint offset keeps the compressor running instead of stopping and starting again.
- **Presets**: `none`, `boost`, `away`, `main only` and `supply advice`.
- **Follow target from thermostat**: setpoint changes on selected thermostats (their schedule, app or buttons) become PowerClimate's target; one way only, and their HVAC on/off state is ignored.
- **Role per heat pump**: *Controlled* (PowerClimate sends setpoints and modes) or *Only read* (PowerClimate sends nothing and only uses its readings).
- **Diagnostics**: a mode sensor per heat pump, derivatives, total power and a diagnostics download.
- **Standard HA services**: PowerClimate controls existing `climate.*` entities through Home Assistant.

![The PowerClimate thermostat.](images/climate-more-info.png)

## Installation

### HACS (recommended)

1. In Home Assistant, open **HACS → Integrations → Custom repositories**.
2. Add the repository URL and set **Category** to **Integration**.
3. Search for **PowerClimate** and install it.
4. Restart Home Assistant.

Pre-releases (alpha and beta versions) are only offered when you enable them for PowerClimate in HACS.

### Manual

Copy the `custom_components/powerclimate/` folder into your Home Assistant `config/custom_components/` and restart Home Assistant.

## Configuration Flow

1. Go to **Settings → Devices & Services → Add Integration → PowerClimate**.
2. Give the hub a name and pick one or more room temperature sensors; PowerClimate uses the average of the available values.
3. Optionally select thermostats to **follow the target from**. When someone changes the setpoint of one (its schedule, app or buttons), that becomes PowerClimate's target. Only numeric setpoint changes count; HVAC mode changes of those thermostats are ignored, and PowerClimate never writes its target back.
4. Select the heat pumps: one optional water-based heat pump (0 or 1) and zero or more air-based assist heat pumps. Under **Only read**, choose which of them PowerClimate only reads (see [Role of a heat pump](#role-of-a-heat-pump)).

   ![Selecting the water and air heat pumps.](images/config-select-devices.png)

5. Configure each heat pump on its own page:
   - **Water heat pump**: power sensor, water (supply) temperature sensor, heating offsets, whether PowerClimate may turn it on and off, and [room control](#room-control-comfort-preset).
   - **Air heat pumps**: power sensor, heating and cooling offsets, whether PowerClimate may turn it on and off, and [room control](#room-control-comfort-preset).
   - A heat pump that is **Only read** asks for its sensors only.

   ![Configuring an air heat pump.](images/config-air-device.png)

Offsets are relative to the temperature the heat pump itself measures. The
lower heating offset ranges from −6 to +3 °C and the upper from −3 to +6 °C (the
same for cooling). Set the lower heating offset so that the heat pump almost,
but not completely, stops; with [anti-cycling](#anti-cycling-compressor) on,
PowerClimate lifts it where needed. The upper heating offset (**Maximum push
above own temperature**) limits how hard PowerClimate pushes a heat pump, in
every preset: on a hybrid heat pump a large push can make it fire its gas
boiler early (some, like Quatt, have their own setting for that), and a smaller
push overshoots less.

### Role of a heat pump

Each heat pump has a role, chosen where you select the heat pumps:

- **Controlled** (default): PowerClimate sends it setpoints, and with on/off
  control also modes. Offsets, on/off control, room control and the presets
  apply.
- **Only read** (listed under *Only read*): PowerClimate sends it nothing, in
  any preset (boost, away and comfort included). It only uses its readings:
  the supply temperature (for the *water at or above the threshold* assist
  condition), its power and whether it runs. Its page asks for its sensors
  only, and its mode sensor shows `observe`.

A thermostat you follow the target from that is also one of the heat pumps
must be **Only read**: otherwise PowerClimate would send it setpoints, and a
thermostat with a schedule counts those as a manual change and leaves its
schedule. The heat pump selection refuses that combination, and suggests Only
read for such a thermostat.

Later changes go through the hub's **Configure** button: **Edit setup** (name,
room sensors, thermostats to follow the target from and devices), **Advanced
options** and **Experimental**.

![The options menu.](images/options-menu.png)

## Control Algorithm

### HVAC modes

| Mode | Behaviour |
|------|-----------|
| **off** | PowerClimate sends no setpoints. The water heat pump is turned off if it has on/off control enabled; assists are left as they are. |
| **heat** | The water heat pump (if configured) and the air assists heat the room to the target. |
| **cool** | The air assists cool the room to the target. The water heat pump is turned off (if allowed), because it cannot cool. |

### Water-based heat pump (optional)

- PowerClimate sets the water heat pump's setpoint while it is heating: the room target, clamped between *device temperature + lower offset* and *device temperature + upper offset* and the global minimum/maximum setpoints.
- With **Allow PowerClimate to turn device on and off** enabled, PowerClimate also switches it:
  - on as soon as there is any heating demand (room below target), well before the assists;
  - off after a sustained overshoot: when the room stays above target + `Maximum overshoot` for the assist timer duration;
  - off when PowerClimate is turned off or set to cool.
- Without that option PowerClimate never changes its HVAC mode; you keep control.
- The water temperature is tracked when a water sensor is configured. PowerClimate also keeps a moving average of it (about two minutes) and ignores readings more than 5 K above that average for up to 10 minutes; the assist conditions and the supply advice control use this smoothed value. The climate attributes show the measured value as `water_temperature` and the smoothed value as `water_temperature_filtered`, with `water_spike` while a spike is ignored; both are filled whenever the sensor reports, also while PowerClimate is off.

### Air-based assist heat pumps (0..n)

#### Manual control (default)

- You control each assist's HVAC mode. When an assist is off, PowerClimate leaves it untouched.
- When an assist is on, PowerClimate compares the room temperature to the target:
  - **Minimal mode** (room at or above target): setpoint = device temperature + lower offset.
  - **Setpoint mode** (room below target): setpoint = target, clamped between *device temperature + lower offset* and *device temperature + upper offset*.

#### Automatic on/off control (optional)

- Enable **Allow PowerClimate to turn device on and off** for an assist to let PowerClimate manage its HVAC mode.
- PowerClimate checks conditions and uses timers (5 minutes by default) against rapid cycling:
  - **On conditions**:
    1. **ETA above the on-threshold** (60 minutes by default): the room needs longer than that to reach the target.
    2. **Water at or above the water threshold** (40 °C by default): the water heat pump runs hot. This uses the smoothed water temperature, so a short spike (such as a boiler making hot water through the same pipe) does not turn assists on.
    3. **Stalled below target**: room derivative ≤ 0 and the room is more than the stall delta (0.5 °C) below target. With the water heat pump's [room control](#room-control-comfort-preset) running, only once the water heat pump cannot push harder.
  - **Off conditions**:
    1. **ETA below the off-threshold** (15 minutes by default). Not for an assist whose [room control](#room-control-comfort-preset) runs: that pump slows down instead.
    2. **Stalled at target**: room derivative ≤ 0 and the room is within the stall delta of the target.
  - While a condition holds, its timer runs and the opposite timer resets; when neither holds, both reset.
  - PowerClimate acts only when a condition held for the full timer duration.
- **Anti-short-cycle**: PowerClimate does not turn an assist
  - off until it has been on for the *minimum on time* (20 minutes by default);
  - on until it has been off for the *minimum off time* (10 minutes by default).

  This also applies after you switch an assist by hand.
- **One at a time**: with several assists, PowerClimate starts the next one only after every running assist has been on for the *minimum on time*. If the shortage is gone by then, the next assist stays off. The heat pump status shows `stagger` with the remaining seconds while an assist waits.
- Timer states are stored and survive Home Assistant restarts.
- All setpoints are clamped between the global minimum and maximum, and within the minimum and maximum the device itself accepts, before they are sent.

## Preset Behavior

| Preset | 💧 Water heat pump | 🌬️ Air heat pump(s) |
|--------|-------------------|---------------------|
| **none** | Normal operation (follows the room target within its offsets) | Setpoint tracking when on; untouched when off, unless on/off control is enabled |
| **boost** | Device temperature + upper offset | Turned on (with on/off control) and set to device temperature + upper offset; in cool mode + lower offset |
| **away** | Minimal mode; the room target drops to the minimum setpoint | Turned off (with on/off control), otherwise minimal; in cool mode the room target rises to the maximum setpoint |
| **main only** | As in `none` | Only the main heat pump runs, as in `none`; the others are turned off (with on/off control) and never turned on, otherwise left untouched |
| **supply advice** | Steers the supply temperature towards the advice of the supply advice sensor by moving the room setpoint within the device's heating offsets (see below); without advice it falls back to normal setpoint logic | Normal assist logic based on room demand |
| **comfort** | With room control on: [room control](#room-control-comfort-preset) instead of setpoint tracking; otherwise as in `none` | Same per air heat pump with room control on (it keeps running at low power near the target instead of minimal); otherwise as in `none` |

- **Main only** runs PowerClimate with one heat pump: the water heat pump, or the first air heat pump when there is none. With a water heat pump as main, main only does not cool.
- **Supply advice** appears once a supply advice sensor is configured under **Configure → Experimental**; see [Advice sources](#advice-sources).
- **Comfort** appears once a heat pump has room control on. In cool mode it behaves like `none`.
- Switching from **away** to `none`, `main only`, `supply advice` or `comfort` restores the previous target.

### Supply Advice Control Logic

Many water heat pumps are controlled through a room thermostat: the setpoint of
their climate entity is a **room** setpoint, and the heat pump picks the supply
temperature itself. An advised supply temperature (for example 35 °C) can
therefore not be sent as a setpoint. Instead, PowerClimate steers the room
setpoint so that the **measured** supply temperature follows the advice.

- **Error**: advised supply temperature − measured supply temperature (the
  water temperature sensor of the water device).
- **PI controller**: correction = Kp · error + integral. The water device's
  setpoint becomes *device temperature + correction*.
- **Limits**: the correction stays within the water device's lower/upper
  heating offsets (default −0.3 / +1.5 °C) and the global min/max setpoint.
- **Bumpless start**: entering the preset (or a restart) starts from the
  device's current setpoint, so it does not jump.
- **Anti-windup**: the integral does not grow while the correction is at a
  limit in the direction of the error.
- **Compressor idle**: below the minimum compressor power the integral is
  frozen (the supply temperature then says nothing about the heat delivered);
  the proportional part keeps responding.
- **Overshoot**: when the room is above target + `Maximum overshoot`, the
  correction goes to the lower offset. The water overshoot shutoff still
  applies independently.
- **No advice**: if the advice sensor is `unknown`/`unavailable` (some advice
  sources report this when no heat is needed) or there is no supply reading,
  the normal setpoint logic applies and the controller keeps its state.
- **Smoothed supply**: the controller uses a moving average of the supply
  temperature (about two minutes), so sensor noise does not reach the setpoint.
- **Spikes**: a reading more than 5 K above that average (for example a boiler
  making hot water through the same pipe) holds the last correction until the
  spike is over; a jump that lasts longer than 10 minutes counts as real.
- **Deadband**: the setpoint only moves when it changes by at least 0.2 °C.
- **Assist pumps** keep following room demand; they never receive the advice.
- The controller restarts on every preset or HVAC mode change.

The tuning lives under **Configure → Experimental → Supply temperature control**.
The **Supply Correction** sensor shows the correction, with the advice, the
measured supply temperature, the error and the P and I parts as attributes, so
you can graph the controller while tuning.

**Avoid a feedback loop.** If the advice source calculates its advice from the
thermostat's room setpoint, it sees the setpoint PowerClimate itself moves: a
higher setpoint raises the advice, which raises the setpoint further. Point
the advice source's room setpoint at PowerClimate's **Target Temperature** sensor
instead, which always holds the room target you set.

**Other controllers.** If something else acts on the same advice (for example
a compressor sound-level or power limiter driven by the same supply error),
the two corrections add up. Keep PowerClimate the slower of the two (a longer
integral time) and watch the number of compressor starts.

### Advice sources

PowerClimate does not calculate the advice itself; any sensor with an advised
supply temperature in °C works:

- an integration that calculates an advised supply temperature, such as an MPC
  or heat-curve integration for your heat pump;
- a simple **heating curve** as a template sensor. Create it under
  **Settings → Devices & Services → Helpers → Create helper → Template → Template
  sensor**, with unit `°C` and device class *Temperature*. This example gives
  50 °C at −10 °C outside and 30 °C at 15 °C outside, linear in between and
  limited to that range:

  ```jinja
  {{ [[50 - 0.8 * (states('sensor.outdoor_temperature') | float + 10), 50] | min, 30] | max | round(1) }}
  ```

  Set its availability to `{{ has_value('sensor.outdoor_temperature') }}`, so
  the preset falls back to normal setpoint logic when the outdoor sensor is
  missing. Use an outdoor sensor that is not warmed by a running outdoor unit.

### Room Control (Comfort preset)

Without room control a heat pump gets the room target as its setpoint, and its
own thermostat decides how hard it works. That thermostat may read warmer than
PowerClimate's room sensors (an air conditioner's sensor sits high up, near the
warm air), and a small but lasting shortage gives it hardly any error to act
on: it runs slowly while the room stays below target. Room control changes the
setpoint of each heat pump that takes part, in the `comfort` preset (heating):

- **Setpoint**: device temperature + (room target − expected room
  temperature) + integral. The first part passes on the room error
  PowerClimate measures, one to one.
- **Looking ahead** (derivative time, default 30 minutes for an air heat pump,
  off for the water heat pump): the expected room temperature is the room
  temperature plus its current rate over the derivative time, at most 1 °C
  away. While the room warms up quickly the control already eases off and the
  integral starts to shrink before the room reaches the target, so a push
  built up during a long warm-up does not overshoot. In a steady room the
  expected and measured temperature are the same and nothing changes. Roughly
  how long the room takes to respond to the heat pump; 0 turns it off.
- **Integral**: grows while the expected room is below target and shrinks
  while it is above, by the error once per integral time (default 30 minutes
  for the water heat pump, 10 minutes for an air heat pump). A shortage of
  0.3 °C adds about 0.6 °C per hour with 30 minutes.
- **Limits**: the result stays within the device's heating offsets and the
  global min/max setpoint. With the setpoint at the upper offset the integral
  stops growing.
- **Overshoot**: when the room is above target + `Maximum overshoot`, the
  setpoint goes to the lower offset.
- **Start**: the integral starts at zero, so the first setpoint is the device
  temperature plus the room error; the controllers restart on every preset or
  HVAC mode change.
- **Restart or reload**: the integral is saved (every minute and when the
  integration stops) and continues after a Home Assistant restart or an
  integration reload, such as saving the options, when it was saved at most
  30 minutes before and the preset and room target are unchanged. Otherwise
  it starts at zero.
- **Deadband**: the setpoint only moves when it changes by at least 0.2 °C.

Water heat pump only:

- **Supply at the threshold**: once the smoothed supply temperature reaches
  the water temperature threshold (Advanced options, default 40 °C), the
  integral stops growing.
- **Assist pumps heating**: while an air heat pump heats, the integral does
  not shrink; a room above target is then the assist's doing. When the assist
  turns off, the water heat pump keeps its push.
- **Stalled room**: the *stalled below target* assist condition waits until
  the water heat pump cannot push harder (setpoint at its upper offset, or
  supply at the threshold). The ETA and water temperature conditions are
  unchanged.

Air heat pumps only:

- **Flat out**: once the pump's power has stayed at its maximum for
  2 minutes, the integral stops growing: a higher setpoint gives no extra
  heat, and the push would only have to unwind once the room reaches the
  target. It may still shrink, and the room error still passes on. The
  maximum is learned: the power the pump keeps while the room control pushes
  it to its upper offset, raised at once when the pump is seen drawing more
  and lowered over about an hour when it keeps drawing less there. It counts
  from 95% of that and is kept across restarts. Until the pump has been pushed
  that hard once, only the upper offset bounds the integral. Set **Room
  control power limit** to use a fixed power instead.
- **Stays in comfort**: the pump stays in comfort at target and while its
  off timer runs; it no longer drops to minimal. To keep its compressor from
  stopping and starting near the target, turn on
  [anti-cycling](#anti-cycling-compressor): its learned offset becomes the
  floor of the room control, and the integral does not shrink while the
  setpoint sits at that floor.
- **Starts gently**: the setpoint rises at most 0.1 °C per minute (0.5 °C in
  5 minutes), starting at the floor. The integral does not grow while the
  ramp holds the setpoint back. A controller that continues from a saved
  integral ramps on from the pump's current setpoint.
- **On and off with on/off control**: the pump turns on as soon as the room
  is below target and not warming (no stall delta), and turns off only once
  the room is 0.5 °C above target. *ETA below the off-threshold* and *Stalled
  at target* do not turn it off. The timers and the minimum on and off times
  still apply. Without on/off control nothing turns the pump off; with an
  anti-cycling floor it keeps heating gently even when the room is warm, so
  turn on/off control on for a pump in comfort.
- When the pump has been off for 5 minutes, its integral
  starts afresh once it runs comfort again. A shorter spell (a sensor dropping
  out at start-up, say) keeps the integral.

**Use it with a thermostat nobody sets by hand.** The setpoint it sends
differs from the room target on purpose. If people also use that thermostat
(its buttons, app or schedule), they see that setpoint, and the thermostat may
leave its schedule because it counts the change as manual. Keep the thermostat
people use separate from the device that drives the heat pump, or give that
heat pump the [role](#role-of-a-heat-pump) Only read (room control then does
not apply to it).

Turn it on per heat pump under **Configure → Edit setup**, in the **Control
behavior** section of the heat pump's page (**Room control (Comfort preset)**
**Room control integral time** and **Room control derivative time**, plus
**Room control power limit** for an air heat pump). It is off for new heat
pumps. The `comfort` preset appears once a heat pump has it on. Each heat pump
has an **HPx Room Correction** sensor with the correction (setpoint minus
device temperature), and the error, the P, D and I parts, whether the power is
at its maximum, the learned maximum and whether the heat pump is at its limit
as attributes, so you can graph the controller.

### Anti-cycling (compressor)

A heat pump that is on but reaches its setpoint stops its compressor and
starts it again minutes later: it cycles. PowerClimate can only steer it
through its setpoint, so with **Anti-cycling** on it learns a minimum offset
per heat pump and keeps the setpoint at least that far above the temperature
the heat pump measures, so the compressor keeps turning slowly instead.

- The compressor counts as running while the power sensor reads at least the
  **Anti-cycling compressor power threshold** (default 100 W: above standby,
  below the lowest power while running). Two minutes below it is a stop.
- A run shorter than 15 minutes raises the minimum offset by 0.5 °C, to at
  most 2 °C above the lower heating offset and never above the upper offset.
- Every 2 hours of uninterrupted running in which the offset was not needed
  (PowerClimate's own setpoint lay above the floor anyway) lowers it one step
  again. Time with the setpoint held at the floor does not count: the pump only
  ran that long thanks to the floor, and lowering it would bring the short
  cycle back. The learned offset is kept across restarts.
- Heating only, in every preset but Boost. It steps aside (and learns
  nothing) while the room is above target plus the maximum overshoot, while
  the heat pump does not heat, and when PowerClimate turns it off. A run that
  was already going when tracking began (after a restart) never counts.
- In the comfort preset the learned offset is also the floor of the room
  control.

Without on/off control a heat pump with a raised offset keeps heating gently
also when the room is warm, until the room is above target plus the maximum
overshoot. The HPx Mode sensor shows `anti_cycle_min_offset`,
`compressor_running`, `compressor_last_run_minutes`,
`anti_cycle_short_cycles` and `anti_cycle_floor_holding`.

Turn it on per heat pump in the **Control behavior** section of its page. It
is off for new heat pumps.

## Advanced Options

Fine-tune PowerClimate under **Settings → Devices & Services → PowerClimate → Configure → Advanced options**. All fields are optional; empty fields use the defaults. Changes take effect immediately.

![The advanced options.](images/options-advanced.png)

| Option | Default | Range | Description |
|--------|---------|-------|-------------|
| Minimum temperature | 16.0 °C | 10–25 °C | Absolute minimum setpoint sent to any heat pump |
| Maximum temperature | 30.0 °C | 20–35 °C | Absolute maximum setpoint sent to any heat pump |
| Maximum overshoot | 0.5 °C | 0–5 °C | Room overshoot above target after which a water heat pump with on/off control may be turned off |
| Assist timer duration | 300 s | 60–900 s | How long a condition must hold before PowerClimate acts |
| Turn-on ETA threshold | 60 min | 5–600 min | Turn an assist on when the ETA exceeds this |
| Turn-off ETA threshold | 15 min | 1–120 min | Turn an assist off when the ETA drops below this |
| Minimum ON time | 20 min | 0–180 min | Anti-short-cycle: keep an assist on at least this long |
| Minimum OFF time | 10 min | 0–180 min | Anti-short-cycle: keep an assist off at least this long |
| Water temperature threshold | 40 °C | 30–55 °C | Turn an assist on when the water reaches this temperature |
| Stall temperature difference | 0.5 °C | 0.1–2 °C | Temperature difference for stall detection |

The minimum must be below the maximum, and the off-threshold below the on-threshold.

## Experimental Options

Under **Configure → Experimental**:

- **Supply advice sensor**: a sensor with an advised supply temperature. When set, the `supply advice` preset is available.
- **Supply temperature control** (supply advice preset, heating):

| Option | Default | Range | Description |
|--------|---------|-------|-------------|
| Proportional gain | 0.15 | 0.01–1.0 | Setpoint change in °C per °C supply error |
| Integral time | 45 min | 5–240 min | Time in which the integral adds one proportional step; longer is calmer |
| Minimum compressor power | 200 W | 0–2000 W | Below this water heat pump power the integral is frozen |

Room control moved to each heat pump's page; see [Room Control](#room-control-comfort-preset).

## Device Offset Defaults

New devices start with these offsets (defined in `const.py`):

| Constant | Default | Description |
|----------|---------|-------------|
| `DEFAULT_LOWER_SETPOINT_OFFSET_HP1` | -0.3 | Water heat pump: minimal-mode offset. |
| `DEFAULT_UPPER_SETPOINT_OFFSET_HP1` | 1.5 | Water heat pump: ceiling offset. |
| `DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST` | 0.0 | Air heat pump, heating: minimal-mode offset (room satisfied). |
| `DEFAULT_UPPER_SETPOINT_OFFSET_ASSIST` | 4.0 | Air heat pump, heating: ceiling offset when chasing the room target. |
| `DEFAULT_LOWER_SETPOINT_OFFSET_COOLING` | -4.0 | Air heat pump, cooling: most aggressive cooling. |
| `DEFAULT_UPPER_SETPOINT_OFFSET_COOLING` | 0.0 | Air heat pump, cooling: least cooling (minimal). |

## Sensors

Each hub is a device. Entity IDs follow the device name, for example
`sensor.powerclimate_temperature_derivative`. The climate entity carries the
full system state (room, ETA, per-pump status, assist timers, supply control)
as attributes.

| Entity | Description |
|--------|-------------|
| **HPx Mode** | Per heat pump: the mode PowerClimate runs it in (`off`, `minimal`, `setpoint`, `boost`, `supply_advice`, `comfort`), with its status as attributes: temperatures, derivatives, ETA, power and, for assists, the active condition, timers and what blocks a switch |
| Temperature Derivative | Room temperature change (°C/h) |
| Water Derivative | Supply water temperature change (°C/h) |
| Total Power | Sum of the configured power sensors |
| Target Temperature | PowerClimate's room target, for integrations that only accept a sensor (not a diagnostic entity) |
| Supply Correction | Setpoint correction of the supply-temperature control, with its state as attributes |
| **HPx Room Correction** | Per heat pump: setpoint correction of its room control (setpoint minus device temperature), with its state as attributes; empty outside the comfort preset or when the heat pump does not take part |

![The entities of a PowerClimate hub.](images/device-entities.png)

A mode sensor and a room correction sensor are created for every configured heat pump. Derivatives use the
slope between the oldest and newest sample within a 15-minute window, like
Home Assistant's Derivative helper.

**Download diagnostics** on the hub's device page includes the configuration,
the effective settings, the coordinator data, the climate state and the assist
timers.

## Heat Pump Tips

General setup guidance (always check your device manual):

- Air heat pumps: enable the manufacturer's "heat shift" / °C offset if available to stabilize minimal mode, then tune the lower offset so assists idle gently when the room is satisfied.
- Water/hybrid heat pump: if hybrid, disable gas for space heating and cap the flow temperature around 45 °C initially for a better COP; adjust for your insulation and emitters.
