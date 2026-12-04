DOMAIN = "powerclimate"
PLATFORMS = ["climate", "sensor"]
COORDINATOR = "coordinator"

DEFAULT_SCAN_INTERVAL = 60  # seconds

CONF_ENTRY_NAME = "entry_name"
DEFAULT_ENTRY_NAME = "PowerClimate"
MANUFACTURER = "MaxT"

# Temperature derivative calculation windows
DERIVATIVE_WINDOW_SECONDS = 900  # 15 minutes for room temperature
DERIVATIVE_WATER_WINDOW_SECONDS = 900  # 15 minutes for water temperature
DERIVATIVE_MIN_SPAN_SECONDS = 300  # samples must span this long before a slope is reported

# Minimum interval between set_temperature/set_hvac_mode calls per device
MIN_SET_CALL_INTERVAL_SECONDS = 20
SERVICE_CALL_TIMEOUT_SECONDS = 5

# Default target temperature for new integrations
DEFAULT_TARGET_TEMPERATURE = 21.0

# Minimum delta for float comparison (prevents floating point issues)
FLOAT_COMPARISON_EPSILON = 0.01

# Temperature change threshold for detecting setpoint changes
TEMPERATURE_CHANGE_THRESHOLD = 0.01

# Setpoint comparison threshold (0.1°C precision)
SETPOINT_COMPARISON_THRESHOLD = 0.1


CONF_DEVICES = "devices"
CONF_ROOM_SENSORS = "room_sensor_entity_ids"
CONF_ROOM_SENSOR_VALUES = "room_sensor_values"
CONF_ROOM_TEMPERATURE_KEY = "room_temperature"
CONF_MIRROR_CLIMATE_ENTITIES = "mirror_climate_entity_ids"
CONF_CLIMATE_ENTITY = "climate_entity_id"
CONF_ENERGY_SENSOR = "energy_sensor_entity_id"
CONF_WATER_SENSOR = "water_sensor_entity_id"
# Optional sensor that replaces the climate entity's current_temperature as the
# heat pump's own temperature (e.g. the return air an air conditioner controls on).
CONF_DEVICE_TEMPERATURE_SENSOR = "device_temperature_sensor_entity_id"
# Such a sensor often flips between whole degrees: PowerClimate uses its highest
# reading of this window when heating (lowest when cooling), see
# device_temperature.py.
DEVICE_TEMPERATURE_WINDOW_SECONDS = 5 * 60.0
CONF_DEVICE_ID = "id"
CONF_DEVICE_NAME = "name"
CONF_DEVICE_ROLE = "device_role"
CONF_ALLOW_ON_OFF_CONTROL = "allow_on_off_control"
# What PowerClimate does with a heat pump: "controlled" sends setpoints and
# (with on/off control) modes; "observe" sends nothing and only reads it.
CONF_CONTROL_MODE = "control_mode"
CONTROL_MODE_CONTROLLED = "controlled"
CONTROL_MODE_OBSERVE = "observe"

# Device role values
DEVICE_ROLE_WATER = "water"
DEVICE_ROLE_AIR = "air"

# Heat pump operating modes
MODE_BOOST = "boost"
MODE_SETPOINT = "setpoint"
MODE_MINIMAL = "minimal"
MODE_SUPPLY_ADVICE = "supply_advice"
MODE_COMFORT = "comfort"
MODE_OFF = "off"
# A heat pump PowerClimate only reads (control mode "observe").
MODE_OBSERVE = "observe"

# Preset modes of the climate entity
PRESET_NONE = "none"
PRESET_BOOST = "boost"
PRESET_AWAY = "away"
PRESET_MAIN_ONLY = "main_only"
PRESET_SUPPLY_ADVICE = "supply_advice"
PRESET_COMFORT = "comfort"

# Sensor with an advised supply temperature from any source (heating curve,
# MPC, ...); enables the supply advice preset.
CONF_SUPPLY_ADVICE_SENSOR = "supply_advice_sensor_entity_id"

