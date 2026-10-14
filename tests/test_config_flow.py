"""Config flow tests. The device is replaced by patching XtendApi.async_get_stats."""

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
import voluptuous as vol

from custom_components.intergas_xtend.api import (
    XtendConnectionError,
    XtendResponseError,
)
from custom_components.intergas_xtend.config_flow import OPTIONS_SCHEMA
from custom_components.intergas_xtend.const import CONF_PARAMS_INTERVAL, DOMAIN
from custom_components.intergas_xtend.coordinator import (
    params_interval_from_entry,
    scan_interval_from_entry,
)

GET_STATS = "custom_components.intergas_xtend.config_flow.XtendApi.async_get_stats"


async def test_user_flow_with_defaults_creates_entry(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}

    with patch(GET_STATS, return_value=stats_payload) as get_stats:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "10.20.30.1", CONF_SCAN_INTERVAL: 10}
        )
        await hass.async_block_till_done()

    # One GET validates the host in the flow; the second is the coordinator's
    # first refresh when Home Assistant sets up the new entry.
    assert get_stats.call_count == 2
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Intergas Xtend (10.20.30.1)"
    # The params interval was not entered, so the form default 60 is stored.
    assert result["data"] == {
        CONF_HOST: "10.20.30.1",
        CONF_SCAN_INTERVAL: 10,
        CONF_PARAMS_INTERVAL: 60,
    }
    assert result["result"].unique_id == "10.20.30.1"
    assert result["result"].state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("exception", "error"),
    [
        (XtendConnectionError("connection refused"), "cannot_connect"),
        (XtendResponseError("HTTP 500"), "invalid_response"),
    ],
)
async def test_user_flow_shows_error_and_recovers(
    hass: HomeAssistant,
    stats_payload: dict[str, int | str],
    exception: Exception,
    error: str,
) -> None:
    # A failed GET shows the form again with the error and the entered values;
    # the same flow then succeeds once the device answers.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    with patch(GET_STATS, side_effect=exception) as get_stats:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "10.20.30.5", CONF_SCAN_INTERVAL: 20}
        )
        await hass.async_block_till_done()

    assert get_stats.call_count == 1
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}
    suggested = {
        key.schema: key.description["suggested_value"]
        for key in result["data_schema"].schema
    }
    assert suggested == {
        CONF_HOST: "10.20.30.5",
        CONF_SCAN_INTERVAL: 20,
        CONF_PARAMS_INTERVAL: 60,
    }
    assert hass.config_entries.async_entries(DOMAIN) == []

    with patch(GET_STATS, return_value=stats_payload):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "10.20.30.5", CONF_SCAN_INTERVAL: 20}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_HOST: "10.20.30.5",
        CONF_SCAN_INTERVAL: 20,
        CONF_PARAMS_INTERVAL: 60,
    }


async def test_user_flow_aborts_when_host_is_already_configured(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    existing = MockConfigEntry(
        domain=DOMAIN,
        unique_id="10.20.30.1",
        data={CONF_HOST: "10.20.30.1", CONF_SCAN_INTERVAL: 10},
    )
    existing.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(GET_STATS, return_value=stats_payload) as get_stats:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: " 10.20.30.1 ", CONF_SCAN_INTERVAL: 10}
        )
        await hass.async_block_till_done()

    # The duplicate is detected before any request goes to the device.
    assert get_stats.call_count == 0
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


def test_scan_interval_from_entry_prefers_options() -> None:
    data_only = MockConfigEntry(
        domain=DOMAIN, data={CONF_HOST: "10.20.30.1", CONF_SCAN_INTERVAL: 15}
    )
    assert scan_interval_from_entry(data_only) == 15

    with_options = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "10.20.30.1", CONF_SCAN_INTERVAL: 15},
        options={CONF_SCAN_INTERVAL: 30},
    )
    assert scan_interval_from_entry(with_options) == 30

    neither = MockConfigEntry(domain=DOMAIN, data={CONF_HOST: "10.20.30.1"})
    assert scan_interval_from_entry(neither) == 10


