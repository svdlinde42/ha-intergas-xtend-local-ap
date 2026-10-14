"""Switch platform for the Intergas Xtend integration.

"DHW tank" turns installer parameter P046 on (1) or off (0). This changes the
boiler configuration. The write goes through the coordinator, which logs in
with the service code and reads status and parameters again straight after it.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import PARAM_DHW_TANK
from .coordinator import XtendConfigEntry, XtendCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: XtendConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches for this device."""
    async_add_entities([XtendDhwTankSwitch(entry.runtime_data)])


class XtendDhwTankSwitch(CoordinatorEntity[XtendCoordinator], SwitchEntity):
    """Turn the DHW tank on or off through installer parameter P046."""

    _attr_has_entity_name = True
    _attr_translation_key = "dhw_tank"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:water-boiler"

    def __init__(self, coordinator: XtendCoordinator) -> None:
        """Create the switch; the unique id follows the host like every entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.api.host}_dhw_tank"
        self._attr_device_info = coordinator.device_info

    @property
    def available(self) -> bool:
        """Available only when the last poll succeeded and P046 was read."""
        params = self.coordinator.params
        return super().available and params is not None and PARAM_DHW_TANK in params

    @property
    def is_on(self) -> bool | None:
        """On when P046 is 1."""
        params = self.coordinator.params
        if params is None or PARAM_DHW_TANK not in params:
            return None
        return params[PARAM_DHW_TANK] == 1

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Write P046 = 1; the coordinator reads the device again afterwards."""
        await self.coordinator.async_set_param(PARAM_DHW_TANK, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Write P046 = 0; the coordinator reads the device again afterwards."""
        await self.coordinator.async_set_param(PARAM_DHW_TANK, 0)
