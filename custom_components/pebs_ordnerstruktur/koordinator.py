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
from . import plan_wechsel
from .baum import Knoten, blatt, eltern_pfad, liegt_in, tiefe, verbinden
from .const import (
    ALLE_ZIELE,
    ASSISTENT_DOMAIN,
    ASSISTENT_PFADE,
    CONF_DRIVE_GEMEINSAM,
    CONF_DRIVE_ORDNER,
    CONF_IMAP,
    CONF_NUMMERN,
    CONF_NUMMERN_GMAIL,
    CONF_STICHPROBE,
    CONF_WEBDAV,
    DATEIEN_LOESCHEN_MAX,
    DATEIEN_MAX,
    DOMAIN,
    DRIVE,
    GEMEINSAM,
    GMAIL,
    IMAP_DOMAIN,
    KEIN,
    LABEL_STICHPROBE,
    LAEUFE_MAX,
    MAX_LABELS,
    MEINE_DATEIEN,
    NAME,
    PROTOKOLLE_MAX,
    SIGNAL_NEU,
    SPEICHER_VERSION,
    STANDARD,
    VERSION,
    VORSCHAU_GUELTIG_MIN,
    WECHSEL_MAX,
    WEBDAV_DOMAIN,
    ZIEL_NAMEN,
    art_von,
    ist_drive,
)
from .gmail import GmailFehler, GmailKonto
from .ordnung import (
    AUFFANG,
    UNSORTIERT,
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
    struktur_index,
    unklares_pfad,
    ziel_fuer,
)
from .webdav import FehltWebDav, GibtEsSchon, WebDav, WebDavFehler, ZugangFehler

_LOGGER = logging.getLogger(__name__)

