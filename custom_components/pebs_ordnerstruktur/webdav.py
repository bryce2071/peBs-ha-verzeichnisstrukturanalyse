"""Synology Drive über WebDAV (Zugang der Home-Assistant-Integration WebDAV): Ordner einlesen, anlegen, verschieben,
leere Ordner löschen und Prüfsummen für die Duplikatsuche bilden.

Pfade sind relativ zum Drive-Ordner (z. B. „/home/Drive“ = „Meine Dateien“ in Synology Drive). Verschieben auf der NAS
ist ein Umbenennen – auch ganze Ordner gehen in einem Schritt, und Synology Drive übernimmt die Änderung von selbst.
Gelöscht werden nur Ordner, die leer sind (bis auf Systemmüll wie .DS_Store oder Thumbs.db).
"""

from __future__ import annotations

import asyncio
import hashlib
import xml.etree.ElementTree as ET
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from .baum import Knoten, blatt, eltern_pfad, neue_wurzel, verbinden
from .ordnung import MUELL_DATEIEN, QUARANTAENE, SYSTEM_PRAEFIXE

try:  # in Home Assistant immer da; die Tests laufen auch ohne
    from aiohttp import ClientError as _ClientError
except ImportError:  # pragma: no cover
    class _ClientError(Exception):  # type: ignore[no-redef]
        pass

ZEITLIMIT_S = 60
NEBENLAEUFIG = 4
MAX_ORDNER = 30000
_DAV = "{DAV:}"
_PROPFIND = ('<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/>'
             '<d:getlastmodified/><d:getcontentlength/></d:prop></d:propfind>')


class WebDavFehler(Exception):
    """WebDAV antwortet nicht wie erwartet."""


class ZugangFehler(WebDavFehler):
    """Benutzer oder Passwort werden abgelehnt."""


class GibtEsSchon(WebDavFehler):
    """Am Ziel liegt schon etwas mit diesem Namen."""


class FehltWebDav(WebDavFehler):
    """Die Quelle gibt es nicht (mehr)."""


def ist_muell(name: str, ordner: bool) -> bool:
    n = name.casefold()
    if ordner:
        return n == "@eadir"
    return n in MUELL_DATEIEN or n.startswith("._") or n.startswith(".~lock")


def _iso(http_datum: str) -> str:
    try:
        return parsedate_to_datetime(http_datum).isoformat() if http_datum else ""
    except (TypeError, ValueError):
        return ""


def propfind_lesen(xml_text: str) -> list[dict[str, Any]]:
    try:
        wurzel = ET.fromstring(xml_text)
    except ET.ParseError as err:
        raise WebDavFehler(f"WebDAV-Antwort nicht lesbar: {err}") from err
    aus = []
    for r in wurzel.findall(f"{_DAV}response"):
        href = r.findtext(f"{_DAV}href") or ""
        pfad = unquote(urlsplit(href).path if "://" in href else href)
        prop = None
        for ps in r.findall(f"{_DAV}propstat"):
            status = ps.findtext(f"{_DAV}status") or ""
            if " 200" in status or not status:
                prop = ps.find(f"{_DAV}prop")
                break
        if prop is None:
            continue
        laenge = prop.findtext(f"{_DAV}getcontentlength") or "0"
        aus.append({"pfad": pfad.rstrip("/") or "/",
                    "ordner": prop.find(f"{_DAV}resourcetype/{_DAV}collection") is not None,
                    "groesse": int(laenge) if laenge.strip().isdigit() else 0,
                    "geaendert": _iso(prop.findtext(f"{_DAV}getlastmodified") or "")})
    return aus


