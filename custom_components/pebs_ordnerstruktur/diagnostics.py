"""Diagnose: Einstellungen und Zählwerte – ohne Ordner-, Datei- oder Labelnamen und ohne Zugangsdaten."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import VERSION


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    k = entry.runtime_data
    ziele = {}
    for ziel in k.ziele:
        zd = k.d["ziele"][ziel]
        bestand = k.bestand.get(ziel) or {}
        ziele[ziel] = {
            "phase": k.zustand(ziel)["phase"],
            "vorschlag": len((zd.get("vorschlag") or {}).get("ordner") or []),
            "struktur": len((zd.get("struktur") or {}).get("ordner") or []),
            "auswahl": len(zd.get("auswahl") or []),
            "umbau": len(zd.get("umbau") or []),
            "vorhanden": len(bestand.get("ordner") or []),
            "alle": len(bestand.get("alle") or []),
            "dateien": bestand.get("dateien"),
            "fehler": bool(zd.get("fehler")),
        }
    return {
        "version": VERSION,
        "optionen": {key: (bool(w) if key.endswith("_eintrag") else w) for key, w in (entry.options or {}).items()},
        "ziele": ziele,
        "laeufe": [{"art": x.get("art"), "ziel": x.get("ziel"), "status": x.get("status"), "zahlen": x.get("zahlen"),
                    "eintraege": x.get("eintraege")} for x in k.d["laeufe"][:30]],
    }
