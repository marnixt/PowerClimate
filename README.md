# PowerClimate

[![HACS Integration](https://img.shields.io/badge/HACS-Integration-blue?logo=hacs)](https://github.com/hacs/integration)

Home Assistant custom integration that lets one virtual thermostat run several
heat pumps together: an optional water-based heat pump plus any number of
air-based (assist) heat pumps. PowerClimate coordinates their setpoints with
per-device temperature offsets and can switch assists on and off by itself.

Not affiliated with Home Assistant.

![PowerClimate on the Home Assistant integrations page, with one hub per configured room or system.](docs/images/integration-page.png)

## Features

- **Multi-heat-pump orchestration**: one virtual thermostat drives an optional water-based heat pump and any number of air-based assist heat pumps.
- **Per-device offsets and limits**: separate lower/upper offsets for heating and cooling per device, plus global minimum/maximum setpoints.
- **Heating and cooling**: air heat pumps that can cool are used in cool mode; the water heat pump is left out of cooling.
- **Manual or automatic assists**: you decide when assists run, or let PowerClimate switch them on and off with timers and anti-short-cycle protection.
- **Anti-cycling per heat pump**: optionally, PowerClimate learns how far above its own temperature a heat pump's setpoint must stay so the compressor keeps running instead of stopping and starting again.
- **Presets**: `none`, `boost`, `away`, `main only` (only the main heat pump), `supply advice` (steer the water heat pump's supply temperature towards an advised value) and `comfort` (heat pumps push harder while the room stays below target).
- **Thermostat mirroring**: setpoint changes on selected thermostats are copied to PowerClimate.
- **Diagnostics**: a mode sensor per heat pump, room and water derivatives, total power and a diagnostics download.
- **Standard services only**: PowerClimate controls your existing `climate.*` entities through Home Assistant.

![The PowerClimate thermostat with HVAC mode and preset.](docs/images/climate-more-info.png)

## Installation

### HACS (recommended)

1. In Home Assistant, open **HACS → Integrations → Custom repositories**.
2. Add this repository's URL and set **Category** to **Integration**.
3. Search for **PowerClimate** and install it.
4. Restart Home Assistant.

Pre-releases (alpha and beta versions) are only offered when you enable them for PowerClimate in HACS.

### Manual

Copy `custom_components/powerclimate/` into your Home Assistant `config/custom_components/` and restart Home Assistant.

## Setup

1. Go to **Settings → Devices & Services → Add Integration → PowerClimate**.
2. Give the hub a name and select one or more room temperature sensors (PowerClimate uses the average of the available values).
3. Optionally select thermostats to mirror. Only their setpoint changes are copied to PowerClimate; turning a mirrored thermostat off does not turn PowerClimate off.
4. Select an optional water-based heat pump (0 or 1) and zero or more air-based assist heat pumps. On the next page, tick each heat pump PowerClimate only reads (**Only read**): it sends it nothing and only uses its readings, for example a thermostat whose schedule people use. A thermostat you follow the target from is ticked already.

   ![Selecting the water and air heat pumps.](docs/images/config-select-devices.png)

5. Configure each heat pump on its own page: power sensor, water temperature sensor (water heat pump), an optional device temperature sensor, heating and cooling offsets, whether PowerClimate may turn it on and off, and whether it takes part in room control (the `comfort` preset).

   ![Configuring an air heat pump.](docs/images/config-air-device.png)

The **device temperature sensor** is optional. Left empty, PowerClimate uses the temperature the heat pump's climate entity reports. Filled in, that sensor replaces it as the heat pump's own temperature: the base of its offsets, anti-cycling and room control. Use it when the heat pump controls on a temperature its climate entity does not show, for example the return air of an air conditioner that runs 1–2 °C above the room. Such a sensor may report whole degrees that flip every few seconds: PowerClimate follows every change and uses the highest reading of the last 5 minutes when heating (the lowest when cooling), so the setpoint clears the peaks at which the unit would stop. While the sensor is unavailable the climate entity's temperature is used.

Set the lower heating offset so that the heat pump almost, but not completely, stops: with −3 °C the setpoint is at least 17 °C while the heat pump itself measures 20 °C.

Change the setup later under the hub's **Configure** button: edit the setup and devices, tune the advanced options, or set up the experimental supply advice.

![The options menu of a PowerClimate hub.](docs/images/options-menu.png)

## Presets

| Preset | Water heat pump | Air heat pump(s) |
|--------|-----------------|------------------|
| **none** | Follows the room target within its offsets | Follow the room target if on; left alone if off (unless PowerClimate may switch them) |
| **boost** | Current temperature + upper offset | Turned on (if allowed) and set to current temperature + upper offset (cooling: + lower offset) |
| **away** | Minimal (current temperature + lower offset); the room target drops to the minimum setpoint | Turned off if allowed, otherwise minimal; in cool mode the room target rises to the maximum setpoint |
| **main only** | As in `none` | Only the main heat pump runs (the first air heat pump when there is no water heat pump); the others are turned off if allowed, otherwise left alone |
| **supply advice** | Its setpoint is steered so that the measured supply temperature follows an advice sensor | As in `none` |
| **comfort** | With room control: device temperature + room error + an integral that grows while the room stays below target; otherwise as in `none` | Same, per air heat pump with room control; otherwise as in `none` |

The supply advice preset appears once a supply advice sensor is set under **Configure → Experimental**. The comfort preset appears once a heat pump has room control on (its page under **Configure → Edit setup**).

## Sensors

Each hub is a device with these entities:

| Entity | Description |
|--------|-------------|
| Climate | The virtual thermostat; its attributes hold the full system state (room, ETA, status per heat pump, assist timers, supply control) |
| HPx Mode | Per heat pump: the mode PowerClimate runs it in (`off`, `minimal`, `setpoint`, `boost`, `supply_advice`, `comfort`), with its status as attributes |
| Temperature Derivative | Room temperature change (°C/h) |
| Water Derivative | Supply water temperature change (°C/h) |
| Total Power | Sum of the configured power sensors |
| Target Temperature | PowerClimate's room target as a sensor |
| Supply Correction | Setpoint correction of the supply-temperature control |
| HPx Room Correction | Per heat pump: setpoint correction of its room control (comfort preset) |

![The entities of a PowerClimate hub.](docs/images/device-entities.png)

## Documentation

- Detailed documentation (EN): [docs/README.md](docs/README.md)
- Gedetailleerde documentatie (NL): [docs/README-NL.md](docs/README-NL.md)
- Release notes: [CHANGELOG.md](CHANGELOG.md)

## Support

Issues and feature requests: use the GitHub issue tracker linked in the integration manifest.
