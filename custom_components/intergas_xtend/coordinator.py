"""Coordinator for the Intergas Xtend integration.

One ``XtendCoordinator`` per config entry does the periodic status GET. It is
the only source of HTTP traffic to the device: entities read
``coordinator.data`` and never call the device themselves. Polling also keeps
the access point awake (it switches off after about 15 minutes without
requests), so the coordinator owns the poll interval.

Once the access point is off, polling cannot bring it back: the user must
re-enable it on the device. So after BACKOFF_START_FAILURES consecutive
failures the coordinator doubles its interval per failure up to
BACKOFF_MAX_SECONDS, and one successful poll restores the configured interval.
When the back-off starts the coordinator also raises a repairs issue with the
recovery steps; the next successful poll deletes it. Only scheduled polls
count as failures: a manual poll (the "Poll now" button or the
``homeassistant.update_entity`` service) that fails keeps the current interval.

The coordinator also reads the installer parameters, far less often than the
status: after a successful status poll, once params_interval has passed. They
are stored in ``coordinator.params``, not in ``coordinator.data``, so the
status entities do not change. Writes (a parameter, a notification reset) also
go through the coordinator, which reads the device again straight after them.

This module must stay free of imports from __init__.py to avoid an import cycle.
"""

from __future__ import annotations

from datetime import timedelta
import logging
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import XtendApi, XtendError
from .const import (
    BACKOFF_FACTOR,
    BACKOFF_MAX_SECONDS,
    BACKOFF_START_FAILURES,
    CONF_PARAMS_INTERVAL,
    DEFAULT_PARAMS_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEVICE_NAME,
    DOMAIN,
    EXC_RESET_WARNING_FAILED,
    EXC_SET_PARAM_FAILED,
    FIRMWARE_FIELD,
    ISSUE_AP_UNREACHABLE,
    MANUFACTURER,
    PARAMS_USED,
)

_LOGGER = logging.getLogger(__name__)

type XtendConfigEntry = ConfigEntry[XtendCoordinator]


def scan_interval_from_entry(entry: ConfigEntry) -> int:
    """Return the configured poll interval in seconds.

    The options flow stores a changed interval in entry.options; the value
    chosen when the entry was created stays in entry.data. Options win.
    """
    return int(
        entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
    )


def params_interval_from_entry(entry: ConfigEntry) -> int:
    """Return the configured installer parameter poll interval in seconds.

    Options win over data, like scan_interval_from_entry. Entries created
    before this setting existed have the key in neither and get
    DEFAULT_PARAMS_INTERVAL.
    """
    return int(
        entry.options.get(
            CONF_PARAMS_INTERVAL,
            entry.data.get(CONF_PARAMS_INTERVAL, DEFAULT_PARAMS_INTERVAL),
        )
    )


def issue_id_for_host(host: str) -> str:
    """Return the repairs issue id for one device.

    The host is the entry's unique id, so one issue per config entry.
    """
    return f"{ISSUE_AP_UNREACHABLE}_{host}"


