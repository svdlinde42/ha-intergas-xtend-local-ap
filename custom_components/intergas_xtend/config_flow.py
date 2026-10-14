"""Config flow for the Intergas Xtend integration.

One step: the user enters the host (IP on the Xtend access point) and the poll
interval. The flow validates the host by doing one status GET. The host is the
unique id because the status payload carries no serial number or MAC address
(decided 2026-10-06); changing the IP therefore creates a new entry.

A second interval, params_interval, sets how often the installer parameters
are read. It is a slider in steps of 10 seconds; the step is our own choice.

The options flow lets the user change both intervals afterwards. Saving it
reloads the entry (update listener in __init__.py), so the coordinator picks up
the new intervals without a restart.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)
import voluptuous as vol

from .api import XtendApi, XtendConnectionError, XtendResponseError
from .const import (
    CONF_PARAMS_INTERVAL,
    DEFAULT_HOST,
    DEFAULT_PARAMS_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_PARAMS_INTERVAL,
    MAX_SCAN_INTERVAL,
    MIN_PARAMS_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import params_interval_from_entry, scan_interval_from_entry

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL_SCHEMA = vol.All(
    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
)

# The selector checks min and max and returns a float; Coerce(int) keeps the
# stored value an int like scan_interval.
PARAMS_INTERVAL_SCHEMA = vol.All(
    NumberSelector(
        NumberSelectorConfig(
            min=MIN_PARAMS_INTERVAL,
            max=MAX_PARAMS_INTERVAL,
            step=10,
            mode=NumberSelectorMode.SLIDER,
            unit_of_measurement="s",
        )
    ),
    vol.Coerce(int),
)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
        vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): (
            SCAN_INTERVAL_SCHEMA
        ),
        vol.Required(CONF_PARAMS_INTERVAL, default=DEFAULT_PARAMS_INTERVAL): (
            PARAMS_INTERVAL_SCHEMA
        ),
    }
)

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SCAN_INTERVAL): SCAN_INTERVAL_SCHEMA,
        vol.Required(CONF_PARAMS_INTERVAL): PARAMS_INTERVAL_SCHEMA,
    }
)


class XtendConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the user step of the Intergas Xtend config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> XtendOptionsFlow:
        """Return the options flow for an existing entry."""
        return XtendOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for host and poll interval, then validate with one status GET."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()

            api = XtendApi(async_get_clientsession(self.hass), host)
            try:
                await api.async_get_stats()
            except XtendConnectionError:
                errors["base"] = "cannot_connect"
            except XtendResponseError:
                errors["base"] = "invalid_response"
            else:
                return self.async_create_entry(
                    title=f"Intergas Xtend ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL],
                        CONF_PARAMS_INTERVAL: user_input[CONF_PARAMS_INTERVAL],
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )


class XtendOptionsFlow(OptionsFlow):
    """Change the poll intervals of an existing entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show both intervals, prefilled from options or data, and save them."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL],
                    CONF_PARAMS_INTERVAL: user_input[CONF_PARAMS_INTERVAL],
                }
            )

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                {
                    CONF_SCAN_INTERVAL: scan_interval_from_entry(self.config_entry),
                    CONF_PARAMS_INTERVAL: params_interval_from_entry(self.config_entry),
                },
            ),
        )
