"""peBs Ordnerstruktur – neue Ordnerstruktur für Synology Drive und Gmail überlegen, nach deinem OK anlegen und alte
Ordner bzw. Labels darin auflösen; Duplikate werden dabei aussortiert. Getrennt davon lassen sich einzelne Ordner bzw.
Labels umbenennen oder verschieben. Jeder Lauf steht in einer Liste und lässt sich rückgängig machen.

Zugang ohne eigene Zugangsdaten: Synology Drive über die Integration WebDAV, Gmail über die Integration IMAP
(App-Passwort). Für Drive gibt es zwei Bereiche: den eigenen Drive-Ordner („Meine Dateien“) und optional einen zweiten,
z. B. gemeinsamen Ordner – jeder mit eigener Struktur. Der Dienst ``ablageorte`` sagt anderen peBs-Integrationen, wo
Eingang und die Ordner je Thema liegen; ``dateien`` liefert die Dateien vorhandener Ordner (für das Einordnen durch
Claude im Chat). Die Karte ``custom:pebs-ordnerstruktur-karte`` wird automatisch auf allen Dashboards geladen.
Alle Dienste und die Daten der Karte sind nur für Administratoren.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType

from .const import (
    ALLE_ZIELE,
    DATEIEN_LOESCHEN_MAX,
    DATEIEN_MAX,
    DIENST_ABBRECHEN,
    DIENST_ABLAGEORTE,
    DIENST_ANLEGEN,
    DIENST_AUFLOESEN,
    DIENST_AUSWAHL,
    DIENST_DATEIEN,
    DIENST_DATEIEN_LOESCHEN,
    DIENST_DATEN,
    DIENST_DUPLIKATE_LOESCHEN,
    DIENST_EINLESEN,
    DIENST_RUECKGAENGIG,
    DIENST_UEBERLEGEN,
    DIENST_UMBAU,
    DIENST_UMBAUEN,
    DIENST_WECHSEL_SETZEN,
    DIENST_WECHSELN,
    DIENST_LEERE,
    DRIVE_ZIELE,
    DIENST_VORSCHAU,
    DIENST_VORSCHLAG,
    DOMAIN,
    DRIVE_ZIELE,
    KARTE_URL,
    NAME,
    SIGNAL_NEU,
    SPEICHER_VERSION,
    STATIC_URL,
    WS_ABO,
    WS_DATEN,
    WS_LAUF,
)
from .koordinator import Ordnerstruktur

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type OrdnerConfigEntry = ConfigEntry[Ordnerstruktur]

_ZIEL = vol.In(list(ALLE_ZIELE))
_ORDNER = vol.All(cv.ensure_list, [vol.Any(cv.string, dict)])
SCHEMA_ZIEL = vol.Schema({vol.Required("ziel"): _ZIEL})
SCHEMA_DATEN = vol.Schema({vol.Optional("ziel"): _ZIEL})
SCHEMA_VORSCHLAG = vol.Schema({vol.Required("ziel"): _ZIEL, vol.Required("ordner"): _ORDNER})
SCHEMA_ANLEGEN = vol.Schema({vol.Required("ziel"): _ZIEL, vol.Optional("ordner"): _ORDNER})
SCHEMA_AUSWAHL = vol.Schema({vol.Required("ziel"): _ZIEL, vol.Required("auswahl"): vol.All(cv.ensure_list, [dict])})
SCHEMA_UMBAU = vol.Schema({vol.Required("ziel"): _ZIEL, vol.Required("auftraege"): vol.All(cv.ensure_list, [dict])})
SCHEMA_VORSCHAU = vol.Schema({vol.Required("ziel"): _ZIEL,
                              vol.Optional("modus", default="aufloesen"): vol.In(["aufloesen", "umbau", "wechsel", "leer"]),
                              vol.Optional("ordner"): vol.All(cv.ensure_list, [cv.string])})
SCHEMA_WECHSEL = vol.Schema({vol.Required("ziel"): vol.In(list(DRIVE_ZIELE)),
                             vol.Required("eintraege"): vol.All(cv.ensure_list, [dict])})
SCHEMA_WECHSELN = vol.Schema({vol.Required("ziel"): vol.In(list(DRIVE_ZIELE))})
SCHEMA_LAUF = vol.Schema({vol.Required("lauf"): cv.string})
SCHEMA_DATEIEN_LOESCHEN = vol.Schema({vol.Required("ziel"): vol.In(list(DRIVE_ZIELE)),
                                      vol.Required("dateien"): vol.All(cv.ensure_list, [cv.string],
                                                                       vol.Length(min=1, max=DATEIEN_LOESCHEN_MAX))})
SCHEMA_ABLAGEORTE = vol.Schema({vol.Optional("themen"): vol.All(cv.ensure_list, [cv.string]),
                                vol.Optional("ziel"): vol.In(list(DRIVE_ZIELE)),
                                vol.Optional("ordner", default=False): cv.boolean})
SCHEMA_DATEIEN = vol.Schema({vol.Required("ziel"): vol.In(list(DRIVE_ZIELE)),
                             vol.Optional("ordner"): vol.All(cv.ensure_list, [cv.string]),
                             vol.Optional("max", default=500): vol.All(vol.Coerce(int), vol.Range(min=1, max=DATEIEN_MAX)),
                             vol.Optional("nur_unklar", default=False): cv.boolean})


def _geladen(hass: HomeAssistant) -> Ordnerstruktur | None:
    for eintrag in hass.config_entries.async_entries(DOMAIN):
        if eintrag.state is ConfigEntryState.LOADED:
            return eintrag.runtime_data
    return None


async def _admin(hass: HomeAssistant, call: ServiceCall) -> Ordnerstruktur:
    """Ordner verschieben und Mails umsortieren dürfen nur Administratoren."""
    if call.context.user_id:
        benutzer = await hass.auth.async_get_user(call.context.user_id)
        if benutzer is None or not benutzer.is_admin:
            raise Unauthorized(context=call.context)
    k = _geladen(hass)
    if k is None:
        raise ServiceValidationError(f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
    return k


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste und Websocket-Befehle einmalig anmelden (sie greifen auf den geladenen Eintrag zu)."""

    async def _ueberlegen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_ueberlegen(call.data["ziel"])

    async def _einlesen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_einlesen(call.data["ziel"])

    async def _vorschlag(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_vorschlag_setzen(call.data["ziel"], call.data["ordner"])

    async def _anlegen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_anlegen(call.data["ziel"], call.data.get("ordner"))

    async def _auswahl(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_auswahl_setzen(call.data["ziel"], call.data["auswahl"])

    async def _umbau(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_umbau_setzen(call.data["ziel"], call.data["auftraege"])

    async def _vorschau(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_vorschau(call.data["ziel"], call.data.get("modus", "aufloesen"),
                                                               call.data.get("ordner"))

    async def _aufloesen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_aufloesen(call.data["ziel"])

    async def _umbauen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_umbauen(call.data["ziel"])

    async def _wechsel_setzen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_wechsel_setzen(call.data["ziel"], call.data["eintraege"])

    async def _wechseln(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_wechseln(call.data["ziel"])

    async def _leere_entfernen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_leere_entfernen(call.data["ziel"])

    async def _rueckgaengig(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_rueckgaengig(call.data["lauf"])

    async def _dateien_loeschen(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_dateien_loeschen(call.data["ziel"], call.data["dateien"])

    async def _duplikate(call: ServiceCall) -> ServiceResponse:
        return await (await _admin(hass, call)).async_duplikate_loeschen(call.data["lauf"])

    async def _abbrechen(call: ServiceCall) -> ServiceResponse:
        return {"abgebrochen": (await _admin(hass, call)).async_abbrechen(call.data["ziel"])}

    async def _daten(call: ServiceCall) -> ServiceResponse:
        return (await _admin(hass, call)).dienst_daten(call.data.get("ziel"))

    async def _ablageorte(call: ServiceCall) -> ServiceResponse:
        return (await _admin(hass, call)).ablageorte(call.data.get("themen"), call.data.get("ziel"),
                                                     bool(call.data.get("ordner")))

    async def _dateien(call: ServiceCall) -> ServiceResponse:
        return (await _admin(hass, call)).dateien_liste(call.data["ziel"], call.data.get("ordner"),
                                                        int(call.data.get("max") or 500),
                                                        bool(call.data.get("nur_unklar")))

    def anmelden(name: str, funktion: Any, schema: vol.Schema | None, antwort: SupportsResponse) -> None:
        hass.services.async_register(DOMAIN, name, funktion, schema=schema, supports_response=antwort)

    optional, nur = SupportsResponse.OPTIONAL, SupportsResponse.ONLY
    anmelden(DIENST_UEBERLEGEN, _ueberlegen, SCHEMA_ZIEL, optional)
    anmelden(DIENST_EINLESEN, _einlesen, SCHEMA_ZIEL, optional)
    anmelden(DIENST_VORSCHLAG, _vorschlag, SCHEMA_VORSCHLAG, optional)
    anmelden(DIENST_ANLEGEN, _anlegen, SCHEMA_ANLEGEN, optional)
    anmelden(DIENST_AUSWAHL, _auswahl, SCHEMA_AUSWAHL, optional)
    anmelden(DIENST_UMBAU, _umbau, SCHEMA_UMBAU, optional)
    anmelden(DIENST_VORSCHAU, _vorschau, SCHEMA_VORSCHAU, optional)
    anmelden(DIENST_AUFLOESEN, _aufloesen, SCHEMA_ZIEL, optional)
    anmelden(DIENST_UMBAUEN, _umbauen, SCHEMA_ZIEL, optional)
    anmelden(DIENST_WECHSEL_SETZEN, _wechsel_setzen, SCHEMA_WECHSEL, optional)
    anmelden(DIENST_WECHSELN, _wechseln, SCHEMA_WECHSELN, optional)
    anmelden(DIENST_LEERE, _leere_entfernen, SCHEMA_WECHSELN, optional)
    anmelden(DIENST_RUECKGAENGIG, _rueckgaengig, SCHEMA_LAUF, optional)
    anmelden(DIENST_DUPLIKATE_LOESCHEN, _duplikate, SCHEMA_LAUF, optional)
    anmelden(DIENST_DATEIEN_LOESCHEN, _dateien_loeschen, SCHEMA_DATEIEN_LOESCHEN, optional)
    anmelden(DIENST_ABBRECHEN, _abbrechen, SCHEMA_ZIEL, optional)
    anmelden(DIENST_DATEN, _daten, SCHEMA_DATEN, nur)
    anmelden(DIENST_ABLAGEORTE, _ablageorte, SCHEMA_ABLAGEORTE, nur)
    anmelden(DIENST_DATEIEN, _dateien, SCHEMA_DATEIEN, nur)

    websocket_api.async_register_command(hass, ws_daten)
    websocket_api.async_register_command(hass, ws_abonnieren)
    websocket_api.async_register_command(hass, ws_lauf)
    return True


# ---------------------------------------------------------------- Websocket (für die Karte)

@websocket_api.websocket_command({vol.Required("type"): WS_DATEN})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_daten(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    k = _geladen(hass)
    if k is None:
        connection.send_error(msg["id"], "nicht_geladen", f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
        return
    connection.send_result(msg["id"], k.daten())


@websocket_api.websocket_command({vol.Required("type"): WS_LAUF, vol.Required("lauf"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_lauf(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    k = _geladen(hass)
    if k is None:
        connection.send_error(msg["id"], "nicht_geladen", f"{NAME} ist nicht geladen.")
        return
    try:
        connection.send_result(msg["id"], await k.lauf_details(msg["lauf"]))
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "unbekannt", str(err))


@websocket_api.websocket_command({vol.Required("type"): WS_ABO})
@websocket_api.require_admin
@callback
def ws_abonnieren(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Meldet der Karte Änderungen („daten“ → neu laden) und den Fortschritt laufender Abläufe."""

    @callback
    def neu(art: str = "daten") -> None:
        k = _geladen(hass)
        jobs = dict(k.job) if k else {}
        connection.send_message(websocket_api.event_message(msg["id"], {"art": art, "jobs": jobs}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_NEU, neu)
    connection.send_result(msg["id"])


# ---------------------------------------------------------------- Eintrag

async def async_setup_entry(hass: HomeAssistant, entry: OrdnerConfigEntry) -> bool:
    k = Ordnerstruktur(hass, entry)
    entry.runtime_data = k
    await k.async_laden()
    entry.async_on_unload(k.async_stop)
    await _karte_anmelden(hass)
    entry.async_on_unload(lambda: _karte_abmelden(hass))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_optionen_geaendert))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OrdnerConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: OrdnerConfigEntry) -> None:
    """Beim Entfernen Vorschläge, Läufe und Protokolle löschen (an Drive und Gmail ändert das nichts)."""
    from homeassistant.helpers.storage import Store  # noqa: PLC0415

    haupt: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, f"{DOMAIN}.{entry.entry_id}")
    daten = await haupt.async_load() or {}
    for lauf in daten.get("laeufe") or []:
        await Store(hass, SPEICHER_VERSION, f"{DOMAIN}.{entry.entry_id}.lauf_{lauf.get('id')}").async_remove()
    for ziel in ALLE_ZIELE:
        await Store(hass, SPEICHER_VERSION, f"{DOMAIN}.{entry.entry_id}.bestand_{ziel}").async_remove()
    await haupt.async_remove()


async def _optionen_geaendert(hass: HomeAssistant, entry: OrdnerConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def _karte_anmelden(hass: HomeAssistant) -> None:
    """Karte ausliefern und auf allen Dashboards laden (keine Dashboard-Ressource nötig)."""
    merker = hass.data.setdefault(DOMAIN, {})
    if not merker.get("statisch"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
        )
        merker["statisch"] = True
    frontend.add_extra_js_url(hass, KARTE_URL)
    merker["karte"] = True


def _karte_abmelden(hass: HomeAssistant) -> None:
    merker = hass.data.setdefault(DOMAIN, {})
    if merker.pop("karte", False):
        frontend.remove_extra_js_url(hass, KARTE_URL)
