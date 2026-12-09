"""Abläufe von peBs Ordnerstruktur – für Synology Drive (WebDAV) und Gmail (IMAP):

1. Struktur neu überlegen   alles einlesen, Vorschlag bauen (Lauf „Struktur überlegt“)
2. OK – anlegen             vorgeschlagene Ordner bzw. Labels anlegen (Lauf „Struktur angelegt“)
3. Auswahl + Vorschau       gewählte alte Ordner/Labels frisch einlesen, Duplikate prüfen, Plan zeigen
4. Auflösen                 Plan ausführen, Duplikate in den Duplikate-Ordner bzw. Papierkorb (Lauf „Aufgelöst“)
5. Rückgängig               jeden Lauf mit Änderungen anhand seines Protokolls zurückdrehen

Getrennt davon „Umbenennen oder verschieben“: Aufträge {quelle, ziel} setzen, Vorschau (modus „umbau“), ausführen
(Lauf „Umbenannt/verschoben“) – unabhängig von der neuen Struktur.

Jeder Ablauf läuft im Hintergrund (je Ziel einer), meldet Fortschritt und lässt sich abbrechen. Was geschehen ist,
steht im Protokoll des Laufs – Grundlage für „Rückgängig“.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import plan as plan_drive
from . import plan_mail
from .baum import Knoten, blatt, eltern_pfad, liegt_in, tiefe, verbinden
from .const import (
    CONF_DRIVE_ORDNER,
    CONF_IMAP,
    CONF_NUMMERN,
    CONF_NUMMERN_GMAIL,
    CONF_STICHPROBE,
    CONF_WEBDAV,
    DOMAIN,
    DRIVE,
    GMAIL,
    IMAP_DOMAIN,
    KEIN,
    LABEL_STICHPROBE,
    LAEUFE_MAX,
    MAX_LABELS,
    NAME,
    PROTOKOLLE_MAX,
    SIGNAL_NEU,
    SPEICHER_VERSION,
    STANDARD,
    VERSION,
    VORSCHAU_GUELTIG_MIN,
    WEBDAV_DOMAIN,
    ZIEL_NAMEN,
)
from .gmail import GmailFehler, GmailKonto
from .ordnung import (
    AUFFANG,
    JAHR_PRAEFIX,
    KAT,
    QUARANTAENE,
    SYSTEM_PRAEFIXE,
    einordnen,
    jahre,
    norm,
    sauberer_pfad,
    unter_bewerten,
)
from .vorschlag import (
    dateien_einordnen,
    drive_alle,
    drive_bestand,
    drive_vorschlag,
    gmail_alle,
    gmail_bestand,
    gmail_vorschlag,
    unklares_pfad,
)
from .webdav import FehltWebDav, GibtEsSchon, WebDav, WebDavFehler, ZugangFehler

_LOGGER = logging.getLogger(__name__)

ARTEN = ("zusammen", "unterordner", "je_datei", "bleibt")
MODI = ("aufloesen", "umbau")
LAUF_TITEL = {
    "ueberlegen": "Struktur überlegt",
    "anlegen": "Struktur angelegt",
    "aufloesen": "Aufgelöst",
    "umbau": "Umbenannt/verschoben",
    "rueckgaengig": "Rückgängig gemacht",
    "duplikate_loeschen": "Duplikate gelöscht",
}
JOB_TITEL = {
    "ueberlegen": "Struktur überlegen",
    "einlesen": "Neu einlesen",
    "anlegen": "Struktur anlegen",
    "vorschau": "Vorschau berechnen",
    "aufloesen": "Auflösen",
    "umbau": "Umbenennen/verschieben",
    "rueckgaengig": "Rückgängig machen",
    "duplikate_loeschen": "Duplikate löschen",
}
_GMAIL_SYSTEM = ("INBOX", "[GMAIL]", "[GOOGLE MAIL]")
ANZEIGE_MAX = 300
_GEHEIM = ("pass", "token", "key", "secret", "auth", "cookie")


class Abbruch(Exception):
    """Der Nutzer hat den Ablauf abgebrochen."""


def _jetzt() -> datetime:
    return dt_util.now()


def _iso(zeit: datetime | None = None) -> str:
    return (zeit or _jetzt()).isoformat(timespec="seconds")


def _auswahl_hash(auswahl: list[dict[str, Any]]) -> str:
    return hashlib.sha1(json.dumps(auswahl, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _leer_ziel() -> dict[str, Any]:
    return {"vorschlag": None, "struktur": None, "auswahl": [], "umbau": [], "vorschau": None, "fehler": None}


def _aktiv(auswahl: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Auswahl ohne „so lassen“ – nur das wird aufgelöst."""
    return [a for a in auswahl if a.get("art") != "bleibt"]


def _texte(wert: Any, schluessel: str = "") -> list[str]:
    """Alle Texte in Daten/Optionen einer Integration – ohne Felder, die nach Zugangsdaten klingen."""
    if any(g in schluessel.lower() for g in _GEHEIM):
        return []
    if isinstance(wert, str):
        return [wert]
    if isinstance(wert, dict):
        return [t for k, v in wert.items() for t in _texte(v, str(k))]
    if isinstance(wert, (list, tuple)):
        return [t for v in wert for t in _texte(v, schluessel)]
    return []


def kat_raten(pfad: str, ziel: str) -> tuple[str | None, str | None]:
    """Kategorie und Unterkategorie eines selbst eingetragenen Ordners aus seinem Namen."""
    teile = [t for t in pfad.split("/") if t]
    if not teile:
        return None, None
    e = einordnen(teile[0], ziel, ist_name=True)
    kat = e.kat
    if kat is None:
        n = norm(teile[0])
        for k in KAT.values():
            if any(n == x or n.endswith(" " + x) for x in k.namen):
                kat = k.key
                break
    if kat is None or len(teile) < 2:
        return kat, None
    if len(teile) != 2:
        return kat, None
    js = jahre(teile[1])
    n = norm(teile[1])
    if kat == "steuern" and js and n.strip() == str(js[-1]):
        return kat, f"{JAHR_PRAEFIX}{js[-1]}"
    unter = unter_bewerten(n, KAT[kat], ziel, ist_name=True)
    if unter is None:
        for u in KAT[kat].unter_fuer(ziel):
            if n in u.namen or n == norm(u.mail if ziel == GMAIL else u.name):
                return kat, u.key
    return kat, unter


