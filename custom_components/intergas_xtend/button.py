"""Button platform for the Intergas Xtend integration.

"Poll now" asks the coordinator for an immediate poll. It is the recovery step
named in the repairs issue: once the user has re-enabled the access point, one
successful press ends the back-off without a restart.

"Reset notification" clears the active n-code (field 7940) on the device. It
is only available while a notification is active.
"""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import NO_CODE, NOT_AVAILABLE, NOTIFICATION_FIELD
from .coordinator import XtendConfigEntry, XtendCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: XtendConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons for this device."""
    coordinator = entry.runtime_data
    async_add_entities(
        [XtendPollNowButton(coordinator), XtendResetNotificationButton(coordinator)]
    )


class XtendPollNowButton(CoordinatorEntity[XtendCoordinator], ButtonEntity):
    """Ask the coordinator for one poll right now."""

    _attr_has_entity_name = True
    _attr_translation_key = "poll_now"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: XtendCoordinator) -> None:
        """Create the button; the unique id follows the host like every entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.api.host}_poll_now"
        self._attr_device_info = coordinator.device_info

    @property
    def available(self) -> bool:
        """Always available.

        A CoordinatorEntity goes unavailable when the last poll failed. That is
        exactly when this button is needed, so it stays available.
        """
        return True

    async def async_press(self) -> None:
        """Poll once. On success the coordinator ends the back-off itself."""
        await self.coordinator.async_request_refresh()


class XtendResetNotificationButton(CoordinatorEntity[XtendCoordinator], ButtonEntity):
    """Reset the active notification (n-code) on the device."""

    _attr_has_entity_name = True
    _attr_translation_key = "reset_notification"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:bell-cancel"

    def __init__(self, coordinator: XtendCoordinator) -> None:
        """Create the button; the unique id follows the host like every entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.api.host}_reset_notification"
        self._attr_device_info = coordinator.device_info

    def _active_code(self) -> int | None:
        """Return the active n-code, or None when there is none to reset."""
        if not self.coordinator.last_update_success or not self.coordinator.data:
            return None
        raw = self.coordinator.data.get(NOTIFICATION_FIELD)
        if not isinstance(raw, int) or raw in (NO_CODE, NOT_AVAILABLE):
            return None
        return raw

    @property
    def available(self) -> bool:
        """Available only while a notification is active."""
        return self._active_code() is not None

    async def async_press(self) -> None:
        """Reset the active n-code; n082 sends {"code": 82}.

        The coordinator reads the status again straight after the reset.
        """
        code = self._active_code()
        if code is None:
            return
        await self.coordinator.async_reset_warning(code)