class XtendCoordinator(DataUpdateCoordinator[dict[str, int | str]]):
    """Poll the Xtend status endpoint at the configured interval.

    ``data`` is the raw ``stats`` dict from ``XtendApi.async_get_stats``:
    integer values stay ``int``, string values stay ``str``. Scaling and
    sentinel handling happen in the sensor layer.
    """

    config_entry: XtendConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: XtendConfigEntry, api: XtendApi
    ) -> None:
        """Create the coordinator for one device with the entry's poll interval."""
        self.api = api
        # The interval the user configured; kept separately so the back-off
        # logic can restore it after a successful poll.
        self.scan_interval = scan_interval_from_entry(entry)
        # Consecutive failed scheduled polls; 0 after every successful poll.
        self.failures = 0
        # True while the poll in progress was started by the scheduler, False
        # for a manual poll. Set by _async_refresh, read by _register_failure.
        self._scheduled_poll = False
        # Installer parameters, only the keys in PARAMS_USED; None until the
        # first successful read and after a failed one.
        self.params: dict[str, int] | None = None
        self.params_interval = params_interval_from_entry(entry)
        # monotonic() time of the last params read attempt.
        self._params_read_at: float | None = None
        # True after a write: the next successful poll reads params as well.
        self._params_forced = False
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {api.host}",
            update_interval=timedelta(seconds=self.scan_interval),
        )

    @property
    def issue_id(self) -> str:
        """Id of the repairs issue raised while the device is unreachable."""
        return issue_id_for_host(self.api.host)

    @property
    def backing_off(self) -> bool:
        """True while the poll interval is stretched because the device is gone."""
        return self.failures >= BACKOFF_START_FAILURES

    @property
    def device_info(self) -> DeviceInfo:
        """Device registry entry that every entity of this entry links to.

        The firmware version comes from the last payload. Home Assistant copies
        it into the device registry when an entity is added, so a firmware
        update shows after the next reload or restart, not on the next poll.
        """
        firmware = (self.data or {}).get(FIRMWARE_FIELD)
        return DeviceInfo(
            identifiers={(DOMAIN, self.api.host)},
            name=DEVICE_NAME,
            manufacturer=MANUFACTURER,
            sw_version=firmware if isinstance(firmware, str) else None,
            configuration_url=f"http://{self.api.host}",
        )

    async def _async_refresh(
        self,
        log_failures: bool = True,
        raise_on_auth_failed: bool = False,
        scheduled: bool = False,
        raise_on_entry_error: bool = False,
    ) -> None:
        """Remember whether this poll was scheduled before running it.

        The base class is the only place that knows the difference: the
        scheduler calls it with ``scheduled=True``, ``async_refresh`` and
        ``async_request_refresh`` (button, update_entity service) do not.
        """
        self._scheduled_poll = scheduled
        await super()._async_refresh(
            log_failures=log_failures,
            raise_on_auth_failed=raise_on_auth_failed,
            scheduled=scheduled,
            raise_on_entry_error=raise_on_entry_error,
        )

    async def _async_update_data(self) -> dict[str, int | str]:
        """Fetch the status payload; any client error makes the update fail.

        ``UpdateFailed`` marks every entity unavailable instead of leaving stale
        values on screen. The base class reads ``update_interval`` after this
        method returns, so changing it here sets the delay to the next poll.
        """
        try:
            data = await self.api.async_get_stats()
        except XtendError as err:
            self._register_failure()
            raise UpdateFailed(
                f"Error fetching status from {self.api.host}: {err}"
            ) from err
        self._register_success()
        await self._async_update_params()
        return data

    async def _async_update_params(self) -> None:
        """Read the installer parameters when they are due.

        They are due when none are stored, when params_interval has passed
        since the last read, or after a write. This runs only after a
        successful status poll, so during back-off params slow down too.

        A failed read is logged at debug level and clears ``params``; it does
        not fail the poll and does not count toward the back-off.
        """
        now = monotonic()
        if (
            self.params is not None
            and not self._params_forced
            and self._params_read_at is not None
            and now - self._params_read_at < self.params_interval
        ):
            return
        self._params_forced = False
        self._params_read_at = now
        try:
            params = await self.api.async_get_params()
        except XtendError as err:
            _LOGGER.debug(
                "Error fetching installer parameters from %s: %s", self.api.host, err
            )
            self.params = None
            return
        self.params = {key: params[key] for key in PARAMS_USED if key in params}

    async def async_set_param(self, key: str, value: int) -> None:
        """Write one installer parameter, then read status and params again.

        ``async_refresh`` runs the poll straight away; ``async_request_refresh``
        would go through the debouncer and could delay it.
        """
        try:
            await self.api.async_set_params({key: value})
        except XtendError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key=EXC_SET_PARAM_FAILED,
                translation_placeholders={
                    "param": key,
                    "host": self.api.host,
                    "error": str(err),
                },
            ) from err
        self._params_forced = True
        await self.async_refresh()

    async def async_reset_warning(self, code: int) -> None:
        """Reset the active notification, then read the status again.

        The refresh reads field 7940 straight after the reset.
        """
        try:
            await self.api.async_reset_warning(code)
        except XtendError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key=EXC_RESET_WARNING_FAILED,
                translation_placeholders={
                    "code": f"n{code:03d}",
                    "host": self.api.host,
                    "error": str(err),
                },
            ) from err
        await self.async_refresh()

    def _register_failure(self) -> None:
        """Count the failure and stretch the interval from the 3rd one on.

        The base class already logs the first failure at error level and the
        rest at debug level; this method adds one warning when the back-off
        starts and nothing after that.

        A failed manual poll is not counted: the user presses "Poll now" to
        check whether the access point is back, and that check must not
        stretch the interval further.
        """
        if not self._scheduled_poll:
            _LOGGER.debug(
                "Manual poll of %s failed; keeping the interval at %d s",
                self.api.host,
                int(self.update_interval.total_seconds()),
            )
            return
        self.failures += 1
        if not self.backing_off:
            return
        # Equals scan_interval * 2 ** (failures - 2) with the default constants.
        exponent = self.failures - BACKOFF_START_FAILURES + 1
        seconds = min(
            self.scan_interval * BACKOFF_FACTOR**exponent, BACKOFF_MAX_SECONDS
        )
        if self.failures == BACKOFF_START_FAILURES:
            _LOGGER.warning(
                "%s did not answer %d polls in a row; the access point may have "
                "switched off. Polling every %d s instead of %d s, up to %d s",
                self.api.host,
                self.failures,
                seconds,
                self.scan_interval,
                BACKOFF_MAX_SECONDS,
            )
        self.update_interval = timedelta(seconds=seconds)
        # Creating an issue that already exists with the same content is a
        # no-op, so this is safe to repeat on every failure during back-off.
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self.issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_AP_UNREACHABLE,
            translation_placeholders={"host": self.api.host},
        )

    def _register_success(self) -> None:
        """Reset the failure counter and restore the configured interval.

        Manual and scheduled polls count alike here, so one successful press
        of "Poll now" ends the back-off.

        The repairs issue is deleted on every success, not only when this
        coordinator started the back-off: after a reload during an outage a new
        coordinator starts at 0 failures while the old issue still exists.
        """
        if self.backing_off:
            _LOGGER.info(
                "%s answers again after %d failed polls; polling every %d s",
                self.api.host,
                self.failures,
                self.scan_interval,
            )
        self.failures = 0
        self.update_interval = timedelta(seconds=self.scan_interval)
        ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
