"""Constants for the everHome EcoTracker integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

# The integration domain. Must be unique across Home Assistant and match the
# folder name as well as the "domain" key in manifest.json.
DOMAIN: Final = "everhome_ecotracker"

# Human readable name used for the created device.
MANUFACTURER: Final = "everHome"
MODEL: Final = "EcoTracker"
DEFAULT_NAME: Final = "everHome EcoTracker"

# Path of the local REST endpoint exposed by the EcoTracker.
API_PATH: Final = "/v1/json"

# How often we poll the device. The EcoTracker updates frequently, so a short
# interval gives near real-time power readings without hammering the device.
DEFAULT_SCAN_INTERVAL: Final = 1
MIN_SCAN_INTERVAL: Final = 1
MAX_SCAN_INTERVAL: Final = 300
DEFAULT_UPDATE_INTERVAL: Final = timedelta(seconds=DEFAULT_SCAN_INTERVAL)

# Timeout (seconds) for a single request to the device.
REQUEST_TIMEOUT: Final = 10

# --- Reading freshness ("agePower") self-correction ---------------------------
# The device reports "agePower": the age in milliseconds of the value it just
# returned. By nudging *when* (within the poll interval) we query the device, we
# can aim to read values that are roughly TARGET_AGE milliseconds old.
#
# Note: this field is undocumented and absent on some firmware versions. When it
# is missing or implausible the controller is bypassed and we fall back to plain
# fixed-interval polling.
AGE_FIELD: Final = "agePower"

# Target age (ms) for the values we read. Configurable during onboarding.
CONF_TARGET_AGE: Final = "target_age"
DEFAULT_TARGET_AGE: Final = 100
MIN_TARGET_AGE: Final = 0
MAX_TARGET_AGE: Final = 5000

# Any reported age above this (ms) is treated as implausible and ignored, so a
# single bogus reading can never drive the controller into a strange state.
MAX_PLAUSIBLE_AGE: Final = 60_000

# The controller is a small PI loop. The proportional term reacts to the current
# error; the integral term cancels the steady-state drift that occurs when the
# device's refresh period does not evenly divide the poll interval. Both gains
# are < 1 to keep the loop well damped and non-oscillating.
AGE_KP: Final = 0.5
AGE_KI: Final = 0.2

# The per-cycle timing nudge (and the accumulated integral) is clamped to this
# fraction of the poll interval. This anti-windup bound means the controller can
# never spiral and the effective interval stays bounded: it never collapses
# toward zero nor stalls far beyond the configured value.
AGE_MAX_CORRECTION_FRACTION: Final = 0.5

# Hard floor (seconds) on the effective interval, so corrections can never make
# the integration hammer the device.
MIN_EFFECTIVE_INTERVAL: Final = 0.1
