"""Einrichtung und Optionen: welche WebDAV-Verbindung (Synology Drive), welcher Drive-Ordner und optional ein zweiter
(z. B. gemeinsamer) Ordner, welches IMAP-Postfach (Gmail) – alles wird beim Speichern kurz ausprobiert."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_DRIVE_GEMEINSAM,
    CONF_DRIVE_ORDNER,
    CONF_IMAP,
    CONF_NUMMERN,
    CONF_NUMMERN_GMAIL,
    CONF_WEBDAV,
    DOMAIN,
    IMAP_DOMAIN,
    KEIN,
    NAME,
    STANDARD,
    WEBDAV_DOMAIN,
)
from .gmail import GmailFehler, GmailKonto
from .webdav import FehltWebDav, WebDav, WebDavFehler, ZugangFehler

FELDER = (CONF_WEBDAV, CONF_DRIVE_ORDNER, CONF_DRIVE_GEMEINSAM, CONF_IMAP, CONF_NUMMERN, CONF_NUMMERN_GMAIL)


def _eintraege(hass: HomeAssistant, domain: str) -> list[selector.SelectOptionDict]:
    optionen = [selector.SelectOptionDict(value=e.entry_id, label=e.title or domain)
                for e in hass.config_entries.async_entries(domain)]
    return [selector.SelectOptionDict(value="", label="automatisch"), *optionen,
            selector.SelectOptionDict(value=KEIN, label="nicht verwenden")]


def _schema(hass: HomeAssistant, werte: dict[str, Any]) -> vol.Schema:
    s: dict[Any, Any] = {}
    for f in FELDER:
        standard = werte.get(f, STANDARD.get(f))
        if f in (CONF_WEBDAV, CONF_IMAP):
            sel: Any = selector.SelectSelector(selector.SelectSelectorConfig(
                options=_eintraege(hass, WEBDAV_DOMAIN if f == CONF_WEBDAV else IMAP_DOMAIN),
                mode=selector.SelectSelectorMode.DROPDOWN))
        elif f in (CONF_NUMMERN, CONF_NUMMERN_GMAIL):
            sel = selector.BooleanSelector()
        else:
            sel = selector.TextSelector()
        s[vol.Optional(f, default=standard if standard is not None else "")] = sel
    return vol.Schema(s)


def _eintrag(hass: HomeAssistant, domain: str, wahl: str) -> Any:
    if wahl == KEIN:
        return None
    eintraege = [e for e in hass.config_entries.async_entries(domain) if not getattr(e, "disabled_by", None)]
    if wahl:
        return next((e for e in eintraege if e.entry_id == wahl), None)
    return eintraege[0] if eintraege else None


def _bereinigen(eingabe: dict[str, Any]) -> dict[str, Any]:
    aus = {**STANDARD}
    for f in FELDER:
        wert = eingabe.get(f, STANDARD.get(f))
        if f in (CONF_NUMMERN, CONF_NUMMERN_GMAIL):
            aus[f] = bool(wert)
        elif f == CONF_DRIVE_ORDNER:
            aus[f] = "/" + str(wert or STANDARD[f]).strip().strip("/")
        elif f == CONF_DRIVE_GEMEINSAM:
            roh = str(wert or "").strip().strip("/")
            aus[f] = "/" + roh if roh else ""
        else:
            aus[f] = str(wert or "")
    return aus


async def pruefen(hass: HomeAssistant, daten: dict[str, Any]) -> dict[str, str]:
    """Verbindungen ausprobieren; Rückgabe: Fehler je Feld."""
    fehler: dict[str, str] = {}
    webdav = _eintrag(hass, WEBDAV_DOMAIN, daten[CONF_WEBDAV])
    imap = _eintrag(hass, IMAP_DOMAIN, daten[CONF_IMAP])
    if webdav is None and imap is None:
        return {"base": "keine_quelle"}
    if webdav is not None:
        d = dict(webdav.data or {})
        sitzung = async_get_clientsession(hass, verify_ssl=bool(d.get("verify_ssl", True)))
        zugang = (str(d.get("url") or ""), str(d.get("username") or ""), str(d.get("password") or ""))
        try:
            await WebDav(sitzung, *zugang, daten[CONF_DRIVE_ORDNER]).erreichbar()
        except ZugangFehler:
            fehler[CONF_WEBDAV] = "webdav_zugang"
        except FehltWebDav:
            fehler[CONF_DRIVE_ORDNER] = "drive_fehlt"
        except WebDavFehler:
            fehler[CONF_WEBDAV] = "webdav_fehler"
        zweiter = daten.get(CONF_DRIVE_GEMEINSAM) or ""
        if zweiter and not fehler:
            a, b = daten[CONF_DRIVE_ORDNER].casefold().rstrip("/"), zweiter.casefold().rstrip("/")
            if a == b or a.startswith(b + "/") or b.startswith(a + "/"):
                fehler[CONF_DRIVE_GEMEINSAM] = "bereiche_ueberschneiden"
            else:
                try:
                    await WebDav(sitzung, *zugang, zweiter).erreichbar()
                except FehltWebDav:
                    fehler[CONF_DRIVE_GEMEINSAM] = "gemeinsam_fehlt"
                except WebDavFehler:
                    fehler[CONF_DRIVE_GEMEINSAM] = "gemeinsam_fehlt"
    if imap is not None:
        d = dict(imap.data or {})
        konto = GmailKonto(str(d.get("server") or "imap.gmail.com"), int(d.get("port") or 993),
                           str(d.get("username") or ""), str(d.get("password") or ""), zeitlimit=20)
        try:
            await hass.async_add_executor_job(konto.verbinden)
        except GmailFehler as err:
            fehler[CONF_IMAP] = "kein_gmail" if "X-GM-EXT-1" in str(err) else "imap_zugang"
        finally:
            await hass.async_add_executor_job(konto.trennen)
    return fehler


class OrdnerstrukturConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        fehler: dict[str, str] = {}
        werte = dict(STANDARD)
        if user_input is not None:
            werte = _bereinigen(user_input)
            fehler = await pruefen(self.hass, werte)
            if not fehler:
                return self.async_create_entry(title=NAME, data={}, options=werte)
        return self.async_show_form(step_id="user", data_schema=_schema(self.hass, werte), errors=fehler)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return OrdnerstrukturOptionsFlow()


class OrdnerstrukturOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        fehler: dict[str, str] = {}
        werte = {**STANDARD, **(self.config_entry.options or {})}
        if user_input is not None:
            werte = _bereinigen(user_input)
            fehler = await pruefen(self.hass, werte)
            if not fehler:
                return self.async_create_entry(data=werte)
        return self.async_show_form(step_id="init", data_schema=_schema(self.hass, werte), errors=fehler)
