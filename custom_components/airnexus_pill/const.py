"""Constants for the AirNexus Pill integration."""

from datetime import timedelta

DOMAIN = "airnexus_pill"
DEFAULT_PORT = 1880
SCAN_INTERVAL = timedelta(seconds=15)
REMOTE_TEMP_INTERVAL = timedelta(seconds=60)

CONF_ROOM_SENSOR = "room_sensor"
# Control source the Pill had before this integration switched it to "controller".
CONF_PREV_CONTROL = "prev_control"

MIN_TEMP = 16.0
MAX_TEMP = 31.0
TEMP_STEP = 0.5

FAN_MODES = ["auto", "quiet", "1", "2", "3", "4"]
VANE_MODES = ["auto", "1", "2", "3", "4", "5", "swing"]
WIDE_VANE_MODES = ["far_left", "left", "centre", "right", "far_right", "split", "swing"]