class WebDav:
    def __init__(self, session: Any, url: str, benutzer: str, passwort: str, drive_ordner: str,
                 auth: Any = None) -> None:
        teile = urlsplit(url.strip().rstrip("/"))
        self.session = session
        self.basis = f"{teile.scheme}://{teile.netloc}"
        self.wurzel = "/" + "/".join(t for t in (teile.path.strip("/"), drive_ordner.strip().strip("/")) if t)
        self.auth = auth
        self.benutzer = benutzer
        self.passwort = passwort

    # -------------------------------------------------- Grundlagen

    def _auth(self) -> Any:
        if self.auth is not None:
            return self.auth
        import aiohttp  # noqa: PLC0415

        return aiohttp.BasicAuth(self.benutzer, self.passwort)

    def voll(self, rel: str) -> str:
        return verbinden(self.wurzel, rel) if rel else self.wurzel.rstrip("/") or "/"

    def url(self, rel: str, ordner: bool = False) -> str:
        pfad = "/" + self.voll(rel).strip("/")
        return self.basis + quote(pfad + ("/" if ordner else ""), safe="/")

    def relativ(self, absolut: str) -> str | None:
        w = self.wurzel.rstrip("/")
        a = absolut.rstrip("/")
        if a == w:
            return ""
        if a.startswith(w + "/"):
            return a[len(w) + 1:]
        if a.casefold().startswith(w.casefold() + "/"):
            return a[len(w) + 1:]
        return None

    async def _anfrage(self, methode: str, rel: str, ordner: bool = False, kopf: dict[str, str] | None = None,
                       daten: str | None = None, zeit: float = ZEITLIMIT_S) -> tuple[int, str]:
        try:
            async with asyncio.timeout(zeit):
                async with self.session.request(methode, self.url(rel, ordner), auth=self._auth(), data=daten,
                                                headers=kopf or {}) as antwort:
                    text = await antwort.text() if methode == "PROPFIND" else ""
                    return antwort.status, text
        except TimeoutError as err:
            raise WebDavFehler(f"WebDAV antwortet nicht ({methode} „{rel or '/'}“).") from err
        except (OSError, _ClientError) as err:
            raise WebDavFehler(f"WebDAV nicht erreichbar: {err}") from err

    @staticmethod
    def _pruefen(status: int, was: str) -> None:
        if status in (401, 403):
            raise ZugangFehler(f"WebDAV lehnt den Zugang ab ({status}) – Benutzer/Passwort der WebDAV-Integration "
                               "prüfen.")
        if status == 404:
            raise FehltWebDav(f"{was}: nicht gefunden.")
        if status == 412:
            raise GibtEsSchon(f"{was}: am Ziel gibt es schon etwas mit diesem Namen.")
        if status == 423:
            raise WebDavFehler(f"{was}: gesperrt (wird gerade benutzt).")
        if status == 507:
            raise WebDavFehler(f"{was}: kein Speicherplatz mehr.")
        if status >= 400:
            raise WebDavFehler(f"{was}: Fehler {status}.")

    # -------------------------------------------------- Lesen

    async def liste(self, rel: str) -> list[dict[str, Any]]:
        """Inhalt eines Ordners (ohne den Ordner selbst), Pfade relativ."""
        status, text = await self._anfrage("PROPFIND", rel, ordner=True, kopf={"Depth": "1",
                                           "Content-Type": "application/xml; charset=utf-8"}, daten=_PROPFIND)
        self._pruefen(status, f"Ordner „{rel or '/'}“ lesen")
        aus = []
        eigen = self.voll(rel).rstrip("/")
        for e in propfind_lesen(text):
            if e["pfad"].rstrip("/") == ("/" + eigen.strip("/")).rstrip("/"):
                continue
            r = self.relativ(e["pfad"])
            if r is None or r == "":
                continue
            aus.append({**e, "rel": r, "name": blatt(r)})
        return aus

    async def erreichbar(self) -> None:
        status, _text = await self._anfrage("PROPFIND", "", ordner=True, kopf={"Depth": "0",
                                            "Content-Type": "application/xml; charset=utf-8"}, daten=_PROPFIND)
        self._pruefen(status, f"Drive-Ordner „{self.wurzel}“")

    async def scannen(self, fortschritt: Callable[[int, int], None] | None = None,
                      pruefen: Callable[[], None] | None = None) -> Knoten:
        """Ganzen Drive-Ordner einlesen (Systemordner wie #recycle, @eaDir und der Duplikate-Ordner bleiben außen vor)."""
        wurzel = neue_wurzel()
        offen: list[str] = [""]
        gesehen = 0
        sem = asyncio.Semaphore(NEBENLAEUFIG)

        async def lesen(rel: str) -> tuple[str, list[dict[str, Any]]]:
            async with sem:
                return rel, await self.liste(rel)

        while offen:
            if pruefen:
                pruefen()  # wirft, wenn abgebrochen werden soll
            jetzt, offen = offen[:NEBENLAEUFIG * 8], offen[NEBENLAEUFIG * 8:]
            for rel, eintraege in await asyncio.gather(*(lesen(r) for r in jetzt)):
                knoten = wurzel.ordner_anlegen(rel) if rel else wurzel
                for e in eintraege:
                    name = e["name"]
                    if e["ordner"]:
                        if name.startswith(SYSTEM_PRAEFIXE) or (not rel and name == QUARANTAENE):
                            continue
                        knoten.kind(name)
                        offen.append(e["rel"])
                    elif not ist_muell(name, False) and not name.startswith("."):
                        knoten.datei_setzen(name, e["groesse"], e["geaendert"])
                gesehen += 1
            if gesehen > MAX_ORDNER:
                raise WebDavFehler(f"Mehr als {MAX_ORDNER} Ordner – bitte einen kleineren Drive-Ordner einstellen.")
            if fortschritt:
                fortschritt(gesehen, gesehen + len(offen))
        return wurzel

    async def pruefsumme(self, rel: str, groesse: int = 0) -> str:
        """SHA-256 über den Inhalt (in Stücken gelesen)."""
        zeit = ZEITLIMIT_S + groesse / (5 * 1024 * 1024)
        summe = hashlib.sha256()
        try:
            async with asyncio.timeout(zeit):
                async with self.session.get(self.url(rel), auth=self._auth()) as antwort:
                    self._pruefen(antwort.status, f"„{rel}“ lesen")
                    async for stueck in antwort.content.iter_chunked(1 << 18):
                        summe.update(stueck)
        except TimeoutError as err:
            raise WebDavFehler(f"„{rel}“ lesen dauert zu lange.") from err
        except (OSError, _ClientError) as err:
            raise WebDavFehler(f"„{rel}“ lesen: {err}") from err
        return summe.hexdigest()

    # -------------------------------------------------- Ändern

    async def ordner_anlegen(self, rel: str) -> bool:
        """Legt den Ordner an (auch fehlende Oberordner). True = neu, False = gab es schon."""
        status, _t = await self._anfrage("MKCOL", rel, ordner=True)
        if status in (200, 201):
            return True
        if status == 405:
            return False
        if status == 409 and eltern_pfad(rel):
            await self.ordner_anlegen(eltern_pfad(rel))
            status, _t = await self._anfrage("MKCOL", rel, ordner=True)
            if status in (200, 201):
                return True
            if status == 405:
                return False
        self._pruefen(status, f"Ordner „{rel}“ anlegen")
        return True

    async def verschieben(self, von: str, nach: str, ordner: bool = False) -> None:
        """Verschieben ohne Überschreiben; fehlt der Zielordner, wird er angelegt."""
        kopf = {"Destination": self.url(nach, ordner), "Overwrite": "F"}
        status, _t = await self._anfrage("MOVE", von, ordner=ordner, kopf=kopf)
        if status == 409 and eltern_pfad(nach):
            await self.ordner_anlegen(eltern_pfad(nach))
            status, _t = await self._anfrage("MOVE", von, ordner=ordner, kopf=kopf)
        self._pruefen(status, f"„{von}“ → „{nach}“")

    async def freier_name(self, ordner: str, name: str) -> str:
        try:
            vorhanden = {e["name"].casefold() for e in await self.liste(ordner)}
        except FehltWebDav:
            return name
        if name.casefold() not in vorhanden:
            return name
        stamm, punkt, ext = name.rpartition(".")
        if not punkt or not stamm or len(ext) > 5:
            stamm, ext, punkt = name, "", ""
        for n in range(2, 10000):
            neu = f"{stamm} ({n}){punkt}{ext}"
            if neu.casefold() not in vorhanden:
                return neu
        raise WebDavFehler(f"Kein freier Name für „{name}“ in „{ordner}“.")

    async def leer_loeschen(self, rel: str) -> tuple[bool, str]:
        """Löscht den Ordner nur, wenn nichts außer Systemmüll darin liegt. Rückgabe (gelöscht, Grund)."""
        if not rel.strip("/"):
            return False, "Hauptordner wird nie gelöscht"
        try:
            inhalt = await self.liste(rel)
        except FehltWebDav:
            return False, "gibt es nicht mehr"
        rest = [e["name"] for e in inhalt if not ist_muell(e["name"], e["ordner"])]
        if rest:
            return False, f"nicht leer ({len(rest)} Einträge, z. B. „{rest[0]}“)"
        status, _t = await self._anfrage("DELETE", rel, ordner=True)
        if status == 404:
            return False, "gibt es nicht mehr"
        self._pruefen(status, f"Ordner „{rel}“ löschen")
        return True, ""

    async def datei_loeschen(self, rel: str) -> None:
        """Löscht genau eine Datei, nie einen Ordner (landet im Papierkorb der NAS, wenn er für den Ordner
        eingeschaltet ist). Vorher wird nachgesehen, ob unter dem Pfad wirklich eine Datei liegt."""
        rel = rel.strip("/")
        eltern, _, name = rel.rpartition("/")
        if not name:
            raise WebDavFehler("Keine Datei angegeben.")
        eintrag = next((e for e in await self.liste(eltern) if e["name"] == name), None)
        if eintrag is None:
            raise FehltWebDav(f"„{rel}“: nicht gefunden.")
        if eintrag["ordner"]:
            raise WebDavFehler(f"„{rel}“ ist ein Ordner – gelöscht werden nur Dateien.")
        status, _t = await self._anfrage("DELETE", rel, ordner=False)
        self._pruefen(status, f"„{rel}“ löschen")

    async def loeschen(self, rel: str) -> None:
        """Löscht einen Ordner samt Inhalt – nur für den Duplikate-Ordner gedacht (landet im Papierkorb der NAS,
        wenn er für den Ordner eingeschaltet ist)."""
        if not rel.strip("/").startswith(QUARANTAENE):
            raise WebDavFehler("Gelöscht wird nur im Duplikate-Ordner.")
        status, _t = await self._anfrage("DELETE", rel, ordner=True)
        if status == 404:
            return
        self._pruefen(status, f"„{rel}“ löschen")
