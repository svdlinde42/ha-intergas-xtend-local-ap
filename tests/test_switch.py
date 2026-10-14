"""Tests for the "DHW tank" switch (installer parameter P046).

The params GET is patched by the autouse fixture in tests/conftest.py with
params_payload_sample. That is a stand-in, not the owner's capture
(tests/fixtures/params_values.json is not stored yet); its P046 = 1 is the
value the owner reported on 2026-10-14.
"""

import json
from pathlib import Path
from unittest.mock import patch

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_ICON,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.intergas_xtend.api import XtendAuthError, XtendConnectionError
from custom_components.intergas_xtend.const import DOMAIN, EXC_SET_PARAM_FAILED

from .conftest import GET_PARAMS
from .test_coordinator import (
    GET_STATS,
    HOST,
    SET_PARAMS,
    fail_scheduled_polls,
    setup_entry,
)

INTEGRATION = Path(__file__).resolve().parent.parent / (
    "custom_components/intergas_xtend"
)


def switch_entity_id(hass: HomeAssistant) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        SWITCH_DOMAIN, DOMAIN, f"{HOST}_dhw_tank"
    )
    assert entity_id is not None
    return entity_id


def switch_state(hass: HomeAssistant) -> str:
    state = hass.states.get(switch_entity_id(hass))
    assert state is not None
    return state.state


async def call_switch(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call(
        SWITCH_DOMAIN,
        service,
        {ATTR_ENTITY_ID: switch_entity_id(hass)},
        blocking=True,
    )
    await hass.async_block_till_done()


async def test_switch_is_registered_as_config(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    await setup_entry(hass, stats_payload)
    entity_id = switch_entity_id(hass)
    assert entity_id == "switch.intergas_xtend_dhw_tank"
    registry_entry = er.async_get(hass).async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.entity_category is EntityCategory.CONFIG
    assert registry_entry.translation_key == "dhw_tank"
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes[ATTR_ICON] == "mdi:water-boiler"
    assert state.attributes["friendly_name"] == "Intergas Xtend DHW tank"


async def test_switch_is_on_with_the_params_sample(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    await setup_entry(hass, stats_payload)
    assert switch_state(hass) == STATE_ON


async def test_switch_is_off_when_p046_is_0(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    with patch(GET_PARAMS, return_value={"P046": 0}):
        await setup_entry(hass, stats_payload)
    assert switch_state(hass) == STATE_OFF


@pytest.mark.parametrize(
    "get_params",
    [
        # params stays None after a failed read.
        {"side_effect": XtendConnectionError("refused")},
        # The response holds no P046.
        {"return_value": {"P045": 7}},
    ],
)
async def test_switch_is_unavailable_without_p046(
    hass: HomeAssistant,
    stats_payload: dict[str, int | str],
    get_params: dict[str, object],
) -> None:
    with patch(GET_PARAMS, **get_params):
        entry = await setup_entry(hass, stats_payload)
    assert entry.runtime_data.params in (None, {})
    assert switch_state(hass) == STATE_UNAVAILABLE


async def test_switch_is_unavailable_while_the_device_is_gone(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    entry = await setup_entry(hass, stats_payload)
    await fail_scheduled_polls(hass, entry.runtime_data, 1)
    assert switch_state(hass) == STATE_UNAVAILABLE


async def test_turn_off_writes_p046_0_and_refreshes(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    await setup_entry(hass, stats_payload)
    assert switch_state(hass) == STATE_ON
    with (
        patch(SET_PARAMS) as set_params,
        patch(GET_STATS, return_value=stats_payload) as get_stats,
        patch(GET_PARAMS, return_value={"P046": 0}) as get_params,
    ):
        await call_switch(hass, SERVICE_TURN_OFF)

    set_params.assert_awaited_once_with({"P046": 0})
    assert get_stats.call_count == 1
    assert get_params.call_count == 1
    assert switch_state(hass) == STATE_OFF


async def test_turn_on_writes_p046_1_and_refreshes(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    with patch(GET_PARAMS, return_value={"P046": 0}):
        await setup_entry(hass, stats_payload)
    assert switch_state(hass) == STATE_OFF
    with (
        patch(SET_PARAMS) as set_params,
        patch(GET_STATS, return_value=stats_payload) as get_stats,
        patch(GET_PARAMS, return_value={"P046": 1}) as get_params,
    ):
        await call_switch(hass, SERVICE_TURN_ON)

    set_params.assert_awaited_once_with({"P046": 1})
    assert get_stats.call_count == 1
    assert get_params.call_count == 1
    assert switch_state(hass) == STATE_ON


async def test_write_error_raises_and_keeps_the_state(
    hass: HomeAssistant, stats_payload: dict[str, int | str]
) -> None:
    await setup_entry(hass, stats_payload)
    with (
        patch(SET_PARAMS, side_effect=XtendAuthError("refused")),
        patch(GET_STATS, return_value=stats_payload) as get_stats,
        pytest.raises(HomeAssistantError) as exc_info,
    ):
        await call_switch(hass, SERVICE_TURN_OFF)

    assert exc_info.value.translation_key == EXC_SET_PARAM_FAILED
    assert get_stats.call_count == 0
    assert switch_state(hass) == STATE_ON


def test_switch_name_exists_in_all_translation_files() -> None:
    names = {}
    for name in ("strings.json", "translations/en.json", "translations/nl.json"):
        data = json.loads((INTEGRATION / name).read_text(encoding="utf-8"))
        names[name] = data["entity"]["switch"]["dhw_tank"]["name"]
    assert names == {
        "strings.json": "DHW tank",
        "translations/en.json": "DHW tank",
        "translations/nl.json": "Warmwatervat",
    }
