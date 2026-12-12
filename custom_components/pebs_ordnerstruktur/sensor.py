"""Sensoren: Stand je Drive-Bereich und für Gmail (Phase, Fortschritt, letzter Lauf) und die Zahl der Läufe.

Attribute werden nicht aufgezeichnet; Ordner- und Labelnamen stehen nur in der Karte (für Administratoren).
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, GEMEINSAM, SIGNAL_NEU, ist_drive
from .koordinator import Ordnerstruktur

PHASEN = ["neu", "vorschlag", "angelegt", "vorschau", "laeuft", "fehler"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
                            ) -> None:
    k: Ordnerstruktur = entry.runtime_data
    async_add_entities([*(Stand(k, ziel) for ziel in k.ziele), Laeufe(k)])


class Basis(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, k: Ordnerstruktur) -> None:
        self.k = k
        self._attr_device_info = k.geraet_info()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_NEU, self._neu))

    @callback
    def _neu(self, art: str = "daten") -> None:
        self.async_write_ha_state()


class Stand(Basis):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = PHASEN
    _attr_translation_key = "phase"

    def __init__(self, k: Ordnerstruktur, ziel: str) -> None:
        super().__init__(k)
        self.ziel = ziel
        self._attr_unique_id = f"{DOMAIN}_{ziel}_stand"
        self.entity_id = f"sensor.pebs_ordnerstruktur_{ziel}"
        self._attr_name = k.name(ziel)  # „Meine Dateien“, der zweite Drive-Ordner (z. B. „Gemeinsame Dateien“), „Gmail“
        self._attr_icon = ("mdi:folder-account-outline" if ziel == GEMEINSAM else "mdi:folder-cog-outline"
                           if ist_drive(ziel) else "mdi:email-multiple-outline")

    @property
    def native_value(self) -> str:
        return self.k.zustand(self.ziel)["phase"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        z = self.k.zustand(self.ziel)
        return {k: v for k, v in z.items() if k != "phase"}


class Laeufe(Basis):
    _attr_icon = "mdi:format-list-checks"
    _attr_native_unit_of_measurement = "Läufe"

    def __init__(self, k: Ordnerstruktur) -> None:
        super().__init__(k)
        self._attr_unique_id = f"{DOMAIN}_laeufe"
        self.entity_id = "sensor.pebs_ordnerstruktur_laeufe"
        self._attr_name = "Läufe"

    @property
    def native_value(self) -> int:
        return len(self.k.d["laeufe"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        letzter = self.k.d["laeufe"][0] if self.k.d["laeufe"] else None
        if not letzter:
            return {}
        return {"letzter": letzter.get("titel"), "ziel": letzter.get("ziel"), "status": letzter.get("status"),
                "zeit": letzter.get("ende") or letzter.get("start"), "text": letzter.get("text"),
                "laeuft": [z for z, j in self.k.job.items() if j]}
