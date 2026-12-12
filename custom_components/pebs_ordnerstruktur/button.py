"""Je ein Knopf „Struktur neu überlegen“ je Drive-Bereich und für Gmail."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, DRIVE, GEMEINSAM, GMAIL
from .koordinator import Ordnerstruktur

ICONS = {DRIVE: "mdi:folder-sync-outline", GEMEINSAM: "mdi:folder-account-outline", GMAIL: "mdi:email-sync-outline"}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
                            ) -> None:
    k: Ordnerstruktur = entry.runtime_data
    async_add_entities([NeuUeberlegen(k, ziel) for ziel in k.ziele])


class NeuUeberlegen(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, k: Ordnerstruktur, ziel: str) -> None:
        self.k = k
        self.ziel = ziel
        self._attr_unique_id = f"{DOMAIN}_{ziel}_ueberlegen"
        self.entity_id = f"button.pebs_ordnerstruktur_{ziel}_neu_ueberlegen"
        self._attr_icon = ICONS[ziel]
        self._attr_device_info = k.geraet_info()
        self._attr_name = f"{k.name(ziel)}: Struktur neu überlegen"

    async def async_press(self) -> None:
        await self.k.async_ueberlegen(self.ziel)
