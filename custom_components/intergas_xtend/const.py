"""Constants for the Intergas Xtend integration."""

from __future__ import annotations

DOMAIN = "intergas_xtend"

# Default IP of the Xtend on its own Wi-Fi access point (see AGENTS.md).
DEFAULT_HOST = "10.20.30.1"

# Poll interval in seconds. Polling also keeps the access point awake,
# which switches itself off after about 15 minutes without requests.
DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 60

# Separate interval in seconds for reading the installer parameters (owner
# decision, 2026-10-14). The settings change rarely, so they are read far less
# often than the status. Entries created before this option existed have no
# value for it and get the default.
CONF_PARAMS_INTERVAL = "params_interval"
DEFAULT_PARAMS_INTERVAL = 60
MIN_PARAMS_INTERVAL = 10
MAX_PARAMS_INTERVAL = 300

# Back-off when the Xtend is unreachable. Once the access point has switched
# itself off, polling cannot bring it back, so hammering it has no value.
# From the BACKOFF_START_FAILURES-th consecutive failure on the interval is
#   min(scan_interval * BACKOFF_FACTOR ** (failures - BACKOFF_START_FAILURES + 1),
#       BACKOFF_MAX_SECONDS)
# With scan_interval 10 the intervals after failures 1..7 are
# 10, 10, 20, 40, 80, 160, 300. One successful poll restores scan_interval.
BACKOFF_START_FAILURES = 3
BACKOFF_FACTOR = 2
BACKOFF_MAX_SECONDS = 300

# Translation key of the repairs issue raised when the back-off starts. The
# issue id is this key plus the host, so each config entry has its own issue.
ISSUE_AP_UNREACHABLE = "ap_unreachable"

# Device registry entry shared by every entity of one config entry. The status
# payload has no serial number or MAC address (decided 2026-10-06), so the
# device is identified by the host, like the entry's unique id.
DEVICE_NAME = "Intergas Xtend"
MANUFACTURER = "Intergas"
# Stats id of the firmware version string, e.g. "V1.20-" (docs/stats-mapping.md).
FIRMWARE_FIELD = "47e0"
# Stats id of the active notification code (n-code), confirmed against the
# device on 2026-10-06 (docs/stats-mapping.md).
NOTIFICATION_FIELD = "7940"

# Sentinel: a numeric stats field holds this value when the Xtend has no
# value for it, e.g. a sensor that is not connected (docs/stats-mapping.md).
NOT_AVAILABLE = 32767
# Sentinels for the code fields (docs/stats-mapping.md): 255 means no
# notification (7940) or no lockout (7e2c); 0 means no fault for the CV
# boiler's own OpenTherm code (8439).
NO_CODE = 255
NO_FAULT = 0

# REST status endpoint of the Xtend. Captured from the device on 2026-10-06
# (firmware V1.20-), not guessed. Request:
#   GET http://<host>/api/stats/values?fields=<comma-separated hex ids>
# Response: {"stats": {"<hex id>": <int | str>}}
STATS_PATH = "/api/stats/values"

# REST endpoints for installer parameters and notification reset. Captured from
# the device by the owner on 2026-10-14 (firmware V1.20-), not guessed. Details,
# body shapes and open questions are in docs/params-api.md.
#   POST /api/auth            {"code": "<service code>"} -> {"token", "role"}
#   GET  /api/params/values   -> {"params": {"P000": <int>, ...}}, no auth
#   POST /api/params/values   {"params": {...}}, needs cookie auth=<token><role>
#   POST /api/reset/warning   {"code": <int>}, no auth
AUTH_PATH = "/api/auth"
PARAMS_PATH = "/api/params/values"
RESET_WARNING_PATH = "/api/reset/warning"
# Default service code from the Xtend installer manual (owner decision,
# 2026-10-14). It gives the SERVICE role needed to write parameters.
SERVICE_CODE = "15"

# Installer parameters the coordinator keeps from GET /api/params/values; all
# other parameters in the response are dropped (owner decision, 2026-10-14).
# The GET has no filter: the owner tested ?params= and ?fields= and neither
# works, so the full list is read and filtered here.
PARAMS_USED: tuple[str, ...] = ("P046",)

# P046 switches the DHW tank: 1 = on, 0 = off (owner, 2026-10-14).
PARAM_DHW_TANK = "P046"

# Translation keys (strings.json "exceptions") of the errors raised when a
# write to the device fails.
EXC_SET_PARAM_FAILED = "set_param_failed"
EXC_RESET_WARNING_FAILED = "reset_warning_failed"

# The stats ids read on every poll, in request order; all of them go into one
# request. Meaning, scale factor and unit of each id are in
# docs/stats-mapping.md; that file is the only source for field semantics.
# Source: the first 32 ids are from docs/stats-mapping.md and a capture from the
# device on 2026-10-06 (summary page); the last 23 are the energy totals and
# counters of the statistics page (docs/stats-mapping.md, sections
# "Energie totaal" and "Tellers", page source and capture of 2026-10-07).
STATS_FIELDS: tuple[str, ...] = (
    "7940",
    "79b3",
    "7921",
    "7e2c",
    "77c3",
    "7e51",
    "77d2",
    "f9f2",
    "7ed3",
    "629c",
    "6280",
    "621d",
    "62ed",
    "503e",
    "5088",
    "5077",
    "5041",
    "50f2",
    "62d1",
    "620f",
    "6206",
    "8439",
    "47e0",
    "7e7a",
    "7774",
    "77de",
    "6115",
    "61ba",
    "61eb",
    "610b",
    "6101",
    "6117",
    # Statistics page: energy totals in kWh.
    "63b3",
    "63f0",
    "63df",
    "6358",
    "6339",
    "4a76",
    # Statistics page: counters (starts, hours, cycles).
    "6a8e",
    "6a8d",
    "6ac5",
    "6a6c",
    "71a7",
    "7160",
    "6a53",
    "4e13",
    "4eeb",
    "4e3a",
    "4a22",
    "4a3c",
    "4aeb",
    "8e00",
    "8ef9",
    "8e37",
    "8e18",
)