# Supply-temperature control (supply advice preset, water heat pump, heating).
# The water heat pump's setpoint is a room setpoint; a PI controller moves it
# within the device's heating offsets until the measured supply temperature
# matches the advised one.
CONF_SUPPLY_PI_KP = "supply_pi_kp"  # °C setpoint per °C supply error
CONF_SUPPLY_PI_TI_MINUTES = "supply_pi_ti_minutes"
# Below this water heat pump power the compressor is considered idle and the
# integral is frozen: the supply temperature then says nothing about output.
CONF_SUPPLY_PI_MIN_POWER_W = "supply_pi_min_power_w"
# Moving average of the measured supply temperature (time constant).
SUPPLY_FILTER_TAU_SECONDS = 120.0
# A reading this far above the average is a spike (e.g. a boiler making hot
# water through the same pipe); the controller holds its output meanwhile.
SUPPLY_SPIKE_KELVIN = 5.0
# A spike lasting longer than this is accepted as a real change.
SUPPLY_SPIKE_MAX_SECONDS = 600.0
# Only move the water heat pump's setpoint when it changes at least this much,
# so sensor noise does not send a new setpoint every few seconds (supply and
# room control).
WATER_SETPOINT_DEADBAND = 0.2

# Room control per heat pump (comfort preset, heating). A heat pump that takes
# part gets the room error PowerClimate measures, plus an integral that grows
# while a shortage lasts, relative to the temperature it measures itself.
CONF_ROOM_CONTROL = "room_control"
CONF_ROOM_CONTROL_TI_MINUTES = "room_control_ti_minutes"
# Default integral times: an air heat pump responds much faster than a water
# heat pump with floor heating.
DEFAULT_ROOM_CONTROL_TI_MINUTES_WATER = 30.0
DEFAULT_ROOM_CONTROL_TI_MINUTES_AIR = 10.0
# Derivative time: how far ahead the room control looks. It controls on the
# room temperature expected this long from now at the current rate, so it
# slows down while the room still rises towards the target. 0 turns it off.
CONF_ROOM_CONTROL_TD_MINUTES = "room_control_td_minutes"
DEFAULT_ROOM_CONTROL_TD_MINUTES_WATER = 0.0
DEFAULT_ROOM_CONTROL_TD_MINUTES_AIR = 30.0
# The expected room temperature differs at most this much from the measured
# one, so a spike in the rate does not throw the setpoint around.
ROOM_PREDICTION_MAX_SHIFT = 1.0
# Air heat pump power (W) at which it delivers all it can: a higher setpoint
# gives no extra heat, so the integral stops growing. Empty: the ceiling is
# learned (see power_ceiling).
CONF_ROOM_CONTROL_POWER_LIMIT_W = "room_control_power_limit_w"
# The power must stay at the limit this long before the integral stops, so a
# short peak does not count; also how long a push must last to learn from it.
ROOM_CONTROL_POWER_LIMIT_HOLD_SECONDS = 120.0
# A heat pump counts as flat out from this fraction of its learned ceiling.
POWER_CEILING_SATURATION_FRACTION = 0.95
# A learned ceiling follows a lower power at the upper offset this slowly.
POWER_CEILING_LOWER_TIME_CONSTANT_SECONDS = 3600.0
# A room controller's integral survives a restart or reload when it was saved
# at most this long ago (and the preset and room target are unchanged).
ROOM_SNAPSHOT_MAX_AGE_SECONDS = 30 * 60.0
# A heat pump's room control starts afresh only once the pump has been out
# of comfort (minimal, off) this long, so a moment out of comfort (a sensor
# dropping out at start-up, say) does not cost its integral.
ROOM_CONTROL_RESET_DELAY_SECONDS = 5 * 60.0
# An assist pump in comfort only turns off once the room is this far above
# target (for the assist timer).
ROOM_CONTROL_ASSIST_OFF_MARGIN = 0.5
# An assist pump's room control raises the setpoint at most this fast
# (°C per minute), so the pump starts gently instead of flat out.
ROOM_CONTROL_ASSIST_RAMP_PER_MINUTE = 0.1