class Ordnerstruktur:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.opt: dict[str, Any] = {**STANDARD, **(entry.options or {})}
        self._store: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.d: dict[str, Any] = {"ziele": {DRIVE: _leer_ziel(), GMAIL: _leer_ziel()}, "laeufe": []}
        self.bestand: dict[str, dict[str, Any] | None] = {DRIVE: None, GMAIL: None}
        self.jobs: dict[str, asyncio.Task[Any]] = {}
        self.job: dict[str, dict[str, Any]] = {}
        self.plaene: dict[str, dict[str, Any]] = {}
        self._abbruch: dict[str, bool] = {}
        self._baum: dict[str, Any] = {}
        self._offen: dict[str, dict[str, Any]] = {}
        self._protokoll: dict[str, list[dict[str, Any]]] = {}
        self._gemeldet = 0.0
        self._melden_spaeter: asyncio.TimerHandle | None = None

    # ------------------------------------------------------------------ Grundlagen

    def geraet_info(self) -> DeviceInfo:
        return DeviceInfo(identifiers={(DOMAIN, "ordnerstruktur")}, name=NAME, manufacturer="peBs",
                          model="Ordnerstruktur für Synology Drive und Gmail", sw_version=VERSION,
                          entry_type=DeviceEntryType.SERVICE)

    def _eintrag(self, domain: str, wahl: str | None) -> Any:
        if wahl == KEIN:
            return None
        eintraege = [e for e in self.hass.config_entries.async_entries(domain) if not getattr(e, "disabled_by", None)]
        if wahl:
            return next((e for e in eintraege if e.entry_id == wahl), None)
        return eintraege[0] if eintraege else None

    @property
    def ziele(self) -> list[str]:
        aus = []
        if self._eintrag(WEBDAV_DOMAIN, self.opt.get(CONF_WEBDAV)) is not None:
            aus.append(DRIVE)
        if self._eintrag(IMAP_DOMAIN, self.opt.get(CONF_IMAP)) is not None:
            aus.append(GMAIL)
        return aus

    def _konto_titel(self, ziel: str) -> str:
        e = self._eintrag(WEBDAV_DOMAIN if ziel == DRIVE else IMAP_DOMAIN,
                          self.opt.get(CONF_WEBDAV if ziel == DRIVE else CONF_IMAP))
        return str(getattr(e, "title", "") or "")

    def _webdav(self) -> WebDav:
        e = self._eintrag(WEBDAV_DOMAIN, self.opt.get(CONF_WEBDAV))
        if e is None:
            raise ServiceValidationError("Keine WebDAV-Integration gefunden – Synology Drive ist nicht eingerichtet.")
        d = dict(e.data or {})
        session = async_get_clientsession(self.hass, verify_ssl=bool(d.get("verify_ssl", True)))
        return WebDav(session, str(d.get("url") or ""), str(d.get("username") or ""), str(d.get("password") or ""),
                      str(self.opt.get(CONF_DRIVE_ORDNER) or "/home/Drive"))

    def _gmail(self) -> GmailKonto:
        e = self._eintrag(IMAP_DOMAIN, self.opt.get(CONF_IMAP))
        if e is None:
            raise ServiceValidationError("Keine IMAP-Integration gefunden – Gmail ist nicht eingerichtet.")
        d = dict(e.data or {})
        return GmailKonto(str(d.get("server") or "imap.gmail.com"), int(d.get("port") or 993),
                          str(d.get("username") or ""), str(d.get("password") or ""))

    async def _x(self, funktion: Callable[..., Any], *args: Any) -> Any:
        return await self.hass.async_add_executor_job(funktion, *args)

    # ------------------------------------------------------------------ Speichern und Laden

    def _bestand_store(self, ziel: str) -> Store[dict[str, Any]]:
        return Store(self.hass, SPEICHER_VERSION, f"{DOMAIN}.{self.entry.entry_id}.bestand_{ziel}")

    def _protokoll_store(self, lauf_id: str) -> Store[dict[str, Any]]:
        return Store(self.hass, SPEICHER_VERSION, f"{DOMAIN}.{self.entry.entry_id}.lauf_{lauf_id}")

    async def async_laden(self) -> None:
        gespeichert = await self._store.async_load() or {}
        for ziel in (DRIVE, GMAIL):
            self.d["ziele"][ziel] = {**_leer_ziel(), **((gespeichert.get("ziele") or {}).get(ziel) or {})}
            self.d["ziele"][ziel]["vorschau"] = None  # Pläne leben nur im Speicher
            self.bestand[ziel] = await self._bestand_store(ziel).async_load()
        self.d["laeufe"] = list(gespeichert.get("laeufe") or [])
        geaendert = False
        for lauf in self.d["laeufe"]:
            if lauf.get("status") == "laeuft":
                lauf["status"] = "abgebrochen"
                lauf["ende"] = lauf.get("ende") or _iso()
                lauf["text"] = ((lauf.get("text") or "") + " – Home Assistant wurde neu gestartet").strip(" –")
                geaendert = True
        if geaendert:
            await self._store.async_save(self._speicherdaten())

    def _speicherdaten(self) -> dict[str, Any]:
        return {"ziele": {z: {k: v for k, v in d.items() if k != "vorschau"} for z, d in self.d["ziele"].items()},
                "laeufe": self.d["laeufe"][:LAEUFE_MAX]}

    def _speichern(self) -> None:
        self._store.async_delay_save(self._speicherdaten, 1)

    async def async_stop(self) -> None:
        for ziel in list(self.jobs):
            self._abbruch[ziel] = True
        for task in list(self.jobs.values()):
            if not task.done():
                task.cancel()
        if self._melden_spaeter:
            self._melden_spaeter.cancel()
        await self._store.async_save(self._speicherdaten())

    # ------------------------------------------------------------------ Melden

    @callback
    def _melden(self, art: str = "daten") -> None:
        if art == "fortschritt":
            jetzt = time.monotonic()
            if jetzt - self._gemeldet < 0.5:
                if self._melden_spaeter is None:
                    self._melden_spaeter = self.hass.loop.call_later(0.5, self._spaet_melden)
                return
            self._gemeldet = jetzt
        async_dispatcher_send(self.hass, SIGNAL_NEU, art)

    @callback
    def _spaet_melden(self) -> None:
        self._melden_spaeter = None
        self._gemeldet = time.monotonic()
        async_dispatcher_send(self.hass, SIGNAL_NEU, "fortschritt")

    @callback
    def _fortschritt(self, ziel: str, schritt: str, fertig: int = 0, gesamt: int = 0) -> None:
        job = self.job.get(ziel)
        if job is None:
            return
        job.update({"schritt": schritt, "fertig": int(fertig), "gesamt": int(gesamt)})
        self._melden("fortschritt")

    def _aus_thread(self, ziel: str, schritt: str) -> Callable[[int, int], None]:
        def melden(fertig: int, gesamt: int) -> None:
            self.hass.loop.call_soon_threadsafe(self._fortschritt, ziel, schritt, fertig, gesamt)
        return melden

    def _pruefen(self, ziel: str) -> None:
        if self._abbruch.get(ziel):
            raise Abbruch

    # ------------------------------------------------------------------ Daten für Karte, Sensoren, Dienst

    def _liste_fuer(self, ziel: str, modus: str) -> list[dict[str, Any]]:
        zd = self.d["ziele"][ziel]
        return list(zd.get("umbau") or []) if modus == "umbau" else list(zd.get("auswahl") or [])

    def _vorschau_gueltig(self, ziel: str, modus: str | None = None) -> bool:
        plan = self.plaene.get(ziel)
        if not plan:
            return False
        plan_modus = plan.get("modus") or "aufloesen"
        if modus and plan_modus != modus:
            return False
        if plan.get("auswahl_hash") != _auswahl_hash(self._liste_fuer(ziel, plan_modus)):
            return False
        erstellt = dt_util.parse_datetime(plan.get("erstellt") or "")
        return bool(erstellt and _jetzt() - erstellt <= timedelta(minutes=VORSCHAU_GUELTIG_MIN))

    def daten(self) -> dict[str, Any]:
        ziele = {}
        for ziel in self.ziele:
            zd = self.d["ziele"][ziel]
            ref = self._referenz(ziel)
            ziele[ziel] = {
                "name": ZIEL_NAMEN[ziel], "konto": self._konto_titel(ziel),
                "wurzel": self.opt.get(CONF_DRIVE_ORDNER) if ziel == DRIVE else None,
                "vorschlag": zd["vorschlag"], "struktur": zd["struktur"], "auswahl": zd["auswahl"],
                "umbau": zd.get("umbau") or [],
                "vorschau": zd["vorschau"] if self._vorschau_gueltig(ziel) else None,
                "fehler": zd["fehler"], "job": self.job.get(ziel), "bestand": self.bestand.get(ziel),
                "auffang": unklares_pfad(ref, ziel) if ref else None,
            }
        return {"version": VERSION, "ziele": ziele, "laeufe": self.d["laeufe"][:LAEUFE_MAX], "jetzt": _iso()}

    def zustand(self, ziel: str) -> dict[str, Any]:
        zd = self.d["ziele"][ziel]
        job = self.job.get(ziel)
        if job:
            phase = "laeuft"
        elif zd.get("fehler"):
            phase = "fehler"
        elif self._vorschau_gueltig(ziel):
            phase = "vorschau"
        elif zd.get("vorschlag") and not (zd["vorschlag"] or {}).get("angenommen"):
            phase = "vorschlag"
        elif zd.get("struktur"):
            phase = "angelegt"
        else:
            phase = "neu"
        letzter = next((lauf for lauf in self.d["laeufe"] if lauf.get("ziel") == ziel), None)
        bestand = self.bestand.get(ziel) or {}
        return {
            "phase": phase, "job": job.get("titel") if job else None,
            "fortschritt": round(100 * job["fertig"] / job["gesamt"]) if job and job.get("gesamt") else None,
            "schritt": job.get("schritt") if job else None, "fehler": zd.get("fehler"),
            "vorschlag_ordner": len((zd.get("vorschlag") or {}).get("ordner") or []),
            "struktur_ordner": len((zd.get("struktur") or {}).get("ordner") or []),
            "vorhandene_ordner": len(bestand.get("ordner") or []), "eingelesen": bestand.get("stand"),
            "auswahl": len(_aktiv(zd.get("auswahl") or [])),
            "bleibt": len(zd.get("auswahl") or []) - len(_aktiv(zd.get("auswahl") or [])),
            "umbau": len(zd.get("umbau") or []),
            "letzter_lauf": letzter.get("titel") if letzter else None,
            "letzter_lauf_zeit": letzter.get("ende") or letzter.get("start") if letzter else None,
            "letzter_lauf_status": letzter.get("status") if letzter else None,
        }

    def dienst_daten(self, ziel: str | None) -> dict[str, Any]:
        """Für den Dienst „daten“ (z. B. für Claude): Vorschlag, Struktur, Auswahl, Vorschau, vorhandene Ordner."""
        d = self.daten()
        if ziel:
            return {"version": d["version"], "ziel": ziel, **(d["ziele"].get(ziel) or {}),
                    "laeufe": [lauf for lauf in d["laeufe"] if lauf.get("ziel") == ziel][:20]}
        return d

    # ------------------------------------------------------------------ Läufe

    def _lauf_beginnen(self, ziel: str, art: str) -> dict[str, Any]:
        jetzt = _jetzt()
        basis = f"{jetzt:%Y%m%d-%H%M%S}-{ziel}-{art}"
        lauf_id, n = basis, 2
        while any(lauf["id"] == lauf_id for lauf in self.d["laeufe"]):
            lauf_id, n = f"{basis}-{n}", n + 1
        lauf = {"id": lauf_id, "ziel": ziel, "art": art, "titel": LAUF_TITEL[art], "start": _iso(jetzt), "ende": None,
                "status": "laeuft", "text": "", "zahlen": {}, "fehler": 0, "rueckgaengig": None, "eintraege": 0}
        self.d["laeufe"].insert(0, lauf)
        self._offen[ziel] = lauf
        self._protokoll[ziel] = []
        self._speichern()
        return lauf

    async def _protokoll_sichern(self, lauf: dict[str, Any], protokoll: list[dict[str, Any]]) -> None:
        lauf["eintraege"] = len(protokoll)
        await self._protokoll_store(lauf["id"]).async_save({"lauf": lauf["id"], "eintraege": protokoll})

    async def _lauf_beenden(self, ziel: str, text: str = "", zahlen: dict[str, Any] | None = None,
                            status: str | None = None, rueckgaengig: bool = False) -> dict[str, Any] | None:
        lauf = self._offen.pop(ziel, None)
        if lauf is None:
            return None
        protokoll = self._protokoll.pop(ziel, [])
        fehler = sum(1 for e in protokoll if e.get("fehler"))
        lauf["ende"] = _iso()
        lauf["fehler"] = fehler
        if status:
            lauf["status"] = status
        elif lauf.get("status") == "laeuft":
            lauf["status"] = "teilweise" if fehler else "fertig"
        lauf["text"] = text or lauf.get("text") or ""
        lauf["zahlen"] = zahlen or lauf.get("zahlen") or {}
        if (rueckgaengig and lauf.get("art") in ("anlegen", "aufloesen", "umbau")
                and any(e.get("ok") and e["op"] != "aufraeumen" and (e["op"] not in ("ordner", "label") or e.get("neu"))
                        for e in protokoll)):
            lauf["rueckgaengig"] = "moeglich"
        await self._protokoll_sichern(lauf, protokoll)
        await self._alte_protokolle_weg()
        self._speichern()
        return lauf

    async def _alte_protokolle_weg(self) -> None:
        for lauf in self.d["laeufe"][PROTOKOLLE_MAX:]:
            if lauf.get("eintraege") is not None and not lauf.get("protokoll_weg"):
                await self._protokoll_store(lauf["id"]).async_remove()
                lauf["protokoll_weg"] = True
                lauf["rueckgaengig"] = None if lauf.get("rueckgaengig") == "moeglich" else lauf.get("rueckgaengig")
        del self.d["laeufe"][LAEUFE_MAX:]

    def _lauf(self, lauf_id: str) -> dict[str, Any]:
        lauf = next((x for x in self.d["laeufe"] if x["id"] == lauf_id), None)
        if lauf is None:
            raise ServiceValidationError(f"Lauf „{lauf_id}“ gibt es nicht.")
        return lauf

    async def lauf_details(self, lauf_id: str, max_eintraege: int = 2000) -> dict[str, Any]:
        lauf = self._lauf(lauf_id)
        gespeichert = await self._protokoll_store(lauf_id).async_load() or {}
        eintraege = list(gespeichert.get("eintraege") or self._protokoll.get(lauf["ziel"]) or [])
        kurz = []
        for e in eintraege[:max_eintraege]:
            k = {x: v for x, v in e.items() if x != "msgids"}
            if "msgids" in e:
                k["mails"] = len(e["msgids"] or [])
            kurz.append(k)
        return {"lauf": lauf, "eintraege": kurz, "gesamt": len(eintraege)}

    # ------------------------------------------------------------------ Hintergrund-Abläufe

    def _starten(self, ziel: str, art: str, arbeit: Callable[[], Awaitable[None]]) -> None:
        if ziel not in self.ziele:
            raise ServiceValidationError(f"{ZIEL_NAMEN.get(ziel, ziel)} ist nicht eingerichtet.")
        laufend = self.jobs.get(ziel)
        if laufend is not None and not laufend.done():
            titel = (self.job.get(ziel) or {}).get("titel") or "ein Ablauf"
            raise ServiceValidationError(f"Für {ZIEL_NAMEN[ziel]} läuft gerade „{titel}“ – bitte warten oder "
                                         "abbrechen.")
        self._abbruch[ziel] = False
        self.job[ziel] = {"art": art, "titel": JOB_TITEL[art], "schritt": "startet …", "fertig": 0, "gesamt": 0,
                          "start": _iso()}
        self.d["ziele"][ziel]["fehler"] = None

        async def ablauf() -> None:
            try:
                await arbeit()
            except Abbruch:
                await self._lauf_beenden(ziel, status="abgebrochen", text="Abgebrochen", rueckgaengig=True)
                self.d["ziele"][ziel]["fehler"] = None
            except asyncio.CancelledError:
                await self._lauf_beenden(ziel, status="abgebrochen", text="Abgebrochen (Home Assistant beendet)",
                                         rueckgaengig=True)
                raise
            except (ServiceValidationError, WebDavFehler, GmailFehler) as err:
                self.d["ziele"][ziel]["fehler"] = str(err)
                await self._lauf_beenden(ziel, status="fehler", text=str(err), rueckgaengig=True)
            except Exception as err:  # noqa: BLE001
                _LOGGER.exception("%s: %s fehlgeschlagen", NAME, JOB_TITEL[art])
                self.d["ziele"][ziel]["fehler"] = f"Unerwarteter Fehler: {err}"
                await self._lauf_beenden(ziel, status="fehler", text=f"Unerwarteter Fehler: {err}", rueckgaengig=True)
            finally:
                self.job.pop(ziel, None)
                self._speichern()
                self._melden("daten")

        self.jobs[ziel] = self.entry.async_create_background_task(self.hass, ablauf(), f"{DOMAIN}_{ziel}_{art}")
        self._melden("daten")

    @callback
    def async_abbrechen(self, ziel: str) -> bool:
        task = self.jobs.get(ziel)
        if task is None or task.done():
            return False
        self._abbruch[ziel] = True
        self._fortschritt(ziel, "wird abgebrochen …", (self.job.get(ziel) or {}).get("fertig", 0),
                          (self.job.get(ziel) or {}).get("gesamt", 0))
        return True

    # ------------------------------------------------------------------ Dienste

    def _ziel(self, ziel: str) -> str:
        if ziel not in (DRIVE, GMAIL):
            raise ServiceValidationError(f"Unbekanntes Ziel „{ziel}“ (drive oder gmail).")
        return ziel

    def _referenz(self, ziel: str) -> list[dict[str, Any]]:
        """Struktur, an der sich die Empfehlungen ausrichten: die angelegte, sonst der Vorschlag."""
        zd = self.d["ziele"][ziel]
        return list(((zd.get("struktur") or {}).get("ordner")) or ((zd.get("vorschlag") or {}).get("ordner")) or [])

    async def async_ueberlegen(self, ziel: str) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        self._starten(ziel, "ueberlegen", partial(self._ueberlegen, ziel, True))
        return {"gestartet": True, "ziel": ziel}

    async def async_einlesen(self, ziel: str) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        self._starten(ziel, "einlesen", partial(self._ueberlegen, ziel, False))
        return {"gestartet": True, "ziel": ziel}

    def _ordner_bereinigen(self, ziel: str, ordner: list[Any]) -> list[dict[str, Any]]:
        aus: dict[str, dict[str, Any]] = {}
        alt = {e["pfad"].casefold(): e for e in ((self.d["ziele"][ziel].get("vorschlag") or {}).get("ordner") or [])}
        for roh in ordner or []:
            e = {"pfad": roh} if isinstance(roh, str) else dict(roh)
            pfad = sauberer_pfad(str(e.get("pfad") or ""), ziel)
            if not pfad or pfad.split("/")[0] in ("", ".", ".."):
                continue
            if any(t.startswith(("#", "@", ".")) or t == "_Duplikate" for t in pfad.split("/")):
                raise ServiceValidationError(f"„{pfad}“: Namen mit #, @, . am Anfang oder „_Duplikate“ sind "
                                             "nicht erlaubt.")
            if ziel == GMAIL and pfad.upper().startswith(("INBOX", "[GMAIL]", "[GOOGLE MAIL]")):
                raise ServiceValidationError(f"„{pfad}“ ist ein Systemordner von Gmail.")
            kat, unter = e.get("kat"), e.get("unter")
            if "kat" not in e:
                vorher = alt.get(pfad.casefold())
                kat, unter = (vorher.get("kat"), vorher.get("unter")) if vorher else kat_raten(pfad, ziel)
            if kat and kat not in KAT:
                kat, unter = None, None
            eintrag = {"pfad": pfad, "kat": kat, "unter": unter or None, "wahl": bool(e.get("wahl", True)),
                       "anzahl": int(e.get("anzahl") or (alt.get(pfad.casefold()) or {}).get("anzahl") or 0),
                       "grund": str(e.get("grund") or (alt.get(pfad.casefold()) or {}).get("grund") or ""),
                       "beispiele": list(e.get("beispiele") or (alt.get(pfad.casefold()) or {}).get("beispiele") or [])}
            aus.setdefault(pfad.casefold(), eintrag)
        # Oberordner ergänzen, damit der Baum vollständig ist
        for pfad in list(aus.values()):
            teile = pfad["pfad"].split("/")
            for i in range(1, len(teile)):
                p = "/".join(teile[:i])
                if p.casefold() not in aus:
                    kat, unter = kat_raten(p, ziel)
                    aus[p.casefold()] = {"pfad": p, "kat": kat, "unter": unter, "wahl": pfad["wahl"], "anzahl": 0,
                                         "grund": "", "beispiele": []}
                elif pfad["wahl"]:
                    aus[p.casefold()]["wahl"] = True
        liste = sorted(aus.values(), key=lambda e: [t.casefold() for t in e["pfad"].split("/")])
        if not any(e["kat"] == AUFFANG and e["wahl"] for e in liste):
            raise ServiceValidationError("Der Auffangordner (Drive „00 Eingang“, Gmail „Sonstiges“) muss dabei sein – "
                                         "dorthin kommt, was sich nicht einordnen lässt.")
        return liste

    async def async_vorschlag_setzen(self, ziel: str, ordner: list[Any]) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        liste = self._ordner_bereinigen(ziel, ordner)
        vorhanden = self._vorhandene_namen(ziel)
        for e in liste:
            e["vorhanden"] = e["pfad"].casefold() in vorhanden
        self.d["ziele"][ziel]["vorschlag"] = {"erstellt": _iso(), "ordner": liste, "von_hand": True}
        await self._bestand_neu(ziel)
        self._speichern()
        self._melden("daten")
        return {"ordner": len(liste)}

    def _vorhandene_namen(self, ziel: str) -> set[str]:
        if ziel == DRIVE and isinstance(self._baum.get(DRIVE), tuple):
            wurzel: Knoten = self._baum[DRIVE][0]
            return {k.pfad.casefold() for k in wurzel.alle_ordner()}
        if ziel == GMAIL and isinstance(self._baum.get(GMAIL), tuple):
            return {lab["name"].casefold() for lab in self._baum[GMAIL][0]}
        return set()

    async def async_anlegen(self, ziel: str, ordner: list[Any] | None = None) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        if ordner is not None:
            liste = self._ordner_bereinigen(ziel, ordner)
        else:
            liste = list(((self.d["ziele"][ziel].get("vorschlag") or {}).get("ordner")) or [])
            if not liste:
                raise ServiceValidationError("Es gibt noch keinen Vorschlag – zuerst „Struktur neu überlegen“.")
            liste = self._ordner_bereinigen(ziel, liste)
        self._starten(ziel, "anlegen", partial(self._anlegen, ziel, liste))
        return {"gestartet": True, "ordner": sum(1 for e in liste if e["wahl"])}

    @staticmethod
    def _zielpfad(ziel: str, roh: Any, quelle: str) -> str:
        """Selbst eingetragenes Ziel prüfen: bereinigter Pfad ohne System- und Duplikate-Ordner."""
        pfad = sauberer_pfad(str(roh or ""), ziel)
        if not pfad:
            raise ServiceValidationError(f"Für „{quelle}“ fehlt das Ziel.")
        if any(t.startswith(SYSTEM_PRAEFIXE) or t == QUARANTAENE for t in pfad.split("/")):
            raise ServiceValidationError(f"„{pfad}“: Namen mit #, @, . am Anfang oder „{QUARANTAENE}“ sind nicht "
                                         "erlaubt.")
        if ziel == GMAIL and pfad.upper().startswith(_GMAIL_SYSTEM):
            raise ServiceValidationError(f"„{pfad}“ ist ein Systemordner von Gmail.")
        return pfad

    @staticmethod
    def _quelle_pruefen(ziel: str, quelle: str) -> None:
        if any(t.startswith(SYSTEM_PRAEFIXE) or t == QUARANTAENE for t in quelle.split("/")):
            raise ServiceValidationError(f"„{quelle}“ ist ein System- oder Duplikate-Ordner.")
        if ziel == GMAIL and quelle.upper().startswith(_GMAIL_SYSTEM):
            raise ServiceValidationError(f"„{quelle}“ ist ein Systemordner von Gmail.")

    def _plan_verwerfen(self, ziel: str, modus: str) -> None:
        if (self.plaene.get(ziel) or {}).get("modus", "aufloesen") == modus:
            self.plaene.pop(ziel, None)
            self.d["ziele"][ziel]["vorschau"] = None

    async def async_auswahl_setzen(self, ziel: str, auswahl: list[dict[str, Any]]) -> dict[str, Any]:
        """Was aus „Vorhandenes auflösen“ wohin soll: art zusammen, unterordner, je_datei oder bleibt („so lassen“).
        Das Ziel darf ein Ordner der neuen Struktur oder ein anderer, auch neuer Ordner sein."""
        ziel = self._ziel(ziel)
        sauber: list[dict[str, Any]] = []
        gesehen: set[str] = set()
        for a in auswahl or []:
            quelle = str(a.get("quelle") or "").strip().strip("/")
            if not quelle or quelle.casefold() in gesehen:
                continue
            art = a.get("art") or "je_datei"
            if art not in ARTEN:
                raise ServiceValidationError(f"Unbekannte Art „{art}“ (zusammen, unterordner, je_datei, bleibt).")
            if art == "bleibt":
                ziel_pfad = None
            elif art == "je_datei":
                ziel_pfad = str(a.get("ziel") or "").strip().strip("/") or None
            else:
                ziel_pfad = self._zielpfad(ziel, a.get("ziel"), quelle)
                if quelle != "." and liegt_in(ziel_pfad, quelle):
                    raise ServiceValidationError(f"Das Ziel „{ziel_pfad}“ liegt in „{quelle}“ selbst.")
            gesehen.add(quelle.casefold())
            sauber.append({"quelle": quelle, "ziel": ziel_pfad, "art": art})
        self.d["ziele"][ziel]["auswahl"] = sauber
        self._plan_verwerfen(ziel, "aufloesen")
        self._speichern()
        self._melden("daten")
        return {"auswahl": len(_aktiv(sauber)), "bleibt": len(sauber) - len(_aktiv(sauber))}

    async def async_umbau_setzen(self, ziel: str, auftraege: list[dict[str, Any]]) -> dict[str, Any]:
        """Aufträge für „Umbenennen oder verschieben“: {quelle, ziel} mit ``ziel`` = neuer vollständiger Pfad.
        Gibt es das Ziel noch nicht, wird umbenannt bzw. verschoben, sonst zusammengeführt."""
        ziel = self._ziel(ziel)
        sauber: list[dict[str, Any]] = []
        gesehen: set[str] = set()
        for a in auftraege or []:
            quelle = str(a.get("quelle") or "").strip().strip("/")
            if not quelle or quelle == "." or quelle.casefold() in gesehen:
                continue
            self._quelle_pruefen(ziel, quelle)
            neu = self._zielpfad(ziel, a.get("ziel"), quelle)
            if neu == quelle:
                continue
            if neu.casefold() != quelle.casefold() and liegt_in(neu, quelle):
                raise ServiceValidationError(f"„{neu}“ liegt in „{quelle}“ selbst.")
            gesehen.add(quelle.casefold())
            sauber.append({"quelle": quelle, "ziel": neu})
        self.d["ziele"][ziel]["umbau"] = sauber
        self._plan_verwerfen(ziel, "umbau")
        self._speichern()
        self._melden("daten")
        return {"auftraege": len(sauber)}

    async def async_vorschau(self, ziel: str, modus: str = "aufloesen") -> dict[str, Any]:
        ziel = self._ziel(ziel)
        if modus not in MODI:
            raise ServiceValidationError(f"Unbekannter Modus „{modus}“ (aufloesen oder umbau).")
        zd = self.d["ziele"][ziel]
        if modus == "umbau":
            if not zd.get("umbau"):
                raise ServiceValidationError("Es ist nichts zum Umbenennen oder Verschieben eingetragen.")
        else:
            if not _aktiv(zd["auswahl"]):
                raise ServiceValidationError("Es ist nichts zum Auflösen ausgewählt.")
            if not (zd.get("struktur") or {}).get("ordner"):
                raise ServiceValidationError("Bitte zuerst die neue Struktur anlegen (OK).")
        self._starten(ziel, "vorschau", partial(self._vorschau, ziel, modus))
        return {"gestartet": True, "modus": modus}

    async def async_aufloesen(self, ziel: str) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        if not self._vorschau_gueltig(ziel, "aufloesen"):
            raise ServiceValidationError("Bitte zuerst die Vorschau berechnen – sie gilt eine Stunde und nur für die "
                                         "Auswahl, für die sie berechnet wurde.")
        self._starten(ziel, "aufloesen", partial(self._ausfuehren, ziel, "aufloesen"))
        return {"gestartet": True}

    async def async_umbauen(self, ziel: str) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        if not self._vorschau_gueltig(ziel, "umbau"):
            raise ServiceValidationError("Bitte zuerst die Vorschau zum Umbenennen/Verschieben berechnen – sie gilt "
                                         "eine Stunde und nur für die Aufträge, für die sie berechnet wurde.")
        self._starten(ziel, "umbau", partial(self._ausfuehren, ziel, "umbau"))
        return {"gestartet": True}

    async def async_rueckgaengig(self, lauf_id: str) -> dict[str, Any]:
        lauf = self._lauf(lauf_id)
        if lauf.get("rueckgaengig") != "moeglich":
            raise ServiceValidationError("Dieser Lauf lässt sich nicht (mehr) rückgängig machen.")
        self._starten(lauf["ziel"], "rueckgaengig", partial(self._rueckgaengig, lauf))
        return {"gestartet": True, "ziel": lauf["ziel"]}

    async def async_duplikate_loeschen(self, lauf_id: str) -> dict[str, Any]:
        lauf = self._lauf(lauf_id)
        if lauf.get("ziel") != DRIVE or not lauf.get("quarantaene") or lauf.get("duplikate_geloescht"):
            raise ServiceValidationError("Zu diesem Lauf gibt es keinen Duplikate-Ordner (mehr).")
        if not (lauf.get("zahlen") or {}).get("duplikate"):
            raise ServiceValidationError("In diesem Lauf wurden keine Duplikate aussortiert.")
        self._starten(DRIVE, "duplikate_loeschen", partial(self._duplikate_loeschen, lauf))
        return {"gestartet": True}

    # ------------------------------------------------------------------ Einlesen und Vorschlag

    async def _ueberlegen(self, ziel: str, mit_vorschlag: bool) -> None:
        if mit_vorschlag:
            self._lauf_beginnen(ziel, "ueberlegen")
        if ziel == DRIVE:
            wurzel, ein = await self._drive_einlesen()
            if mit_vorschlag:
                self._fortschritt(ziel, "Struktur überlegen")
                vorschlag = await self._x(drive_vorschlag, wurzel, ein, bool(self.opt.get(CONF_NUMMERN, True)))
            ordner_n = sum(1 for _ in wurzel.alle_ordner())
            menge = (f"{_mz(ordner_n, 'Ordner', 'Ordner')} und {_mz(wurzel.anzahl_dateien(), 'Datei', 'Dateien')} "
                     "eingelesen")
        else:
            labels, stichprobe = await self._gmail_einlesen(mit_stichprobe=mit_vorschlag)
            if mit_vorschlag:
                self._fortschritt(ziel, "Struktur überlegen")
                vorschlag = await self._x(gmail_vorschlag, labels, stichprobe,
                                          bool(self.opt.get(CONF_NUMMERN_GMAIL, False)))
            menge = (f"{_mz(len(labels), 'Label', 'Labels')} und {_mz(len(stichprobe), 'Mail', 'Mails')} "
                     "(Stichprobe) eingelesen")
        if mit_vorschlag:
            self.d["ziele"][ziel]["vorschlag"] = {"erstellt": _iso(), "ordner": vorschlag}
        await self._bestand_neu(ziel)
        if mit_vorschlag:
            neu = sum(1 for e in vorschlag if not e.get("vorhanden"))
            eins, viele = ("Ordner", "Ordner") if ziel == DRIVE else ("Label", "Labels")
            await self._lauf_beenden(ziel, f"{_mz(len(vorschlag), eins, viele)} vorgeschlagen ({neu} neu) · {menge}",
                                     {"vorgeschlagen": len(vorschlag), "neu": neu})

    async def _drive_einlesen(self) -> tuple[Knoten, dict[str, Any]]:
        dav = self._webdav()
        self._fortschritt(DRIVE, "Ordner einlesen")
        wurzel = await dav.scannen(fortschritt=lambda f, g: self._fortschritt(DRIVE, "Ordner einlesen", f, g),
                                   pruefen=partial(self._pruefen, DRIVE))
        self._pruefen(DRIVE)
        self._fortschritt(DRIVE, "Dateien einordnen")
        ein = await self._x(dateien_einordnen, wurzel)
        self._baum[DRIVE] = (wurzel, ein)
        return wurzel, ein

    async def _gmail_einlesen(self, mit_stichprobe: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        konto = self._gmail()
        self._fortschritt(GMAIL, "Mit Gmail verbinden")
        await self._x(konto.verbinden)
        try:
            labels = (await self._x(konto.labels))[:MAX_LABELS]
            for i, lab in enumerate(labels):
                self._pruefen(GMAIL)
                lab["anzahl"] = await self._x(konto.anzahl, lab["name"])
                self._fortschritt(GMAIL, "Labels zählen", i + 1, len(labels))
            stichprobe: list[dict[str, Any]] = []
            if mit_stichprobe:
                alle = await self._x(konto.alle_nachrichten)
                stichprobe = await self._x(partial(konto.kopfdaten, roh=alle,
                                                   letzte=int(self.opt.get(CONF_STICHPROBE) or 3000),
                                                   fortschritt=self._aus_thread(GMAIL, "Mails ansehen (Stichprobe)")))
            proben: dict[str, list[dict[str, Any]]] = {}
            gefuellt = [lab for lab in labels if lab.get("anzahl")]
            for i, lab in enumerate(gefuellt):
                self._pruefen(GMAIL)
                mails = await self._x(partial(konto.kopfdaten, roh=lab["roh"], letzte=LABEL_STICHPROBE))
                proben[lab["name"]] = [{"von": m["von"], "betreff": m["betreff"], "abmelde": m["abmelde"]}
                                       for m in mails]
                self._fortschritt(GMAIL, "Labels ansehen", i + 1, len(gefuellt))
        finally:
            await self._x(konto.trennen)
        labels = [{"name": lab["name"], "anzahl": lab.get("anzahl", 0)} for lab in labels]
        self._baum[GMAIL] = (labels, proben)
        return labels, [{"von": m["von"], "betreff": m["betreff"], "abmelde": m["abmelde"]} for m in stichprobe]

    def _genutzt(self) -> dict[str, list[str]]:
        """Pfade im Drive-Ordner, die andere Integrationen in ihren Einstellungen nennen."""
        wurzel = "/" + str(self.opt.get(CONF_DRIVE_ORDNER) or "").strip("/")
        aus: dict[str, set[str]] = defaultdict(set)
        for e in self.hass.config_entries.async_entries():
            if e.domain == DOMAIN:
                continue
            for wert in _texte(dict(e.data or {})) + _texte(dict(e.options or {})):
                for zeile in str(wert).replace(",", "\n").splitlines():
                    i = zeile.find(wurzel + "/")
                    if i >= 0:
                        rel = zeile[i + len(wurzel) + 1:].strip().strip("/")
                        if rel:
                            aus[rel].add(str(e.title or e.domain))
        return {k: sorted(v) for k, v in aus.items()}

    async def _bestand_neu(self, ziel: str) -> None:
        ref = self._referenz(ziel)
        baum = self._baum.get(ziel)
        if not isinstance(baum, tuple):
            return
        if ziel == DRIVE:
            wurzel, ein = baum
            liste = await self._x(drive_bestand, wurzel, ein, ref, self._genutzt())
            alle = await self._x(drive_alle, wurzel, ref)
            self.bestand[DRIVE] = {"stand": _iso(), "ordner": liste, "alle": alle, "dateien": wurzel.anzahl_dateien(),
                                   "ordner_gesamt": sum(1 for _ in wurzel.alle_ordner())}
        else:
            labels, proben = baum
            liste = await self._x(gmail_bestand, labels, proben, ref)
            alle = await self._x(gmail_alle, labels, ref)
            self.bestand[GMAIL] = {"stand": _iso(), "ordner": liste, "alle": alle,
                                   "dateien": sum(lab["anzahl"] for lab in labels), "ordner_gesamt": len(labels)}
        await self._bestand_store(ziel).async_save(self.bestand[ziel])  # type: ignore[arg-type]
        # Auswahl und Aufträge aufräumen: was es nicht mehr gibt, fällt heraus
        pfade = {o["pfad"].casefold() for o in self.bestand[ziel]["ordner"]}  # type: ignore[index]
        alle_pfade = {o["pfad"] for o in self.bestand[ziel]["alle"]}  # type: ignore[index]
        zd = self.d["ziele"][ziel]
        zd["auswahl"] = [a for a in zd["auswahl"] if a["quelle"].casefold() in pfade]
        zd["umbau"] = [a for a in zd.get("umbau") or [] if a["quelle"] in alle_pfade]
        self._melden("daten")

    # ------------------------------------------------------------------ Anlegen

    async def _anlegen(self, ziel: str, liste: list[dict[str, Any]]) -> None:
        lauf = self._lauf_beginnen(ziel, "anlegen")
        protokoll = self._protokoll[ziel]
        pfade = [e["pfad"] for e in sorted(liste, key=lambda e: tiefe(e["pfad"])) if e["wahl"]]
        lauf["struktur_vorher"] = self.d["ziele"][ziel].get("struktur")
        if ziel == DRIVE:
            dav = self._webdav()
            for i, p in enumerate(pfade):
                self._pruefen(ziel)
                eintrag: dict[str, Any] = {"op": "ordner", "pfad": p, "ok": False}
                try:
                    eintrag["neu"] = await dav.ordner_anlegen(p)
                    eintrag["ok"] = True
                except ZugangFehler:
                    raise
                except WebDavFehler as err:
                    eintrag["fehler"] = str(err)
                protokoll.append(eintrag)
                self._fortschritt(ziel, "Ordner anlegen", i + 1, len(pfade))
            if isinstance(self._baum.get(DRIVE), tuple):
                wurzel = self._baum[DRIVE][0]
                for e in protokoll:
                    if e["ok"]:
                        wurzel.ordner_anlegen(e["pfad"])
        else:
            konto = self._gmail()
            await self._x(konto.verbinden)
            try:
                for i, p in enumerate(pfade):
                    self._pruefen(ziel)
                    eintrag = {"op": "label", "label": p, "ok": False}
                    try:
                        eintrag["neu"] = await self._x(konto.label_anlegen, p)
                        eintrag["ok"] = True
                    except GmailFehler as err:
                        eintrag["fehler"] = str(err)
                    protokoll.append(eintrag)
                    self._fortschritt(ziel, "Labels anlegen", i + 1, len(pfade))
            finally:
                await self._x(konto.trennen)
            if isinstance(self._baum.get(GMAIL), tuple):
                labels = self._baum[GMAIL][0]
                namen = {lab["name"].casefold() for lab in labels}
                for e in protokoll:
                    if e["ok"] and e["label"].casefold() not in namen:
                        labels.append({"name": e["label"], "anzahl": 0})
        ok = [e for e in protokoll if e["ok"]]
        if ok:
            angelegt = {(e.get("pfad") or e.get("label") or "").casefold() for e in ok}
            self.d["ziele"][ziel]["struktur"] = {"angelegt": _iso(),
                                                 "ordner": [e for e in liste if e["wahl"]
                                                            and e["pfad"].casefold() in angelegt]}
            vorschlag = self.d["ziele"][ziel].get("vorschlag") or {}
            self.d["ziele"][ziel]["vorschlag"] = {**vorschlag, "ordner": liste, "angenommen": _iso()}
        neu = sum(1 for e in ok if e.get("neu"))
        await self._bestand_neu(ziel)
        eins, viele = ("Ordner", "Ordner") if ziel == DRIVE else ("Label", "Labels")
        text = f"{_mz(neu, eins, viele)} angelegt" + (f", {len(ok) - neu} gab es schon" if len(ok) > neu else "")
        await self._lauf_beenden(ziel, text,
                                 {"angelegt": neu, "vorhanden": len(ok) - neu}, rueckgaengig=True)

    # ------------------------------------------------------------------ Vorschau

    async def _vorschau(self, ziel: str, modus: str = "aufloesen") -> None:
        zd = self.d["ziele"][ziel]
        liste = self._liste_fuer(ziel, modus)
        struktur = list((zd.get("struktur") or {}).get("ordner") or [])
        zeit = _jetzt()
        if modus == "umbau":
            if ziel == DRIVE:
                plan = await self._drive_umbau_vorschau(liste, zeit)
            else:
                plan = await self._gmail_umbau_vorschau(liste)
        elif ziel == DRIVE:
            plan = await self._drive_vorschau(liste, struktur, zeit)
        else:
            plan = await self._gmail_vorschau(liste, struktur)
        plan["erstellt"] = _iso(zeit)
        plan["modus"] = modus
        plan["auswahl_hash"] = _auswahl_hash(liste)
        await self._bestand_neu(ziel)
        # das Einlesen kann Auswahl oder Aufträge kürzen (Ordner weg) – dann gilt der Plan für die gekürzte Liste
        if _auswahl_hash(self._liste_fuer(ziel, modus)) != plan["auswahl_hash"]:
            plan["hinweise"].insert(0, "Ein Teil der Auswahl gibt es nicht mehr – bitte die Vorschau prüfen.")
            plan["auswahl_hash"] = _auswahl_hash(self._liste_fuer(ziel, modus))
        self.plaene[ziel] = plan
        zd["vorschau"] = self._plan_kurz(plan)

    @staticmethod
    def _plan_kurz(plan: dict[str, Any]) -> dict[str, Any]:
        def kappen(liste: list[Any]) -> list[Any]:
            return list(liste[:ANZEIGE_MAX])
        return {
            "erstellt": plan.get("erstellt"), "modus": plan.get("modus") or "aufloesen", "zahlen": plan["zahlen"],
            "hinweise": plan["hinweise"],
            "quellen": [{**q, "ziele": q["ziele"][:12]} for q in plan["quellen"]],
            "ziele": kappen(plan["ziele"]), "duplikate": kappen(plan["duplikate"]),
            "umbenannt": kappen(plan["umbenannt"]), "quarantaene": plan.get("quarantaene"),
            "geprueft": plan.get("geprueft", 0),
            "gueltig_bis": (dt_util.parse_datetime(plan["erstellt"]) + timedelta(minutes=VORSCHAU_GUELTIG_MIN)
                            ).isoformat(timespec="seconds") if plan.get("erstellt") else None,
        }

    async def _pruefsummen(self, kandidaten: list[str], quellen: dict[str, Any], ziele: dict[str, Any]
                           ) -> tuple[dict[str, str], list[str]]:
        dav = self._webdav()
        pruefsummen: dict[str, str] = {}
        hinweise: list[str] = []
        for i, pfad in enumerate(kandidaten):
            self._pruefen(DRIVE)
            d = quellen.get(pfad) or ziele.get(pfad)
            try:
                pruefsummen[pfad] = await dav.pruefsumme(pfad, d.groesse if d else 0)
            except ZugangFehler:
                raise
            except WebDavFehler as err:
                hinweise.append(f"„{pfad}“ nicht geprüft: {err}")
            self._fortschritt(DRIVE, "Duplikate prüfen", i + 1, len(kandidaten))
        return pruefsummen, hinweise

    def _genutzt_hinweise(self, plan: dict[str, Any], quellen: list[str]) -> None:
        genutzt = self._genutzt()
        for quelle in quellen:
            nutzer = sorted({n for p, ns in genutzt.items() for n in ns
                             if liegt_in(p, quelle) or (quelle != "." and liegt_in(quelle, p))})
            if nutzer:
                plan["hinweise"].insert(0, f"Achtung: „{quelle}“ wird von {', '.join(nutzer)} genutzt – dort "
                                           "danach den neuen Ordner eintragen.")

    async def _drive_vorschau(self, auswahl: list[dict[str, Any]], struktur: list[dict[str, Any]],
                              zeit: datetime) -> dict[str, Any]:
        wurzel, ein = await self._drive_einlesen()
        quellen = plan_drive.quellen_dateien(wurzel, auswahl)
        ziele = plan_drive.ziel_dateien(wurzel, struktur, plan_drive.eigene_ziele(auswahl))
        kandidaten = plan_drive.pruefkandidaten(quellen, ziele)
        pruefsummen, hinweise = await self._pruefsummen(kandidaten, quellen, ziele)
        self._fortschritt(DRIVE, "Plan berechnen")
        plan = await self._x(plan_drive.planen, wurzel, struktur, ein, auswahl, pruefsummen,
                             zeit.strftime("%Y-%m-%d %H%M"))
        plan["hinweise"] = hinweise[:20] + plan["hinweise"]
        plan["geprueft"] = len(pruefsummen)
        self._genutzt_hinweise(plan, [a["quelle"] for a in _aktiv(auswahl)])
        return plan

    async def _drive_umbau_vorschau(self, auftraege: list[dict[str, Any]], zeit: datetime) -> dict[str, Any]:
        wurzel, _ein = await self._drive_einlesen()
        quellen, ziele = plan_drive.umbau_dateien(wurzel, auftraege)
        kandidaten = plan_drive.pruefkandidaten(quellen, {p: d for p, d in ziele.items() if p not in quellen})
        pruefsummen, hinweise = await self._pruefsummen(kandidaten, quellen, ziele)
        self._fortschritt(DRIVE, "Plan berechnen")
        plan = await self._x(plan_drive.umbau_planen, wurzel, auftraege, pruefsummen, zeit.strftime("%Y-%m-%d %H%M"))
        plan["hinweise"] = hinweise[:20] + plan["hinweise"]
        plan["geprueft"] = len(pruefsummen)
        self._genutzt_hinweise(plan, [a["quelle"] for a in auftraege])
        return plan

    async def _gmail_vorschau(self, auswahl: list[dict[str, Any]], struktur: list[dict[str, Any]]) -> dict[str, Any]:
        konto = self._gmail()
        self._fortschritt(GMAIL, "Mit Gmail verbinden")
        await self._x(konto.verbinden)
        aktiv = _aktiv(auswahl)
        try:
            labels = await self._x(konto.labels)
            namen = {lab["name"] for lab in labels}
            mails: dict[str, list[dict[str, Any]]] = {}
            for i, a in enumerate(aktiv):
                self._pruefen(GMAIL)
                if a["quelle"] in namen:
                    mails[a["quelle"]] = await self._x(partial(
                        konto.kopfdaten, name=a["quelle"],
                        fortschritt=self._aus_thread(GMAIL, f"Label „{a['quelle']}“ lesen ({i + 1}/{len(aktiv)})")))
            ziel_mails: dict[str, list[dict[str, Any]]] = {}
            ziel_namen = sorted({e["pfad"] for e in struktur if e["pfad"] in namen}
                                | {t for t in plan_mail.eigene_ziele(aktiv) if t in namen})
            for i, t in enumerate(ziel_namen):
                self._pruefen(GMAIL)
                ziel_mails[t] = await self._x(partial(konto.kopfdaten, name=t, felder="MESSAGE-ID"))
                self._fortschritt(GMAIL, "Neue Labels lesen (für Duplikate)", i + 1, len(ziel_namen))
        finally:
            await self._x(konto.trennen)
        self._fortschritt(GMAIL, "Plan berechnen")
        return await self._x(plan_mail.planen, auswahl, mails, ziel_mails, namen, struktur)

    async def _gmail_umbau_vorschau(self, auftraege: list[dict[str, Any]]) -> dict[str, Any]:
        konto = self._gmail()
        self._fortschritt(GMAIL, "Mit Gmail verbinden")
        await self._x(konto.verbinden)
        try:
            labels = await self._x(konto.labels)
            namen = {lab["name"] for lab in labels}
            quellen, ziele = plan_mail.umbau_bedarf(auftraege, namen)
            mails: dict[str, list[dict[str, Any]]] = {}
            for i, n in enumerate(sorted(quellen & namen)):
                self._pruefen(GMAIL)
                mails[n] = await self._x(partial(konto.kopfdaten, name=n))
                self._fortschritt(GMAIL, "Labels zum Zusammenführen lesen", i + 1, len(quellen))
            ziel_mails: dict[str, list[dict[str, Any]]] = {}
            for i, n in enumerate(sorted(ziele & namen)):
                self._pruefen(GMAIL)
                ziel_mails[n] = await self._x(partial(konto.kopfdaten, name=n, felder="MESSAGE-ID"))
                self._fortschritt(GMAIL, "Ziel-Labels lesen (für Duplikate)", i + 1, len(ziele))
        finally:
            await self._x(konto.trennen)
        self._fortschritt(GMAIL, "Plan berechnen")
        return await self._x(plan_mail.umbau_planen, auftraege, namen, mails, ziel_mails)

    # ------------------------------------------------------------------ Ausführen

    async def _ausfuehren(self, ziel: str, art: str) -> None:
        """Vorschau ausführen – „aufloesen“ (Vorhandenes auflösen) oder „umbau“ (umbenennen/verschieben)."""
        plan = self.plaene.pop(ziel)
        lauf = self._lauf_beginnen(ziel, art)
        lauf["auswahl"] = [{"quelle": q["quelle"], "ziel": q["ziel"], "art": q["art"]} for q in plan["quellen"]]
        if ziel == DRIVE:
            lauf["quarantaene"] = plan.get("quarantaene")
            protokoll = await self._drive_ausfuehren(plan["ops"], lauf)
        else:
            protokoll = await self._gmail_ausfuehren(plan["ops"], lauf)
        zd = self.d["ziele"][ziel]
        zd["vorschau"] = None
        if art == "aufloesen":
            erledigt = {e.get("pfad") or e.get("label") for e in protokoll
                        if e["op"] in ("aufraeumen", "label_loeschen") and e.get("geloescht")}
            zd["auswahl"] = [a for a in zd["auswahl"] if a["quelle"] not in erledigt]
        zahlen = self._zahlen(ziel, protokoll)
        if art == "umbau":
            # was wirklich geschehen ist (ein abgebrochener Lauf schafft nicht alles)
            quellen = {q["quelle"] for q in plan["quellen"]}
            ok = [e for e in protokoll if e.get("ok")]
            zahlen["auftraege"] = sum(1 for e in ok if e.get("von") in quellen
                                      and (e["op"] == "umbenennen" or (e["op"] == "verschieben" and e.get("ordner"))))
            zahlen["zusammengefuehrt"] = sum(1 for e in ok if e["op"] in ("aufraeumen", "label_loeschen")
                                             and e.get("geloescht") and (e.get("pfad") or e.get("label")) in quellen)
        lauf["zahlen"] = zahlen
        await self._nachher_einlesen(ziel)
        await self._lauf_beenden(ziel, self._text(ziel, zahlen, art), zahlen, rueckgaengig=True)

    @staticmethod
    def _zahlen(ziel: str, protokoll: list[dict[str, Any]]) -> dict[str, Any]:
        ok = [e for e in protokoll if e.get("ok")]
        if ziel == DRIVE:
            return {
                "dateien": sum(int(e.get("dateien") or 0) for e in ok if e["op"] == "verschieben"),
                "ordner_ganz": sum(1 for e in ok if e["op"] == "verschieben" and e.get("ordner")),
                "duplikate": sum(1 for e in ok if e["op"] == "duplikat"),
                "duplikat_bytes": sum(int(e.get("bytes") or 0) for e in ok if e["op"] == "duplikat"),
                "neue_ordner": sum(1 for e in ok if e["op"] == "ordner" and e.get("neu")
                                   and not liegt_in(e["pfad"], QUARANTAENE)),
                "aufgeloest": sum(1 for e in ok if e["op"] == "aufraeumen" and e.get("geloescht")),
                "umbenannt": sum(1 for e in ok if e.get("umbenannt")),
                "zurueck": sum(int(e.get("dateien") or 1) for e in ok if e["op"] == "zurueck"),
                "fehler": sum(1 for e in protokoll if e.get("fehler")),
            }
        return {
            "dateien": sum(len(e.get("msgids") or []) for e in ok if e["op"] == "verschieben"),
            "umbenannt": sum(1 for e in ok if e["op"] == "umbenennen"),
            "duplikate": sum(len(e.get("msgids") or []) for e in ok if e["op"] == "papierkorb"),
            "neue_ordner": sum(1 for e in ok if e["op"] == "label" and e.get("neu")),
            "aufgeloest": sum(1 for e in ok if e["op"] == "label_loeschen" and e.get("geloescht")),
            "zurueck": sum(len(e.get("msgids") or []) for e in ok if e["op"] == "zurueck_aus_papierkorb"),
            "fehlend": sum(int(e.get("fehlend") or 0) for e in ok),
            "fehler": sum(1 for e in protokoll if e.get("fehler")),
        }

    @staticmethod
    def _text(ziel: str, z: dict[str, Any], art: str = "aufloesen") -> str:
        if art == "umbau":
            eins, viele = ("Ordner", "Ordner") if ziel == DRIVE else ("Label", "Labels")
            teile = []
            if z.get("auftraege"):
                teile.append(f"{_mz(z['auftraege'], eins, viele)} umbenannt bzw. verschoben")
            if z.get("zusammengefuehrt"):
                teile.append(f"{_mz(z['zusammengefuehrt'], eins, viele)} zusammengeführt")
            if z.get("dateien"):
                teile.append(_mz(z["dateien"], "Datei", "Dateien") if ziel == DRIVE
                             else f"{_mz(z['dateien'], 'Mail', 'Mails')} verschoben")
            if z.get("duplikate"):
                teile.append(f"{_mz(z['duplikate'], 'Duplikat', 'Duplikate')} aussortiert" if ziel == DRIVE
                             else f"{_mz(z['duplikate'], 'doppelte Mail', 'doppelte Mails')} im Papierkorb")
            if z.get("fehler"):
                teile.append(f"{z['fehler']} Fehler")
            return " · ".join(teile) or "nichts zu tun"
        if ziel == DRIVE:
            teile = [f"{_mz(z['aufgeloest'], 'Ordner', 'Ordner')} aufgelöst",
                     f"{_mz(z['dateien'], 'Datei', 'Dateien')} verschoben"]
            if z.get("duplikate"):
                teile.append(f"{_mz(z['duplikate'], 'Duplikat', 'Duplikate')} aussortiert")
            if z.get("umbenannt"):
                teile.append(f"{z['umbenannt']} umbenannt")
        else:
            teile = [f"{_mz(z['aufgeloest'], 'Label', 'Labels')} aufgelöst",
                     f"{_mz(z['dateien'], 'Mail', 'Mails')} verschoben"]
            if z.get("duplikate"):
                teile.append(f"{_mz(z['duplikate'], 'doppelte Mail', 'doppelte Mails')} im Papierkorb")
        if z.get("fehler"):
            teile.append(f"{z['fehler']} Fehler")
        return " · ".join(teile)

    async def _nachher_einlesen(self, ziel: str) -> None:
        self._abbruch[ziel] = False
        try:
            if ziel == DRIVE:
                await self._drive_einlesen()
            else:
                await self._gmail_einlesen(mit_stichprobe=False)
            await self._bestand_neu(ziel)
        except (WebDavFehler, GmailFehler) as err:
            _LOGGER.warning("%s: Neu einlesen nach dem Lauf fehlgeschlagen: %s", NAME, err)

    async def _drive_ausfuehren(self, ops: list[dict[str, Any]], lauf: dict[str, Any]) -> list[dict[str, Any]]:
        dav = self._webdav()
        protokoll = self._protokoll[DRIVE]
        for i, op in enumerate(ops):
            if self._abbruch.get(DRIVE):
                lauf["status"] = "abgebrochen"
                break
            e: dict[str, Any] = {**op, "ok": False}
            try:
                if op["op"] == "ordner":
                    e["neu"] = await dav.ordner_anlegen(op["pfad"])
                    e["ok"] = True
                elif op["op"] in ("verschieben", "duplikat", "zurueck"):
                    nach = op["nach"]
                    ordner = bool(op.get("ordner"))
                    try:
                        await dav.verschieben(op["von"], nach, ordner)
                    except GibtEsSchon:
                        if ordner:
                            raise
                        nach = verbinden(eltern_pfad(nach), await dav.freier_name(eltern_pfad(nach), blatt(nach)))
                        await dav.verschieben(op["von"], nach, ordner)
                        e["umbenannt"] = True
                    e["nach"] = nach
                    e["ok"] = True
                elif op["op"] == "aufraeumen":
                    e["geloescht"], grund = await dav.leer_loeschen(op["pfad"])
                    if grund:
                        e["hinweis"] = grund
                    e["ok"] = True
            except ZugangFehler:
                raise
            except FehltWebDav as err:
                e["fehler"] = f"Quelle fehlt: {err}"
            except GibtEsSchon as err:
                e["fehler"] = f"Am Ziel gibt es schon einen Ordner mit diesem Namen ({err})"
            except WebDavFehler as err:
                e["fehler"] = str(err)
            protokoll.append(e)
            self._fortschritt(DRIVE, _schritt_text(op), i + 1, len(ops))
            if (i + 1) % 50 == 0:
                await self._protokoll_sichern(lauf, protokoll)
        return protokoll

    async def _gmail_ausfuehren(self, ops: list[dict[str, Any]], lauf: dict[str, Any]) -> list[dict[str, Any]]:
        konto = self._gmail()
        protokoll = self._protokoll[GMAIL]
        await self._x(konto.verbinden)
        try:
            for i, op in enumerate(ops):
                if self._abbruch.get(GMAIL):
                    lauf["status"] = "abgebrochen"
                    break
                e: dict[str, Any] = {**op, "ok": False}
                for versuch in (1, 2):
                    try:
                        await self._gmail_schritt(konto, op, e)
                        break
                    except GmailFehler as err:
                        e["fehler"] = str(err)
                        break
                    except (OSError, EOFError) as err:  # Verbindung weg: einmal neu verbinden
                        if versuch == 2:
                            e["fehler"] = f"Verbindung zu Gmail verloren: {err}"
                            break
                        await self._x(konto.trennen)
                        await self._x(konto.verbinden)
                    except Exception as err:  # imaplib.IMAP4.abort u. a.
                        if versuch == 2 or "abort" not in type(err).__name__.lower():
                            e["fehler"] = f"{type(err).__name__}: {err}"
                            break
                        await self._x(konto.trennen)
                        await self._x(konto.verbinden)
                protokoll.append(e)
                self._fortschritt(GMAIL, _schritt_text(op), i + 1, len(ops))
                if (i + 1) % 20 == 0:
                    await self._protokoll_sichern(lauf, protokoll)
        finally:
            await self._x(konto.trennen)
        return protokoll

    async def _gmail_schritt(self, konto: GmailKonto, op: dict[str, Any], e: dict[str, Any]) -> None:
        art = op["op"]
        if art == "label":
            e["neu"] = await self._x(konto.label_anlegen, op["label"])
        elif art == "verschieben":
            e["msgids"], e["fehlend"] = await self._x(konto.verschieben, op["von"], op["nach"], op["msgids"])
        elif art == "papierkorb":
            e["msgids"], e["fehlend"] = await self._x(konto.in_papierkorb, op["label"], op["msgids"])
        elif art == "zurueck_aus_papierkorb":
            e["msgids"], e["fehlend"] = await self._x(konto.aus_papierkorb, op["nach"], op["msgids"])
        elif art == "label_loeschen":
            e["geloescht"], grund = await self._x(konto.label_loeschen, op["label"])
            if grund:
                e["hinweis"] = grund
        elif art == "umbenennen":
            await self._x(konto.label_umbenennen, op["von"], op["nach"])
        e.pop("fehler", None)
        e["ok"] = True

    # ------------------------------------------------------------------ Rückgängig und Duplikate löschen

    async def _rueckgaengig(self, alt: dict[str, Any]) -> None:
        ziel = alt["ziel"]
        gespeichert = await self._protokoll_store(alt["id"]).async_load() or {}
        protokoll = list(gespeichert.get("eintraege") or [])
        if alt.get("duplikate_geloescht"):
            protokoll = [e for e in protokoll if e["op"] != "duplikat"]
        lauf = self._lauf_beginnen(ziel, "rueckgaengig")
        lauf["von_lauf"] = alt["id"]
        if ziel == DRIVE:
            ops = plan_drive.umkehren(protokoll)
            ergebnis = await self._drive_ausfuehren(ops, lauf)
        else:
            ops = plan_mail.umkehren(protokoll)
            ergebnis = await self._gmail_ausfuehren(ops, lauf)
        if lauf.get("status") != "abgebrochen":
            alt["rueckgaengig"] = "erledigt"
            alt["rueckgaengig_lauf"] = lauf["id"]
            if alt["art"] == "anlegen":
                self.d["ziele"][ziel]["struktur"] = alt.get("struktur_vorher")
        zahlen = self._zahlen(ziel, ergebnis)
        await self._nachher_einlesen(ziel)
        fehler = zahlen.get("fehler") or 0
        if ziel == DRIVE:
            text = f"„{alt['titel']}“ vom {_kurzzeit(alt['start'])} zurückgedreht · {zahlen['zurueck']} zurück"
        else:
            text = (f"„{alt['titel']}“ vom {_kurzzeit(alt['start'])} zurückgedreht · "
                    f"{zahlen['dateien'] + zahlen['zurueck']} Mails zurück")
        if fehler:
            text += f" · {fehler} Fehler"
        await self._lauf_beenden(ziel, text, zahlen)

    async def _duplikate_loeschen(self, alt: dict[str, Any]) -> None:
        lauf = self._lauf_beginnen(DRIVE, "duplikate_loeschen")
        lauf["von_lauf"] = alt["id"]
        dav = self._webdav()
        ordner = alt["quarantaene"]
        eintrag: dict[str, Any] = {"op": "loeschen", "pfad": ordner, "ok": False}
        self._fortschritt(DRIVE, f"„{ordner}“ löschen")
        try:
            await dav.loeschen(ordner)
            eintrag["ok"] = True
            alt["duplikate_geloescht"] = True
            # leeren Duplikate-Hauptordner mit wegräumen
            await dav.leer_loeschen(eltern_pfad(ordner))
        except WebDavFehler as err:
            eintrag["fehler"] = str(err)
        self._protokoll[DRIVE].append(eintrag)
        z = alt.get("zahlen") or {}
        mb = (z.get("duplikat_bytes") or 0) / 1024 / 1024
        await self._lauf_beenden(DRIVE, f"„{ordner}“ gelöscht – {z.get('duplikate', 0)} Duplikate, {mb:.1f} MB"
                                 if eintrag["ok"] else f"Löschen fehlgeschlagen: {eintrag.get('fehler')}",
                                 {"duplikate": z.get("duplikate", 0)})


def _mz(n: int, eins: str, viele: str) -> str:
    return f"{n} {eins if n == 1 else viele}"


def _kurzzeit(iso: str) -> str:
    zeit = dt_util.parse_datetime(iso or "")
    return dt_util.as_local(zeit).strftime("%d.%m.%Y %H:%M") if zeit else iso


def _schritt_text(op: dict[str, Any]) -> str:
    art = op["op"]
    if art in ("ordner",):
        return f"Ordner anlegen: {op['pfad']}"
    if art == "label":
        return f"Label anlegen: {op['label']}"
    if art in ("verschieben", "zurueck"):
        return f"Verschieben: {blatt(op['von'])}"
    if art == "duplikat":
        return f"Duplikat aussortieren: {blatt(op['von'])}"
    if art == "aufraeumen":
        return f"Aufräumen: {op['pfad']}"
    if art == "papierkorb":
        return f"Doppelte Mails in den Papierkorb ({len(op.get('msgids') or [])})"
    if art == "zurueck_aus_papierkorb":
        return f"Mails aus dem Papierkorb zurück ({len(op.get('msgids') or [])})"
    if art == "label_loeschen":
        return f"Label löschen: {op['label']}"
    if art == "umbenennen":
        return f"Label umbenennen: {op['von']} → {op['nach']}"
    return art