ARTEN = ("zusammen", "unterordner", "je_datei", "bleibt")
MODI = ("aufloesen", "umbau", "wechsel", "leer")
LAUF_TITEL = {
    "ueberlegen": "Struktur überlegt",
    "anlegen": "Struktur angelegt",
    "aufloesen": "Aufgelöst",
    "umbau": "Umbenannt/verschoben",
    "wechsel": "In anderen Bereich verschoben",
    "leer": "Leere Ordner entfernt",
    "rueckgaengig": "Rückgängig gemacht",
    "duplikate_loeschen": "Duplikate gelöscht",
    "dateien_loeschen": "Dateien gelöscht",
}
JOB_TITEL = {
    "ueberlegen": "Struktur überlegen",
    "einlesen": "Neu einlesen",
    "anlegen": "Struktur anlegen",
    "vorschau": "Vorschau berechnen",
    "aufloesen": "Auflösen",
    "umbau": "Umbenennen/verschieben",
    "wechsel": "In anderen Bereich verschieben",
    "leer": "Leere Ordner entfernen",
    "rueckgaengig": "Rückgängig machen",
    "duplikate_loeschen": "Duplikate löschen",
    "dateien_loeschen": "Dateien löschen",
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
        self.d: dict[str, Any] = {"ziele": {z: _leer_ziel() for z in ALLE_ZIELE}, "laeufe": []}
        self.bestand: dict[str, dict[str, Any] | None] = {z: None for z in ALLE_ZIELE}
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
            if self.wurzel(GEMEINSAM):
                aus.append(GEMEINSAM)
        if self._eintrag(IMAP_DOMAIN, self.opt.get(CONF_IMAP)) is not None:
            aus.append(GMAIL)
        return aus

    def wurzel(self, ziel: str) -> str:
        """Ordner des Drive-Bereichs auf dem WebDAV-Server („/home/Drive“ = „Meine Dateien“); leer = nicht genutzt."""
        if ziel == GEMEINSAM:
            roh = str(self.opt.get(CONF_DRIVE_GEMEINSAM) or "").strip().strip("/")
            return "/" + roh if roh else ""
        if ziel == DRIVE:
            return "/" + (str(self.opt.get(CONF_DRIVE_ORDNER) or MEINE_DATEIEN).strip().strip("/") or "home/Drive")
        return ""

    def name(self, ziel: str) -> str:
        """Anzeigename: „Meine Dateien“, der Name des zweiten Ordners (z. B. „Familie“) oder „Gmail“."""
        if not ist_drive(ziel):
            return ZIEL_NAMEN.get(ziel, ziel)
        w = self.wurzel(ziel)
        if w.casefold() == MEINE_DATEIEN.casefold():
            return "Meine Dateien"
        return blatt(w) or ZIEL_NAMEN.get(ziel, ziel)

    def _konto_titel(self, ziel: str) -> str:
        e = self._eintrag(WEBDAV_DOMAIN if ist_drive(ziel) else IMAP_DOMAIN,
                          self.opt.get(CONF_WEBDAV if ist_drive(ziel) else CONF_IMAP))
        return str(getattr(e, "title", "") or "")

    def _webdav(self, ziel: str = DRIVE) -> WebDav:
        e = self._eintrag(WEBDAV_DOMAIN, self.opt.get(CONF_WEBDAV))
        if e is None:
            raise ServiceValidationError("Keine WebDAV-Integration gefunden – Synology Drive ist nicht eingerichtet.")
        wurzel = self.wurzel(ziel)
        if not wurzel:
            raise ServiceValidationError(f"Für {self.name(ziel)} ist kein Ordner eingetragen.")
        d = dict(e.data or {})
        session = async_get_clientsession(self.hass, verify_ssl=bool(d.get("verify_ssl", True)))
        return WebDav(session, str(d.get("url") or ""), str(d.get("username") or ""), str(d.get("password") or ""),
                      wurzel)

    def _webdav_server(self) -> WebDav:
        """Zugang ohne Bereichswurzel – erreicht beide Drive-Bereiche (Pfade relativ zur Wurzel des WebDAV-Servers)."""
        e = self._eintrag(WEBDAV_DOMAIN, self.opt.get(CONF_WEBDAV))
        if e is None:
            raise ServiceValidationError("Keine WebDAV-Integration gefunden – Synology Drive ist nicht eingerichtet.")
        d = dict(e.data or {})
        session = async_get_clientsession(self.hass, verify_ssl=bool(d.get("verify_ssl", True)))
        return WebDav(session, str(d.get("url") or ""), str(d.get("username") or ""), str(d.get("password") or ""), "")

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
        for ziel in ALLE_ZIELE:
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
        if modus == "leer":
            return []  # die leeren Ordner ergeben sich beim Einlesen
        if modus == "wechsel":
            return list(zd.get("wechsel") or [])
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
                "name": self.name(ziel), "art": art_von(ziel),
                "dienst": "Synology Drive" if ist_drive(ziel) else "Gmail", "konto": self._konto_titel(ziel),
                "wurzel": self.wurzel(ziel) if ist_drive(ziel) else None,
                "vorschlag": zd["vorschlag"], "struktur": zd["struktur"], "auswahl": zd["auswahl"],
                "umbau": zd.get("umbau") or [],
                "wechsel": zd.get("wechsel") or [],
                "andere": self.andere(ziel), "andere_name": self.name(self.andere(ziel)) if self.andere(ziel) else None,
                "vorschau": zd["vorschau"] if self._vorschau_gueltig(ziel) else None,
                "fehler": zd["fehler"], "job": self.job.get(ziel), "bestand": self.bestand.get(ziel),
                "auffang": unklares_pfad(ref, art_von(ziel)) if ref else None,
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
            "wechsel": len(zd.get("wechsel") or []),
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

    # ------------------------------------------------------------------ Ablageorte (für andere peBs-Integrationen)

    def _thema(self, e: dict[str, Any]) -> str | None:
        if not e.get("kat"):
            return None
        return f"{e['kat']}/{e['unter']}" if e.get("unter") else str(e["kat"])

    def ablageorte(self, themen: list[str] | None = None, ziel: str | None = None,
                   mit_ordnern: bool = False) -> dict[str, Any]:
        """Wo was liegt – die eine Stelle, an der andere peBs-Integrationen nachsehen statt eigener Pfade:

        bereiche  je Drive-Bereich: Name, Ordner auf dem WebDAV-Server, gemeinsam ja/nein, Eingang („00 Eingang“),
                  Ordner für Unklares, ob schon eine Struktur angelegt ist
        themen    je Thema – Kategorie („versicherungen“) oder Unterkategorie („finanzen/konten“) – die Ordner der
                  angelegten Struktur in allen Bereichen; fehlt der Unterordner, steht der Hauptordner da („ersatz“)
        ordner    (mit_ordnern) alle Ordner der angelegten Strukturen mit Thema – z. B. für das Einsortieren

        Hat ein Bereich noch keine angelegte Struktur (etwa ein gemeinsamer Ordner vor dem Aufräumen), stehen dort die
        vorhandenen Ordner nach ihrer Empfehlung („geschaetzt“: sicher oder wahrscheinlich, Stand des letzten
        Einlesens) – so lesen die anderen Integrationen ihn schon vor dem Aufräumen mit.

        Pfade sind vollständige Pfade auf dem WebDAV-Server (wie in den Einstellungen der anderen Integrationen).
        „vorhanden“ beruht auf dem letzten Einlesen (None = noch nie eingelesen)."""
        bereiche: list[dict[str, Any]] = []
        alle_ordner: list[dict[str, Any]] = []
        for z in self.ziele:
            if not ist_drive(z) or (ziel and z != ziel):
                continue
            wurzel = self.wurzel(z)
            struktur = [e for e in ((self.d["ziele"][z].get("struktur") or {}).get("ordner") or []) if e.get("wahl", True)]
            bestand = self.bestand.get(z) or {}
            vorhanden = {o["pfad"].casefold() for o in bestand.get("alle") or []} if bestand.get("alle") else None
            idx = struktur_index(struktur)
            eingang = idx.get((AUFFANG, None))
            bereiche.append({
                "ziel": z, "name": self.name(z), "wurzel": wurzel, "gemeinsam": z == GEMEINSAM,
                "struktur": bool(struktur), "angelegt": (self.d["ziele"][z].get("struktur") or {}).get("angelegt"),
                "eingang": _absolut(wurzel, eingang) if eingang else None,
                "unsortiert": _absolut(wurzel, verbinden(eingang, UNSORTIERT)) if eingang else None,
                "eingelesen": bestand.get("stand"),
            })
            for e in struktur:
                alle_ordner.append({
                    "ziel": z, "bereich": self.name(z), "pfad": _absolut(wurzel, e["pfad"]), "rel": e["pfad"],
                    "thema": self._thema(e), "kat": e.get("kat"), "unter": e.get("unter"),
                    "name": _thema_name(e.get("kat"), e.get("unter")),
                    "vorhanden": (e["pfad"].casefold() in vorhanden) if vorhanden is not None else None,
                })
            if not struktur:  # noch keine Struktur: vorhandene Ordner nach ihrer Empfehlung (geschätzt)
                for o in bestand.get("ordner") or []:
                    v = o.get("vorschlag") or {}
                    kat = v.get("kat")
                    if (o.get("pfad") in (None, ".") or not kat or kat == AUFFANG or kat not in KAT
                            or v.get("sicherheit") not in ("sicher", "wahrscheinlich")):
                        continue
                    e = {"kat": kat, "unter": v.get("unter") or None}
                    alle_ordner.append({
                        "ziel": z, "bereich": self.name(z), "pfad": _absolut(wurzel, o["pfad"]), "rel": o["pfad"],
                        "thema": self._thema(e), "kat": kat, "unter": e["unter"],
                        "name": _thema_name(kat, e["unter"]), "vorhanden": True, "geschaetzt": True,
                    })
        gefragt = [str(t).strip().strip("/") for t in (themen or []) if str(t).strip().strip("/")]
        if not gefragt:
            gefragt = sorted({o["thema"] for o in alle_ordner if o["thema"]})
        aus_themen: dict[str, list[dict[str, Any]]] = {}
        for t in gefragt:
            kat, _, unter = t.partition("/")
            aus_themen[t] = []
            for b in bereiche:  # je Bereich: der passende Ordner, sonst der Hauptordner des Themas
                im = [o for o in alle_ordner if o["ziel"] == b["ziel"] and o["kat"] == kat]
                treffer = [o for o in im if (o["unter"] or "") == unter]
                ersatz = False
                if not treffer and unter:
                    treffer, ersatz = [o for o in im if not o["unter"]], True
                if not treffer and not unter:
                    treffer = im
                aus_themen[t] += [{"ziel": o["ziel"], "bereich": o["bereich"], "pfad": o["pfad"], "rel": o["rel"],
                                   "vorhanden": o["vorhanden"], **({"ersatz": True} if ersatz else {}),
                                   **({"geschaetzt": True} if o.get("geschaetzt") else {})}
                                  for o in _oberste(treffer)]
        aus: dict[str, Any] = {"version": VERSION, "stand": _iso(), "bereiche": bereiche, "themen": aus_themen}
        if mit_ordnern:
            aus["ordner"] = alle_ordner
        return aus

    def dateien_liste(self, ziel: str, ordner: list[str] | None = None, max_dateien: int = 500,
                      nur_unklar: bool = False) -> dict[str, Any]:
        """Dateien in vorhandenen Ordnern (Stand des letzten Einlesens) – für das Einordnen durch Claude im Chat:
        je Datei Pfad, Größe, Änderungszeit, Ziel nach den Regeln („regel“, leer = unklar) und ein schon
        festgelegtes Ziel („fest“, aus ``dateien`` der Auswahl). „.“ = Dateien direkt im Hauptordner."""
        ziel = self._ziel(ziel)
        if not ist_drive(ziel):
            raise ServiceValidationError("Dateien gibt es nur in Drive-Bereichen.")
        baum = self._baum.get(ziel)
        if not isinstance(baum, tuple):
            raise ServiceValidationError(f"Für {self.name(ziel)} liegt keine Dateiliste vor – bitte zuerst neu "
                                         "einlesen (Dienst „einlesen“).")
        wurzel, ein = baum
        ref = self._referenz(ziel)
        idx = struktur_index(ref)
        feste = {str(p).casefold(): z for a in self.d["ziele"][ziel].get("auswahl") or []
                 for p, z in (a.get("dateien") or {}).items()}
        grenze = max(1, min(int(max_dateien or 500), DATEIEN_MAX))
        dateien: list[dict[str, Any]] = []
        fehlend: list[str] = []
        gesamt = 0
        for quelle in ordner or ["."]:
            quelle = str(quelle or ".").strip().strip("/") or "."
            k = wurzel if quelle == "." else wurzel.finden(quelle)
            if k is None:
                fehlend.append(quelle)
                continue
            liste = ([(verbinden(k.pfad, d.name), d) for d in k.dateien.values()] if quelle == "."
                     else list(k.alle_dateien()))
            for pfad, d in liste:
                if any(t.startswith(SYSTEM_PRAEFIXE) or t == QUARANTAENE for t in pfad.split("/")[:-1]):
                    continue
                e = ein.get(pfad)
                regel = ziel_fuer(idx, e.kat, e.unter, e.jahr)[0] if e and e.kat else None
                if nur_unklar and regel:
                    continue
                gesamt += 1
                if len(dateien) < grenze:
                    dateien.append({"pfad": pfad, "groesse": d.groesse, "geaendert": d.geaendert, "regel": regel,
                                    "fest": feste.get(pfad.casefold())})
        return {"ziel": ziel, "bereich": self.name(ziel), "eingelesen": (self.bestand.get(ziel) or {}).get("stand"),
                "auffang": unklares_pfad(ref, DRIVE) if ref else None, "dateien": dateien, "gesamt": gesamt,
                "gekuerzt": gesamt > len(dateien), "fehlend": fehlend}

    def _struktur_nachziehen(self, ziel: str, lauf: dict[str, Any]) -> None:
        """Nach „Umbenennen oder verschieben“: Ordner der angelegten Struktur, die mitgewandert sind, unter dem neuen
        Pfad führen – so stimmen die Ablageorte der anderen Integrationen weiter. Geht nur nach dem, was danach
        wirklich so liegt (Quelle weg, Ziel da); die Änderungen merkt sich der Lauf für „Rückgängig“."""
        zd = self.d["ziele"][ziel]
        struktur = (zd.get("struktur") or {}).get("ordner") or []
        bestand = self.bestand.get(ziel) or {}
        if not struktur or not bestand.get("alle"):
            return
        da = {o["pfad"].casefold() for o in bestand["alle"]}
        umzug: list[dict[str, Any]] = []
        for a in lauf.get("auswahl") or []:
            von, nach = a.get("quelle") or "", a.get("ziel") or ""
            if not von or not nach or von.casefold() == nach.casefold() and von == nach:
                continue
            if nach.casefold() not in da or (von.casefold() in da and von.casefold() != nach.casefold()):
                continue  # nicht (ganz) geschehen
            for liste in self._struktur_listen(ziel):
                pfade = {e["pfad"].casefold() for e in liste}
                behalten = []
                for e in liste:
                    if not liegt_in(e["pfad"], von):
                        behalten.append(e)
                        continue
                    neu = nach + e["pfad"][len(von):]
                    if neu.casefold() in pfade and neu.casefold() != e["pfad"].casefold():
                        umzug.append({"liste": liste is struktur, "von": e["pfad"], "nach": neu, "weg": dict(e)})
                        continue  # zusammengeführt: der Ordner am Ziel steht schon in der Liste
                    umzug.append({"liste": liste is struktur, "von": e["pfad"], "nach": neu})
                    e["pfad"] = neu
                    behalten.append(e)
                liste[:] = sorted(behalten, key=lambda x: [t.casefold() for t in x["pfad"].split("/")])
        if umzug:
            lauf["struktur_umzug"] = umzug
            self._speichern()

    def _struktur_listen(self, ziel: str) -> list[list[dict[str, Any]]]:
        """Angelegte Struktur und – wenn angenommen – der Vorschlag dazu (beide zeigen dieselben Ordner)."""
        zd = self.d["ziele"][ziel]
        listen = []
        if (zd.get("struktur") or {}).get("ordner"):
            listen.append(zd["struktur"]["ordner"])
        v = zd.get("vorschlag") or {}
        if v.get("angenommen") and v.get("ordner"):
            listen.append(v["ordner"])
        return listen

    def _struktur_zurueck(self, ziel: str, alt: dict[str, Any]) -> None:
        """„Rückgängig“ eines Umbaus: die mitgewanderten Ordner der Struktur wieder unter ihrem alten Pfad führen."""
        umzug = alt.get("struktur_umzug") or []
        if not umzug:
            return
        listen = self._struktur_listen(ziel)
        struktur = listen[0] if listen else []
        for liste in listen:
            ist_struktur = liste is struktur
            for u in reversed([u for u in umzug if bool(u.get("liste")) == ist_struktur]):
                if u.get("weg"):
                    if not any(e["pfad"].casefold() == u["von"].casefold() for e in liste):
                        liste.append(dict(u["weg"]))
                    continue
                for e in liste:
                    if e["pfad"] == u["nach"]:
                        e["pfad"] = u["von"]
                        break
            liste[:] = sorted(liste, key=lambda x: [t.casefold() for t in x["pfad"].split("/")])
        alt["struktur_umzug"] = []
        self._speichern()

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
        leer = lauf.get("art") == "leer"
        if (rueckgaengig and lauf.get("art") in ("anlegen", "aufloesen", "umbau", "wechsel", "leer")
                and any(e.get("ok") and ((e["op"] == "aufraeumen" and e.get("geloescht")) if leer else (
                    e["op"] != "aufraeumen" and (e["op"] not in ("ordner", "label") or e.get("neu"))))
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
            raise ServiceValidationError(f"{self.name(ziel)} ist nicht eingerichtet.")
        laufend = self.jobs.get(ziel)
        if laufend is not None and not laufend.done():
            titel = (self.job.get(ziel) or {}).get("titel") or "ein Ablauf"
            raise ServiceValidationError(f"Für {self.name(ziel)} läuft gerade „{titel}“ – bitte warten oder "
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
        if ziel not in ALLE_ZIELE:
            raise ServiceValidationError(f"Unbekanntes Ziel „{ziel}“ (drive, gemeinsam oder gmail).")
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
            pfad = sauberer_pfad(str(e.get("pfad") or ""), art_von(ziel))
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
                kat, unter = (vorher.get("kat"), vorher.get("unter")) if vorher else kat_raten(pfad, art_von(ziel))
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
                    kat, unter = kat_raten(p, art_von(ziel))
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
        if ist_drive(ziel) and isinstance(self._baum.get(ziel), tuple):
            wurzel: Knoten = self._baum[ziel][0]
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
        pfad = sauberer_pfad(str(roh or ""), art_von(ziel))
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
        Das Ziel darf ein Ordner der neuen Struktur oder ein anderer, auch neuer Ordner sein.

        Drive: ``dateien`` ({Dateipfad: Zielordner}) legt für einzelne Dateien der Quelle das Ziel fest – etwa, wenn
        Claude im Chat einordnet. Fehlt das Feld, bleiben die bisher festgelegten Dateien der Quelle erhalten (die Karte
        kennt sie nicht); ``{}`` verwirft sie."""
        ziel = self._ziel(ziel)
        bisher = {a["quelle"].casefold(): a for a in self.d["ziele"][ziel].get("auswahl") or []}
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
            eintrag: dict[str, Any] = {"quelle": quelle, "ziel": ziel_pfad, "art": art}
            if ist_drive(ziel) and art != "bleibt":
                roh = a.get("dateien") if "dateien" in a else (bisher.get(quelle.casefold()) or {}).get("dateien")
                dateien = self._dateien_pruefen(ziel, quelle, roh)
                if dateien:
                    eintrag["dateien"] = dateien
            sauber.append(eintrag)
        self.d["ziele"][ziel]["auswahl"] = sauber
        self._plan_verwerfen(ziel, "aufloesen")
        self._speichern()
        self._melden("daten")
        return {"auswahl": len(_aktiv(sauber)), "bleibt": len(sauber) - len(_aktiv(sauber)),
                "dateien": sum(len(a.get("dateien") or {}) for a in sauber)}

    def _dateien_pruefen(self, ziel: str, quelle: str, roh: Any) -> dict[str, str]:
        """Festgelegte Ziele einzelner Dateien: Pfad in der Quelle → Zielordner (bereinigt und geprüft)."""
        if not roh:
            return {}
        if not isinstance(roh, dict):
            raise ServiceValidationError(f"„dateien“ für „{quelle}“: bitte als {{Dateipfad: Zielordner}}.")
        aus: dict[str, str] = {}
        for datei, ordner in roh.items():
            pfad = str(datei or "").strip().strip("/")
            if not pfad or pfad.endswith("/"):
                continue
            if quelle == ".":
                if "/" in pfad:
                    raise ServiceValidationError(f"„{pfad}“ liegt nicht direkt im Hauptordner.")
            elif not liegt_in(pfad, quelle) or pfad.casefold() == quelle.casefold():
                raise ServiceValidationError(f"„{pfad}“ liegt nicht in „{quelle}“.")
            zielordner = self._zielpfad(ziel, ordner, pfad)
            if quelle != "." and liegt_in(zielordner, quelle):
                raise ServiceValidationError(f"Ziel „{zielordner}“ für „{pfad}“ liegt in „{quelle}“ selbst.")
            aus[pfad] = zielordner
        return aus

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

    def andere(self, ziel: str) -> str | None:
        """Der andere Drive-Bereich (für „In den anderen Bereich verschieben“), wenn beide eingerichtet sind."""
        if not ist_drive(ziel):
            return None
        nach = GEMEINSAM if ziel == DRIVE else DRIVE
        return nach if self.wurzel(ziel) and self.wurzel(nach) else None

    async def async_wechsel_setzen(self, ziel: str, eintraege: list[dict[str, Any]]) -> dict[str, Any]:
        """Was in den anderen Drive-Bereich wandern soll: {quelle, ziel} – ``quelle`` Datei oder Ordner hier,
        ``ziel`` Ordner im anderen Bereich (auch neu). Ordner der angelegten Struktur bleiben stehen, ihr Inhalt darf
        wandern. Ersetzt die bisherige Liste (leere Liste = nichts)."""
        ziel = self._ziel(ziel)
        nach = self.andere(ziel)
        if not nach:
            raise ServiceValidationError("Dafür müssen beide Drive-Bereiche eingerichtet sein (Einstellungen: zweiter "
                                         "Drive-Ordner).")
        struktur = [e["pfad"] for e in ((self.d["ziele"][ziel].get("struktur") or {}).get("ordner") or [])]
        sauber: list[dict[str, Any]] = []
        gesehen: set[str] = set()
        for roh in eintraege or []:
            if not isinstance(roh, dict):
                raise ServiceValidationError("Jeder Eintrag braucht „quelle“ und „ziel“.")
            # Quelle so, wie sie heißt – nicht bereinigen oder kürzen (lange Dateinamen gibt es)
            quelle = str(roh.get("quelle") or "").replace("\\", "/").strip().strip("/")
            if not quelle or quelle == ".":
                raise ServiceValidationError("Ein Eintrag hat keine Quelle.")
            self._quelle_pruefen(ziel, quelle)
            if any(liegt_in(s, quelle) for s in struktur):
                raise ServiceValidationError(f"„{quelle}“ ist ein Ordner der Struktur oder enthält welche – die "
                                             "bleiben stehen; ihr Inhalt (Dateien, Unterordner) darf wandern.")
            zielpfad = self._zielpfad(nach, roh.get("ziel"), quelle)
            if quelle.casefold() in gesehen:
                continue
            gesehen.add(quelle.casefold())
            sauber.append({"quelle": quelle, "ziel": zielpfad})
        if len(sauber) > WECHSEL_MAX:
            raise ServiceValidationError(f"Höchstens {WECHSEL_MAX} Einträge auf einmal.")
        # liegt eine Quelle in einer anderen, wandert sie mit dieser – doppelt eintragen braucht es nicht
        self.d["ziele"][ziel]["wechsel"] = sauber
        self._plan_verwerfen(ziel, "wechsel")
        self._speichern()
        self._melden("daten")
        return {"eintraege": len(sauber), "nach": nach, "name": self.name(nach)}

    async def async_vorschau(self, ziel: str, modus: str = "aufloesen", ordner: list[str] | None = None
                             ) -> dict[str, Any]:
        """Vorschau berechnen; bei „leer“ beschränkt ``ordner`` die Suche auf diese Ordner (samt Unterordnern)."""
        ziel = self._ziel(ziel)
        if modus not in MODI:
            raise ServiceValidationError(f"Unbekannter Modus „{modus}“ (aufloesen, umbau, wechsel oder leer).")
        zd = self.d["ziele"][ziel]
        if modus == "leer":
            if not ist_drive(ziel):
                raise ServiceValidationError("Leere Ordner sucht peBs Ordnerstruktur nur in Drive-Bereichen.")
        elif modus == "wechsel":
            nach = self.andere(ziel)
            if not nach:
                raise ServiceValidationError("Dafür müssen beide Drive-Bereiche eingerichtet sein.")
            if not zd.get("wechsel"):
                raise ServiceValidationError("Es ist nichts zum Verschieben in den anderen Bereich eingetragen.")
            if self.job.get(nach):
                raise ServiceValidationError(f"In {self.name(nach)} läuft gerade etwas – bitte kurz warten.")
        elif modus == "umbau":
            if not zd.get("umbau"):
                raise ServiceValidationError("Es ist nichts zum Umbenennen oder Verschieben eingetragen.")
        else:
            if not _aktiv(zd["auswahl"]):
                raise ServiceValidationError("Es ist nichts zum Auflösen ausgewählt.")
            if not (zd.get("struktur") or {}).get("ordner"):
                raise ServiceValidationError("Bitte zuerst die neue Struktur anlegen (OK).")
        nur = [str(o).strip().strip("/") for o in ordner or [] if str(o).strip().strip("/")] if modus == "leer" else []
        self._starten(ziel, "vorschau", partial(self._vorschau, ziel, modus, nur))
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

    async def async_wechseln(self, ziel: str) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        if not self._vorschau_gueltig(ziel, "wechsel"):
            raise ServiceValidationError("Bitte zuerst die Vorschau zum Verschieben in den anderen Bereich berechnen – "
                                         "sie gilt eine Stunde und nur für die Einträge, für die sie berechnet wurde.")
        nach = (self.plaene.get(ziel) or {}).get("nach")
        if nach and self.job.get(nach):
            raise ServiceValidationError(f"In {self.name(nach)} läuft gerade etwas – bitte kurz warten.")
        self._starten(ziel, "wechsel", partial(self._ausfuehren, ziel, "wechsel"))
        return {"gestartet": True}

    async def async_leere_entfernen(self, ziel: str) -> dict[str, Any]:
        ziel = self._ziel(ziel)
        if not self._vorschau_gueltig(ziel, "leer"):
            raise ServiceValidationError("Bitte zuerst die Vorschau „Leere Ordner“ berechnen – sie gilt eine Stunde.")
        if not (self.plaene.get(ziel) or {}).get("ops"):
            raise ServiceValidationError("Es gibt keine leeren Ordner.")
        self._starten(ziel, "leer", partial(self._ausfuehren, ziel, "leer"))
        return {"gestartet": True}

    async def async_rueckgaengig(self, lauf_id: str) -> dict[str, Any]:
        lauf = self._lauf(lauf_id)
        if lauf.get("rueckgaengig") != "moeglich":
            raise ServiceValidationError("Dieser Lauf lässt sich nicht (mehr) rückgängig machen.")
        self._starten(lauf["ziel"], "rueckgaengig", partial(self._rueckgaengig, lauf))
        return {"gestartet": True, "ziel": lauf["ziel"]}

    async def async_dateien_loeschen(self, ziel: str, dateien: list[str]) -> dict[str, Any]:
        """Einzelne Dateien löschen, nie Ordner – nur nach ausdrücklicher Zustimmung (etwa ungeschützte
        Passwort-Listen, die Claude im Chat findet). Jeder Pfad muss im zuletzt eingelesenen Stand eine Datei sein."""
        ziel = self._ziel(ziel)
        if not ist_drive(ziel):
            raise ServiceValidationError("Dateien löscht peBs Ordnerstruktur nur in Drive-Bereichen.")
        baum = self._baum.get(ziel)
        if not isinstance(baum, tuple):
            raise ServiceValidationError(f"Für {self.name(ziel)} liegt keine Dateiliste vor – bitte zuerst neu "
                                         "einlesen (Dienst „einlesen“).")
        wurzel = baum[0]
        liste: list[dict[str, Any]] = []
        gesehen: set[str] = set()
        for roh in dateien or []:
            pfad = str(roh or "").replace("\\", "/").strip().strip("/")
            if not pfad or pfad.casefold() in gesehen:
                continue
            teile = pfad.split("/")
            if any(t in ("", ".", "..") for t in teile):
                raise ServiceValidationError(f"„{pfad}“ ist kein gültiger Pfad.")
            if any(t.startswith(SYSTEM_PRAEFIXE) or t == QUARANTAENE for t in teile[:-1]):
                raise ServiceValidationError(f"„{pfad}“ liegt in einem System- oder Duplikate-Ordner.")
            eltern, _, name = pfad.rpartition("/")
            knoten = wurzel if not eltern else wurzel.finden(eltern)
            datei = knoten.datei_holen(name) if knoten is not None else None
            if knoten is None or datei is None:
                raise ServiceValidationError(f"„{pfad}“ ist keine Datei in {self.name(ziel)} (Stand des letzten "
                                             "Einlesens).")
            gesehen.add(pfad.casefold())
            liste.append({"pfad": verbinden(knoten.pfad, datei.name), "groesse": datei.groesse})
        if not liste:
            raise ServiceValidationError("Keine Datei angegeben.")
        if len(liste) > DATEIEN_LOESCHEN_MAX:
            raise ServiceValidationError(f"Höchstens {DATEIEN_LOESCHEN_MAX} Dateien auf einmal.")
        self._starten(ziel, "dateien_loeschen", partial(self._dateien_loeschen, ziel, liste))
        return {"gestartet": True, "dateien": len(liste)}

    async def async_duplikate_loeschen(self, lauf_id: str) -> dict[str, Any]:
        lauf = self._lauf(lauf_id)
        if not ist_drive(lauf.get("ziel") or "") or not lauf.get("quarantaene") or lauf.get("duplikate_geloescht"):
            raise ServiceValidationError("Zu diesem Lauf gibt es keinen Duplikate-Ordner (mehr).")
        if not (lauf.get("zahlen") or {}).get("duplikate"):
            raise ServiceValidationError("In diesem Lauf wurden keine Duplikate aussortiert.")
        self._starten(lauf["ziel"], "duplikate_loeschen", partial(self._duplikate_loeschen, lauf))
        return {"gestartet": True}

    # ------------------------------------------------------------------ Einlesen und Vorschlag

    async def _ueberlegen(self, ziel: str, mit_vorschlag: bool) -> None:
        if mit_vorschlag:
            self._lauf_beginnen(ziel, "ueberlegen")
        if ist_drive(ziel):
            wurzel, ein = await self._drive_einlesen(ziel)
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
            eins, viele = ("Ordner", "Ordner") if ist_drive(ziel) else ("Label", "Labels")
            await self._lauf_beenden(ziel, f"{_mz(len(vorschlag), eins, viele)} vorgeschlagen ({neu} neu) · {menge}",
                                     {"vorgeschlagen": len(vorschlag), "neu": neu})

    async def _drive_einlesen(self, ziel: str = DRIVE) -> tuple[Knoten, dict[str, Any]]:
        dav = self._webdav(ziel)
        self._fortschritt(ziel, "Ordner einlesen")
        wurzel = await dav.scannen(fortschritt=lambda f, g: self._fortschritt(ziel, "Ordner einlesen", f, g),
                                   pruefen=partial(self._pruefen, ziel))
        self._pruefen(ziel)
        self._fortschritt(ziel, "Dateien einordnen")
        ein = await self._x(dateien_einordnen, wurzel)
        self._baum[ziel] = (wurzel, ein)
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

    def _genutzt(self, ziel: str = DRIVE) -> dict[str, list[str]]:
        """Pfade im Drive-Bereich, die andere Integrationen in ihren Einstellungen nennen."""
        wurzel = self.wurzel(ziel)
        aus: dict[str, set[str]] = defaultdict(set)
        if not wurzel:
            return {}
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
        if ist_drive(ziel):
            wurzel, ein = baum
            liste = await self._x(drive_bestand, wurzel, ein, ref, self._genutzt(ziel))
            alle = await self._x(drive_alle, wurzel, ref)
            self.bestand[ziel] = {"stand": _iso(), "ordner": liste, "alle": alle, "dateien": wurzel.anzahl_dateien(),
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
        if ist_drive(ziel):
            dav = self._webdav(ziel)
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
            if isinstance(self._baum.get(ziel), tuple):
                wurzel = self._baum[ziel][0]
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
        eins, viele = ("Ordner", "Ordner") if ist_drive(ziel) else ("Label", "Labels")
        text = f"{_mz(neu, eins, viele)} angelegt" + (f", {len(ok) - neu} gab es schon" if len(ok) > neu else "")
        await self._lauf_beenden(ziel, text,
                                 {"angelegt": neu, "vorhanden": len(ok) - neu}, rueckgaengig=True)

    # ------------------------------------------------------------------ Vorschau

    async def _vorschau(self, ziel: str, modus: str = "aufloesen", nur: list[str] | None = None) -> None:
        zd = self.d["ziele"][ziel]
        liste = self._liste_fuer(ziel, modus)
        struktur = list((zd.get("struktur") or {}).get("ordner") or [])
        zeit = _jetzt()
        if modus == "wechsel":
            plan = await self._drive_wechsel_vorschau(ziel, liste, zeit)
        elif modus == "leer":
            plan = await self._drive_leer_vorschau(ziel, nur)
        elif modus == "umbau":
            if ist_drive(ziel):
                plan = await self._drive_umbau_vorschau(ziel, liste, zeit)
            else:
                plan = await self._gmail_umbau_vorschau(liste)
        elif ist_drive(ziel):
            plan = await self._drive_vorschau(ziel, liste, struktur, zeit)
        else:
            plan = await self._gmail_vorschau(liste, struktur)
        plan["erstellt"] = _iso(zeit)
        plan["modus"] = modus
        plan["auswahl_hash"] = _auswahl_hash(liste)
        await self._bestand_neu(ziel)
        if modus == "wechsel" and plan.get("nach"):
            await self._bestand_neu(plan["nach"])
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
            "nach": plan.get("nach"),
            "leere": kappen(plan.get("leere") or []), "nur": plan.get("nur") or [],
            "geprueft": plan.get("geprueft", 0),
            "gueltig_bis": (dt_util.parse_datetime(plan["erstellt"]) + timedelta(minutes=VORSCHAU_GUELTIG_MIN)
                            ).isoformat(timespec="seconds") if plan.get("erstellt") else None,
        }

    async def _pruefsummen(self, ziel: str, kandidaten: list[str], quellen: dict[str, Any], ziele: dict[str, Any]
                           ) -> tuple[dict[str, str], list[str]]:
        dav = self._webdav(ziel)
        pruefsummen: dict[str, str] = {}
        hinweise: list[str] = []
        for i, pfad in enumerate(kandidaten):
            self._pruefen(ziel)
            d = quellen.get(pfad) or ziele.get(pfad)
            try:
                pruefsummen[pfad] = await dav.pruefsumme(pfad, d.groesse if d else 0)
            except ZugangFehler:
                raise
            except WebDavFehler as err:
                hinweise.append(f"„{pfad}“ nicht geprüft: {err}")
            self._fortschritt(ziel, "Duplikate prüfen", i + 1, len(kandidaten))
        return pruefsummen, hinweise

    def _genutzt_hinweise(self, ziel: str, plan: dict[str, Any], quellen: list[str]) -> None:
        genutzt = self._genutzt(ziel)
        for quelle in quellen:
            nutzer = sorted({n for p, ns in genutzt.items() for n in ns
                             if liegt_in(p, quelle) or (quelle != "." and liegt_in(quelle, p))})
            if nutzer:
                plan["hinweise"].insert(0, f"Achtung: „{quelle}“ wird von {', '.join(nutzer)} genutzt – dort "
                                           "danach den neuen Ordner eintragen.")

    async def _drive_vorschau(self, ziel: str, auswahl: list[dict[str, Any]], struktur: list[dict[str, Any]],
                              zeit: datetime) -> dict[str, Any]:
        wurzel, ein = await self._drive_einlesen(ziel)
        quellen = plan_drive.quellen_dateien(wurzel, auswahl)
        ziele = plan_drive.ziel_dateien(wurzel, struktur, plan_drive.eigene_ziele(auswahl))
        kandidaten = plan_drive.pruefkandidaten(quellen, ziele)
        pruefsummen, hinweise = await self._pruefsummen(ziel, kandidaten, quellen, ziele)
        self._fortschritt(ziel, "Plan berechnen")
        plan = await self._x(plan_drive.planen, wurzel, struktur, ein, auswahl, pruefsummen,
                             zeit.strftime("%Y-%m-%d %H%M"))
        plan["hinweise"] = hinweise[:20] + plan["hinweise"]
        plan["geprueft"] = len(pruefsummen)
        self._genutzt_hinweise(ziel, plan, [a["quelle"] for a in _aktiv(auswahl)])
        return plan

    async def _drive_wechsel_vorschau(self, ziel: str, eintraege: list[dict[str, Any]], zeit: datetime
                                      ) -> dict[str, Any]:
        nach = self.andere(ziel)
        if not nach:
            raise ServiceValidationError("Dafür müssen beide Drive-Bereiche eingerichtet sein.")
        quelle, _ein = await self._drive_einlesen(ziel)
        self._fortschritt(ziel, f"{self.name(nach)} einlesen")
        zielbaum, _ein2 = await self._drive_einlesen(nach)
        await self._bestand_neu(nach)
        q_dateien = plan_wechsel.wechsel_dateien(quelle, eintraege)
        z_dateien = plan_wechsel.bereich_dateien(zielbaum)
        kq, kz = plan_wechsel.pruefkandidaten(q_dateien, z_dateien)
        pruef_q, hinweise = await self._pruefsummen(ziel, kq, q_dateien, {})
        pruef_z, hinweise2 = await self._pruefsummen(nach, kz, {}, z_dateien)
        self._fortschritt(ziel, "Plan berechnen")
        geschuetzt = {e["pfad"] for e in ((self.d["ziele"][ziel].get("struktur") or {}).get("ordner") or [])}
        plan = await self._x(plan_wechsel.planen, quelle, zielbaum, eintraege, self.wurzel(ziel), self.wurzel(nach),
                             pruef_q, pruef_z, zeit.strftime("%Y-%m-%d %H%M"), geschuetzt)
        plan["nach"] = nach
        plan["hinweise"] = (hinweise + hinweise2)[:20] + plan["hinweise"]
        plan["geprueft"] = len(pruef_q) + len(pruef_z)
        self._genutzt_hinweise(ziel, plan, [e["quelle"] for e in eintraege])
        return plan

    def _eingang_schutz(self, ziel: str) -> set[str]:
        """Ordner, die „Leere Ordner entfernen“ nie löscht: der Eingang der Struktur und der Import-Ordner von peBs
        Assistent (beide beobachtet er) – relativ zur Wurzel des Bereichs."""
        struktur = (self.d["ziele"][ziel].get("struktur") or {}).get("ordner") or []
        schutz = {o["pfad"] for o in struktur if o.get("kat") == "eingang"}
        wurzel = self.wurzel(ziel).rstrip("/")
        for e in self.hass.config_entries.async_entries(ASSISTENT_DOMAIN):
            imp = str((getattr(e, "options", None) or {}).get("import_ordner") or "").rstrip("/")
            if wurzel and imp.casefold().startswith(wurzel.casefold() + "/"):
                schutz.add(imp[len(wurzel) + 1:])
        return schutz

    async def _drive_leer_vorschau(self, ziel: str, nur: list[str] | None = None) -> dict[str, Any]:
        """Vorschau „Leere Ordner entfernen“: alle Ordner ohne eine einzige Datei, tiefste zuerst – mit ``nur`` bloß
        in diesen Ordnern (samt Unterordnern)."""
        wurzel, _ein = await self._drive_einlesen(ziel)
        self._fortschritt(ziel, "Leere Ordner suchen")
        leere = await self._x(plan_drive.leere_ordner, wurzel, self._eingang_schutz(ziel))
        if nur:
            leere = [p for p in leere if any(liegt_in(p, n) for n in nur)]
        struktur = {o["pfad"].casefold() for o in ((self.d["ziele"][ziel].get("struktur") or {}).get("ordner") or [])}
        ops = [{"op": "aufraeumen", "pfad": p} for p in leere]
        oberste = [p for p in leere if not any(q != p and liegt_in(p, q) for q in leere)]
        return {
            "ops": ops,
            "zahlen": {"schritte": len(ops), "dateien": 0, "aufgeloest": len(leere), "oberste": len(oberste),
                       "struktur": sum(1 for p in leere if p.casefold() in struktur)},
            "hinweise": [], "quellen": [], "ziele": [], "duplikate": [], "umbenannt": [], "quarantaene": None,
            "leere": sorted(leere, key=str.casefold), "nur": list(nur or []),
        }

    async def _drive_umbau_vorschau(self, ziel: str, auftraege: list[dict[str, Any]], zeit: datetime
                                    ) -> dict[str, Any]:
        wurzel, _ein = await self._drive_einlesen(ziel)
        quellen, ziele = plan_drive.umbau_dateien(wurzel, auftraege)
        kandidaten = plan_drive.pruefkandidaten(quellen, {p: d for p, d in ziele.items() if p not in quellen})
        pruefsummen, hinweise = await self._pruefsummen(ziel, kandidaten, quellen, ziele)
        self._fortschritt(ziel, "Plan berechnen")
        plan = await self._x(plan_drive.umbau_planen, wurzel, auftraege, pruefsummen, zeit.strftime("%Y-%m-%d %H%M"))
        plan["hinweise"] = hinweise[:20] + plan["hinweise"]
        plan["geprueft"] = len(pruefsummen)
        self._genutzt_hinweise(ziel, plan, [a["quelle"] for a in auftraege])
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
        if art == "wechsel":
            lauf["nach"] = plan.get("nach")
            lauf["quarantaene"] = plan.get("quarantaene")
            protokoll = await self._drive_ausfuehren(ziel, plan["ops"], lauf, dav=self._webdav_server())
        elif ist_drive(ziel):
            lauf["quarantaene"] = plan.get("quarantaene")
            protokoll = await self._drive_ausfuehren(ziel, plan["ops"], lauf)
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
        if art == "umbau" and ist_drive(ziel):
            self._struktur_nachziehen(ziel, lauf)
        if art == "leer":
            entfernt = self._struktur_bereinigen(ziel, protokoll, lauf)
            await self._lauf_beenden(ziel, self._text_leer(zahlen, len(entfernt)), zahlen, rueckgaengig=True)
            return
        if ist_drive(ziel):
            await self._assistent_melden(ziel, protokoll, lauf, server=art == "wechsel")
        if art == "wechsel":
            nach = plan.get("nach")
            if nach:
                await self._nachher_einlesen(nach)
            baum = self._baum.get(ziel)
            if isinstance(baum, tuple):  # Erledigtes aus der Liste nehmen
                zd["wechsel"] = [e for e in zd.get("wechsel") or [] if plan_wechsel.finden(baum[0], e["quelle"])[0]]
            text = self._text_wechsel(nach, zahlen)
        else:
            text = self._text(ziel, zahlen, art)
        await self._lauf_beenden(ziel, text, zahlen, rueckgaengig=True)

    @staticmethod
    def _text_leer(z: dict[str, Any], struktur: int) -> str:
        teile = [f"{_mz(z.get('aufgeloest', 0), 'leerer Ordner', 'leere Ordner')} entfernt"]
        if struktur:
            teile.append(f"davon {_mz(struktur, 'Ordner', 'Ordner')} der Struktur (ausgetragen)")
        if z.get("fehler"):
            teile.append(f"{z['fehler']} Fehler")
        return " · ".join(teile)

    def _struktur_bereinigen(self, ziel: str, protokoll: list[dict[str, Any]], lauf: dict[str, Any]
                             ) -> list[dict[str, Any]]:
        """Nach „Leere Ordner entfernen“: gelöschte Ordner aus der Struktur austragen und im Vorschlag abwählen – so
        nennen die Ablageorte sie anderen peBs-Integrationen nicht mehr. Der Lauf merkt es sich für „Rückgängig“."""
        weg = {e["pfad"].casefold() for e in protokoll
               if e.get("ok") and e["op"] == "aufraeumen" and e.get("geloescht")}
        zd = self.d["ziele"][ziel]
        struktur = zd.get("struktur") or {}
        ordner = list(struktur.get("ordner") or [])
        entfernt = [o for o in ordner if o["pfad"].casefold() in weg]
        if entfernt:
            struktur["ordner"] = [o for o in ordner if o["pfad"].casefold() not in weg]
            lauf["struktur_entfernt"] = entfernt
        abgewaehlt = []
        for o in (zd.get("vorschlag") or {}).get("ordner") or []:
            if o["pfad"].casefold() in weg and o.get("wahl"):
                o["wahl"] = False
                abgewaehlt.append(o["pfad"])
        if abgewaehlt:
            lauf["vorschlag_abgewaehlt"] = abgewaehlt
        return entfernt

    def _struktur_wieder(self, ziel: str, alt: dict[str, Any]) -> None:
        """Gegenstück beim Rückgängigmachen: ausgetragene Strukturordner wieder eintragen, Vorschlag wieder wählen."""
        zd = self.d["ziele"][ziel]
        struktur = zd.get("struktur")
        if struktur and alt.get("struktur_entfernt"):
            da = {o["pfad"].casefold() for o in struktur.get("ordner") or []}
            neu = [o for o in alt["struktur_entfernt"] if o["pfad"].casefold() not in da]
            struktur["ordner"] = sorted([*(struktur.get("ordner") or []), *neu], key=lambda o: o["pfad"].casefold())
        wieder = {p.casefold() for p in alt.get("vorschlag_abgewaehlt") or []}
        for o in (zd.get("vorschlag") or {}).get("ordner") or []:
            if o["pfad"].casefold() in wieder:
                o["wahl"] = True

    def _wege(self, ziel: str, protokoll: list[dict[str, Any]], server: bool, nach: str | None = None
              ) -> list[dict[str, str]]:
        """Was ein Lauf wohin verschoben hat – vollständige Pfade auf dem WebDAV-Server. Duplikate zeigen auf die
        behaltene Datei (dort, wo sie jetzt liegt)."""
        def voll(p: str) -> str:
            return "/" + p.strip("/") if server else _absolut(self.wurzel(ziel), p)

        ok = [e for e in protokoll if e.get("ok")]
        wege: list[dict[str, str]] = []
        jetzt: dict[str, str] = {}
        for e in ok:
            if e["op"] in ("verschieben", "zurueck") and e.get("von") and e.get("nach"):
                wege.append({"von": voll(e["von"]), "nach": voll(e["nach"])})
                jetzt[e["von"].strip("/").casefold()] = e["nach"]
        for e in ok:
            if e["op"] != "duplikat" or not e.get("von"):
                continue
            behalten = str(e.get("behalten") or "")
            if not behalten:
                continue
            if behalten.startswith("Ziel:"):  # lag schon im anderen Bereich
                ziel_pfad = _absolut(self.wurzel(nach), behalten[5:]) if nach else ""
            else:
                quelle = (_absolut(self.wurzel(ziel), behalten).strip("/") if server else behalten.strip("/"))
                ziel_pfad = voll(jetzt.get(quelle.casefold(), quelle))
            if ziel_pfad:
                wege.append({"von": voll(e["von"]), "nach": ziel_pfad})
        return wege

    async def _assistent_melden(self, ziel: str, protokoll: list[dict[str, Any]], lauf: dict[str, Any],
                                server: bool, nach: str | None = None) -> None:
        """peBs Assistent die neuen Wege melden (Dienst „pfade_umziehen“), damit seine Dokumente auf den neuen Ort
        zeigen. Ohne Assistent oder ohne Verschobenes passiert nichts; ein Fehler ändert am Lauf nichts."""
        dienste = getattr(self.hass, "services", None)
        if dienste is None or not dienste.has_service(ASSISTENT_DOMAIN, ASSISTENT_PFADE):
            return
        wege = self._wege(ziel, protokoll, server, nach or lauf.get("nach"))
        if not wege:
            return
        try:
            antwort = await dienste.async_call(ASSISTENT_DOMAIN, ASSISTENT_PFADE, {"wege": wege}, blocking=True,
                                               return_response=True)
            lauf["assistent"] = {"wege": len(wege), "geaendert": int((antwort or {}).get("geaendert") or 0)}
        except Exception as err:  # noqa: BLE001 – der Lauf ist fertig, nur die Meldung klappte nicht
            _LOGGER.warning("peBs Ordnerstruktur: peBs Assistent nicht benachrichtigt: %s", err)
            lauf["assistent"] = {"wege": len(wege), "fehler": str(err)[:200]}

    def _text_wechsel(self, nach: str | None, z: dict[str, Any]) -> str:
        teile = [f"{_mz(z.get('dateien', 0), 'Datei', 'Dateien')} nach „{self.name(nach) if nach else '?'}“ verschoben"]
        if z.get("ordner_ganz"):
            teile.append(f"davon {_mz(z['ordner_ganz'], 'Ordner', 'Ordner')} als Ganzes")
        if z.get("duplikate"):
            teile.append(f"{_mz(z['duplikate'], 'Duplikat', 'Duplikate')} aussortiert")
        if z.get("aufgeloest"):
            teile.append(f"{_mz(z['aufgeloest'], 'leerer Ordner', 'leere Ordner')} entfernt")
        if z.get("umbenannt"):
            teile.append(f"{z['umbenannt']} umbenannt")
        if z.get("fehler"):
            teile.append(f"{z['fehler']} Fehler")
        return " · ".join(teile)

    @staticmethod
    def _zahlen(ziel: str, protokoll: list[dict[str, Any]]) -> dict[str, Any]:
        ok = [e for e in protokoll if e.get("ok")]
        if ist_drive(ziel):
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
            eins, viele = ("Ordner", "Ordner") if ist_drive(ziel) else ("Label", "Labels")
            teile = []
            if z.get("auftraege"):
                teile.append(f"{_mz(z['auftraege'], eins, viele)} umbenannt bzw. verschoben")
            if z.get("zusammengefuehrt"):
                teile.append(f"{_mz(z['zusammengefuehrt'], eins, viele)} zusammengeführt")
            if z.get("dateien"):
                teile.append(_mz(z["dateien"], "Datei", "Dateien") if ist_drive(ziel)
                             else f"{_mz(z['dateien'], 'Mail', 'Mails')} verschoben")
            if z.get("duplikate"):
                teile.append(f"{_mz(z['duplikate'], 'Duplikat', 'Duplikate')} aussortiert" if ist_drive(ziel)
                             else f"{_mz(z['duplikate'], 'doppelte Mail', 'doppelte Mails')} im Papierkorb")
            if z.get("fehler"):
                teile.append(f"{z['fehler']} Fehler")
            return " · ".join(teile) or "nichts zu tun"
        if ist_drive(ziel):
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
            if ist_drive(ziel):
                await self._drive_einlesen(ziel)
            else:
                await self._gmail_einlesen(mit_stichprobe=False)
            await self._bestand_neu(ziel)
        except (WebDavFehler, GmailFehler) as err:
            _LOGGER.warning("%s: Neu einlesen nach dem Lauf fehlgeschlagen: %s", NAME, err)

    async def _drive_ausfuehren(self, ziel: str, ops: list[dict[str, Any]], lauf: dict[str, Any],
                                dav: WebDav | None = None) -> list[dict[str, Any]]:
        dav = dav or self._webdav(ziel)
        protokoll = self._protokoll[ziel]
        for i, op in enumerate(ops):
            if self._abbruch.get(ziel):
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
            self._fortschritt(ziel, _schritt_text(op), i + 1, len(ops))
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
        if ist_drive(ziel):
            ops = plan_drive.umkehren(protokoll)
            dav = self._webdav_server() if alt["art"] == "wechsel" else None
            ergebnis = await self._drive_ausfuehren(ziel, ops, lauf, dav=dav)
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
        if alt["art"] == "wechsel" and alt.get("nach"):
            await self._nachher_einlesen(alt["nach"])
        if lauf.get("status") != "abgebrochen" and alt["art"] == "umbau" and ist_drive(ziel):
            self._struktur_zurueck(ziel, alt)
        if lauf.get("status") != "abgebrochen" and alt["art"] == "leer":
            self._struktur_wieder(ziel, alt)
        if ist_drive(ziel):
            await self._assistent_melden(ziel, ergebnis, lauf, server=alt["art"] == "wechsel", nach=alt.get("nach"))
        fehler = zahlen.get("fehler") or 0
        if alt["art"] == "leer":
            text = (f"„{alt['titel']}“ vom {_kurzzeit(alt['start'])} zurückgedreht · "
                    f"{_mz(zahlen.get('neue_ordner', 0), 'Ordner', 'Ordner')} wieder angelegt")
        elif ist_drive(ziel):
            text = f"„{alt['titel']}“ vom {_kurzzeit(alt['start'])} zurückgedreht · {zahlen['zurueck']} zurück"
        else:
            text = (f"„{alt['titel']}“ vom {_kurzzeit(alt['start'])} zurückgedreht · "
                    f"{zahlen['dateien'] + zahlen['zurueck']} Mails zurück")
        if fehler:
            text += f" · {fehler} Fehler"
        await self._lauf_beenden(ziel, text, zahlen)

    async def _dateien_loeschen(self, ziel: str, liste: list[dict[str, Any]]) -> None:
        self._lauf_beginnen(ziel, "dateien_loeschen")
        dav = self._webdav(ziel)
        geloescht, menge = 0, 0
        for i, e in enumerate(liste):
            self._pruefen(ziel)
            self._fortschritt(ziel, "Dateien löschen", i, len(liste))
            eintrag: dict[str, Any] = {"op": "loeschen", "pfad": e["pfad"], "groesse": e["groesse"], "ok": False}
            try:
                await dav.datei_loeschen(e["pfad"])
                eintrag["ok"] = True
                geloescht += 1
                menge += int(e["groesse"] or 0)
            except ZugangFehler:
                raise
            except WebDavFehler as err:
                eintrag["fehler"] = str(err)
            self._protokoll[ziel].append(eintrag)
        self._fortschritt(ziel, "Dateien löschen", len(liste), len(liste))
        baum = self._baum.get(ziel)
        if isinstance(baum, tuple):  # gelöschte Dateien auch aus dem eingelesenen Stand nehmen
            for e in self._protokoll[ziel]:
                if e.get("op") == "loeschen" and e.get("ok"):
                    eltern, _, name = e["pfad"].rpartition("/")
                    knoten = baum[0] if not eltern else baum[0].finden(eltern)
                    if knoten is not None:
                        knoten.dateien.pop(name, None)
        await self._bestand_neu(ziel)
        fehler = len(liste) - geloescht
        text = f"{_mz(geloescht, 'Datei', 'Dateien')} gelöscht ({menge / 1024 / 1024:.1f} MB)"
        await self._lauf_beenden(ziel, text + (f" · {fehler} Fehler" if fehler else ""),
                                 {"dateien": geloescht, "bytes": menge, "fehler": fehler})

    async def _duplikate_loeschen(self, alt: dict[str, Any]) -> None:
        ziel = alt["ziel"]
        lauf = self._lauf_beginnen(ziel, "duplikate_loeschen")
        lauf["von_lauf"] = alt["id"]
        dav = self._webdav(ziel)
        ordner = alt["quarantaene"]
        eintrag: dict[str, Any] = {"op": "loeschen", "pfad": ordner, "ok": False}
        self._fortschritt(ziel, f"„{ordner}“ löschen")
        try:
            await dav.loeschen(ordner)
            eintrag["ok"] = True
            alt["duplikate_geloescht"] = True
            # leeren Duplikate-Hauptordner mit wegräumen
            await dav.leer_loeschen(eltern_pfad(ordner))
        except WebDavFehler as err:
            eintrag["fehler"] = str(err)
        self._protokoll[ziel].append(eintrag)
        z = alt.get("zahlen") or {}
        mb = (z.get("duplikat_bytes") or 0) / 1024 / 1024
        await self._lauf_beenden(ziel, f"„{ordner}“ gelöscht – {z.get('duplikate', 0)} Duplikate, {mb:.1f} MB"
                                 if eintrag["ok"] else f"Löschen fehlgeschlagen: {eintrag.get('fehler')}",
                                 {"duplikate": z.get("duplikate", 0)})


def _oberste(ordner: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ohne Ordner, die in einem anderen der Liste liegen (der wird samt Unterordnern gelesen)."""
    return [o for o in ordner if not any(p is not o and p["ziel"] == o["ziel"] and p["rel"] != o["rel"]
                                         and liegt_in(o["rel"], p["rel"]) for p in ordner)]


def _absolut(wurzel: str, rel: str) -> str:
    """Vollständiger Pfad auf dem WebDAV-Server: „/home/Drive“ + „02 Versicherungen“."""
    return "/" + "/".join(t for t in (wurzel.strip("/"), rel.strip("/")) if t)


def _thema_name(kat: str | None, unter: str | None) -> str | None:
    """„Finanzen“, „Finanzen › Konten & Karten“, „Steuern › 2024“."""
    if not kat or kat not in KAT:
        return None
    k = KAT[kat]
    if not unter:
        return k.name
    if unter.startswith(JAHR_PRAEFIX):
        return f"{k.name} › {unter[len(JAHR_PRAEFIX):]}"
    u = next((x for x in k.unter if x.key == unter), None)
    return f"{k.name} › {u.name}" if u else k.name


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