async def test_options_flow_updates_scan_interval_and_reloads(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    # Verify step of the options item: saving a new interval reloads the entry
    # and the new interval is the one read from the entry afterwards.
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="10.20.30.1",
        data={CONF_HOST: "10.20.30.1", CONF_SCAN_INTERVAL: 10},
    )
    entry.add_to_hass(hass)
    # Setup does the first poll through the coordinator, so the device must
    # answer here too.
    with patch(
        "custom_components.intergas_xtend.api.XtendApi.async_get_stats",
        return_value=stats_payload,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    # The form is prefilled with the current interval.
    schema_field = next(
        key for key in result["data_schema"].schema if key == CONF_SCAN_INTERVAL
    )
    assert schema_field.description == {"suggested_value": 10}
    # The entry was made without a params interval, so the form shows 60.
    params_field = next(
        key for key in result["data_schema"].schema if key == CONF_PARAMS_INTERVAL
    )
    assert params_field.description == {"suggested_value": 60}

    with patch(
        "custom_components.intergas_xtend.async_setup_entry", return_value=True
    ) as setup_entry:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_SCAN_INTERVAL: 30, CONF_PARAMS_INTERVAL: 120}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL: 30, CONF_PARAMS_INTERVAL: 120}
    assert entry.data[CONF_SCAN_INTERVAL] == 10
    assert scan_interval_from_entry(entry) == 30
    assert params_interval_from_entry(entry) == 120
    # The update listener reloaded the entry: setup ran once more.
    assert setup_entry.call_count == 1
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize("value", [4, 61, "abc"])
def test_options_schema_rejects_interval_out_of_range(value: int | str) -> None:
    with pytest.raises(vol.Invalid):
        OPTIONS_SCHEMA({CONF_SCAN_INTERVAL: value, CONF_PARAMS_INTERVAL: 60})


@pytest.mark.parametrize(("value", "expected"), [(5, 5), ("60", 60), (30, 30)])
def test_options_schema_accepts_interval_in_range(
    value: int | str, expected: int
) -> None:
    assert OPTIONS_SCHEMA({CONF_SCAN_INTERVAL: value, CONF_PARAMS_INTERVAL: 60}) == {
        CONF_SCAN_INTERVAL: expected,
        CONF_PARAMS_INTERVAL: 60,
    }


def test_params_interval_from_entry_prefers_options_and_defaults_to_60() -> None:
    # Entries created by 0.1 and 0.2 have no params interval at all.
    old_entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_HOST: "10.20.30.1", CONF_SCAN_INTERVAL: 10}
    )
    assert params_interval_from_entry(old_entry) == 60

    data_only = MockConfigEntry(
        domain=DOMAIN, data={CONF_HOST: "10.20.30.1", CONF_PARAMS_INTERVAL: 90}
    )
    assert params_interval_from_entry(data_only) == 90

    with_options = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "10.20.30.1", CONF_PARAMS_INTERVAL: 90},
        options={CONF_PARAMS_INTERVAL: 200},
    )
    assert params_interval_from_entry(with_options) == 200


@pytest.mark.parametrize("value", [5, 9, 301, "abc"])
def test_options_schema_rejects_params_interval_out_of_range(value: int | str) -> None:
    with pytest.raises(vol.Invalid):
        OPTIONS_SCHEMA({CONF_SCAN_INTERVAL: 10, CONF_PARAMS_INTERVAL: value})


@pytest.mark.parametrize(("value", "expected"), [(10, 10), (60.0, 60), (300, 300)])
def test_options_schema_accepts_params_interval_in_range(
    value: float, expected: int
) -> None:
    # The slider gives a float; the stored value is an int like scan_interval.
    result = OPTIONS_SCHEMA({CONF_SCAN_INTERVAL: 10, CONF_PARAMS_INTERVAL: value})
    assert result[CONF_PARAMS_INTERVAL] == expected
    assert type(result[CONF_PARAMS_INTERVAL]) is int


@pytest.mark.parametrize("value", [5, 301])
async def test_user_flow_rejects_params_interval_out_of_range(
    hass: HomeAssistant, value: int
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(GET_STATS) as get_stats, pytest.raises(vol.Invalid):
        await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "10.20.30.1",
                CONF_SCAN_INTERVAL: 10,
                CONF_PARAMS_INTERVAL: value,
            },
        )
    assert get_stats.call_count == 0
    assert hass.config_entries.async_entries(DOMAIN) == []


async def test_user_flow_stores_chosen_params_interval(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(GET_STATS, return_value=stats_payload):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "10.20.30.1",
                CONF_SCAN_INTERVAL: 10,
                CONF_PARAMS_INTERVAL: 300,
            },
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PARAMS_INTERVAL] == 300
    assert params_interval_from_entry(result["result"]) == 300