# Anti-cycling (anti-pendel) per heat pump, see anti_cycle.py: a learned
# minimum setpoint offset keeps the compressor running instead of stopping
# and starting again. Heating only, all presets but boost.
CONF_ANTI_CYCLE = "anti_cycle"
CONF_ANTI_CYCLE_POWER_THRESHOLD_W = "anti_cycle_power_threshold_w"
# The compressor counts as running from this power (W).
DEFAULT_ANTI_CYCLE_POWER_THRESHOLD_W = 100.0
# Power below the threshold this long counts as a compressor stop.
ANTI_CYCLE_STOP_HOLD_SECONDS = 120.0
# A run shorter than this that ends in a stop is a short cycle.
ANTI_CYCLE_MIN_RUN_SECONDS = 15 * 60.0
# Each short cycle raises the minimum offset this much (°C)...
ANTI_CYCLE_STEP = 0.5
# ...to at most this far above the lower offset (and never above the upper).
ANTI_CYCLE_MAX_RAISE = 2.0
# Each stretch of uninterrupted running this long lowers it one step again.
ANTI_CYCLE_DECAY_SECONDS = 2 * 3600.0
# From this far below the target (°C) the room counts as at target: the
# learned offset steps aside, so the setpoint may follow the room down, and a
# compressor stop is not learned from (the room is warm enough anyway).
ANTI_CYCLE_NEAR_TARGET_MARGIN = 0.2

# Setpoint offset configuration
# Floor = current_temp + lower_offset (lower: -6 to 3)
# Ceiling = current_temp + upper_offset (upper: -3 to 6)

# Heating-specific offset keys
CONF_LOWER_SETPOINT_OFFSET_HEATING = "lower_setpoint_offset_heating"
CONF_UPPER_SETPOINT_OFFSET_HEATING = "upper_setpoint_offset_heating"

# Cooling-specific offset keys (air devices only)
CONF_LOWER_SETPOINT_OFFSET_COOLING = "lower_setpoint_offset_cooling"
CONF_UPPER_SETPOINT_OFFSET_COOLING = "upper_setpoint_offset_cooling"

# HP1 (water-based heat pump) heating defaults
DEFAULT_LOWER_SETPOINT_OFFSET_HP1 = -0.3
DEFAULT_UPPER_SETPOINT_OFFSET_HP1 = 1.5

# Assist heat pumps (HP2, HP3, etc.) heating defaults
DEFAULT_LOWER_SETPOINT_OFFSET_ASSIST = 0.0
DEFAULT_UPPER_SETPOINT_OFFSET_ASSIST = 4.0

# Assist heat pumps (HP2, HP3, etc.) cooling defaults
# Floor = current_temp - 4 (aggressive cooling)
# Ceiling = current_temp + 0 (do not cool below current temp on startup)
DEFAULT_LOWER_SETPOINT_OFFSET_COOLING = -4.0
DEFAULT_UPPER_SETPOINT_OFFSET_COOLING = 0.0

# Advanced options (stored in config_entry.options); defaults and ranges are
# in number_options.py.
# Absolute floor/ceiling for any heat pump setpoint
CONF_MIN_SETPOINT_OVERRIDE = "min_setpoint_override"
CONF_MAX_SETPOINT_OVERRIDE = "max_setpoint_override"
CONF_ASSIST_TIMER_SECONDS = "assist_timer_seconds"

# Preferred ETA thresholds in minutes
CONF_ASSIST_ON_ETA_THRESHOLD_MINUTES = "assist_on_eta_threshold_minutes"
CONF_ASSIST_OFF_ETA_THRESHOLD_MINUTES = "assist_off_eta_threshold_minutes"

# Anti-short-cycle protection for assist pumps (only applies when
# allow_on_off_control is enabled for an assist device)
CONF_ASSIST_MIN_ON_MINUTES = "assist_min_on_minutes"
CONF_ASSIST_MIN_OFF_MINUTES = "assist_min_off_minutes"
CONF_ASSIST_WATER_TEMP_THRESHOLD = "assist_water_temp_threshold"
CONF_ASSIST_STALL_TEMP_DELTA = "assist_stall_temp_delta"
CONF_MAXIMUM_OVERSHOOT = "maximum_overshoot"

SUMMARY_SIGNAL_TEMPLATE = "powerclimate_summary_update_{entry_id}"
