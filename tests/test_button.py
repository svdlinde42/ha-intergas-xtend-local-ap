"""Tests for the "Reset notification" button.

The "Poll now" button is covered in tests/test_coordinator.py, next to the
back-off it ends.
"""

import json
from pathlib import Path
from unittest.mock import patch

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_ICON,
    STATE_UNAVAILABLE,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.intergas_xtend.const import DOMAIN

from .test_coordinator import (
    GET_STATS,
    HOST,
    RESET_WARNING,
    fail_scheduled_polls,
    setup_entry,
)

INTEGRATION = Path(__file__).resolve().parent.parent / (
    "custom_components/intergas_xtend"
)


def reset_entity_id(hass: HomeAssistant) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        BUTTON_DOMAIN, DOMAIN, f"{HOST}_reset_notification"
    )
    assert entity_id is not None
    return entity_id


async def test_reset_button_is_registered_as_config(
    hass: HomeAssistant, stats_payload_n095: dict[str, int | str]
) -> None:
    await setup_entry(hass, stats_payload_n095)
    entity_id = reset_entity_id(hass)
    assert entity_id == "button.intergas_xtend_reset_notification"
    registry_entry = er.async_get(hass).async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.entity_category is EntityCategory.CONFIG
    assert registry_entry.translation_key == "reset_notification"
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes[ATTR_ICON] == "mdi:bell-cancel"
    assert state.attributes["friendly_name"] == "Intergas Xtend Reset notification"


@pytest.mark.parametrize("raw", [255, 32767, None])
async def test_reset_button_is_unavailable_without_an_active_notification(
    hass: HomeAssistant, stats_payload: dict[str, int | str], raw: int | None
) -> None:
    # stats_payload has 7940 = 255 (no notification); 32767 and a missing
    # field also leave nothing to reset.
    stats = dict(stats_payload)
    if raw is None:
        del stats["7940"]
    else:
        stats["7940"] = raw
    await setup_entry(hass, stats)
    state = hass.states.get(reset_entity_id(hass))
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


async def test_reset_button_is_unavailable_while_the_device_is_gone(
    hass: HomeAssistant, stats_payload_n095: dict[str, int | str]
) -> None:
    entry = await setup_entry(hass, stats_payload_n095)
    await fail_scheduled_polls(hass, entry.runtime_data, 1)
    state = hass.states.get(reset_entity_id(hass))
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


async def test_pressing_reset_sends_the_active_code_and_refreshes(
    hass: HomeAssistant,
    stats_payload_n095: dict[str, int | str],
    stats_payload: dict[str, int | str],
) -> None:
    # Verify step: available with n095; a press resets code 95 and reads the
    # status again straight away. The device then reports 255.
    await setup_entry(hass, stats_payload_n095)
    entity_id = reset_entity_id(hass)
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state != STATE_UNAVAILABLE

    with (
        patch(RESET_WARNING) as reset_warning,
        patch(GET_STATS, return_value=stats_payload) as get_stats,
    ):
        await hass.services.async_call(
            BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: entity_id}, blocking=True
        )
        await hass.async_block_till_done()

    reset_warning.assert_awaited_once_with(95)
    assert get_stats.call_count == 1
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


def test_reset_button_name_exists_in_all_translation_files() -> None:
    names = {}
    for name in ("strings.json", "translations/en.json", "translations/nl.json"):
        data = json.loads((INTEGRATION / name).read_text(encoding="utf-8"))
        names[name] = data["entity"]["button"]["reset_notification"]["name"]
    assert names == {
        "strings.json": "Reset notification",
        "translations/en.json": "Reset notification",
        "translations/nl.json": "Melding resetten",
    }
