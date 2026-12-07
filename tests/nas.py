"""Nachgebaute Synology-NAS mit WebDAV im Speicher (PROPFIND, MKCOL, MOVE, DELETE, GET) – wie aiohttp angesprochen."""

from __future__ import annotations

from email.utils import format_datetime
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, unquote, urlsplit


class _Inhalt:
    def __init__(self, daten: bytes) -> None:
        self.daten = daten

    async def iter_chunked(self, n: int) -> Any:
        for i in range(0, len(self.daten), n):
            yield self.daten[i:i + n]


class Antwort:
    def __init__(self, status: int, text: str = "", daten: bytes = b"") -> None:
        self.status = status
        self._text = text
        self.content = _Inhalt(daten)

    async def text(self) -> str:
        return self._text

    async def __aenter__(self) -> Antwort:
        return self

    async def __aexit__(self, *_: Any) -> bool:
        return False


class NAS:
    def __init__(self, basis: str = "https://nas.example:5006") -> None:
        self.basis = basis
        self.ordner: set[str] = {"/", "/home", "/home/Drive"}
        self.dateien: dict[str, bytes] = {}
        self.anfragen: list[tuple[str, str]] = []
        self.fehler: dict[tuple[str, str], int] = {}

    # -------------------------------------------------- Aufbau
    def ordner_anlegen(self, pfad: str) -> None:
        teile = [t for t in pfad.split("/") if t]
        for i in range(1, len(teile) + 1):
            self.ordner.add("/" + "/".join(teile[:i]))

    def datei(self, pfad: str, inhalt: bytes) -> None:
        self.ordner_anlegen(pfad.rpartition("/")[0])
        self.dateien[pfad] = inhalt

    def drive(self, dateien: dict[str, bytes]) -> None:
        for rel, inhalt in dateien.items():
            self.datei("/home/Drive/" + rel, inhalt)

    def rel_dateien(self) -> dict[str, bytes]:
        return {p[len("/home/Drive/"):]: d for p, d in self.dateien.items() if p.startswith("/home/Drive/")}

    def rel_ordner(self) -> set[str]:
        return {p[len("/home/Drive/"):] for p in self.ordner if p.startswith("/home/Drive/")}

    # -------------------------------------------------- Anfragen
    @staticmethod
    def _pfad(url: str) -> str:
        return unquote(urlsplit(url).path).rstrip("/") or "/"

    def _gibt(self, pfad: str) -> bool:
        return pfad in self.ordner or pfad in self.dateien

    def _xml(self, pfad: str) -> str:
        teile = [self._eintrag(pfad)]
        if pfad in self.ordner:
            praefix = pfad.rstrip("/") + "/"
            kinder = {p for p in self.ordner | set(self.dateien) if p.startswith(praefix)
                      and "/" not in p[len(praefix):] and p != pfad}
            teile += [self._eintrag(k) for k in sorted(kinder)]
        return ('<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:">' + "".join(teile)
                + "</D:multistatus>")

    def _eintrag(self, pfad: str) -> str:
        ist_ordner = pfad in self.ordner
        href = quote(pfad + ("/" if ist_ordner and pfad != "/" else ""))
        zeit = format_datetime(datetime(2024, 5, 1, 10, 0, tzinfo=UTC), usegmt=True)
        art = "<D:resourcetype><D:collection/></D:resourcetype>" if ist_ordner else "<D:resourcetype/>"
        laenge = "" if ist_ordner else f"<D:getcontentlength>{len(self.dateien[pfad])}</D:getcontentlength>"
        return (f"<D:response><D:href>{href}</D:href><D:propstat><D:prop>{art}{laenge}"
                f"<D:getlastmodified>{zeit}</D:getlastmodified></D:prop>"
                "<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")

    def request(self, methode: str, url: str, auth: Any = None, data: Any = None,
                headers: dict[str, str] | None = None) -> Antwort:
        pfad = self._pfad(url)
        self.anfragen.append((methode, pfad))
        if (methode, pfad) in self.fehler:
            return Antwort(self.fehler[(methode, pfad)])
        if methode == "PROPFIND":
            return Antwort(207, self._xml(pfad)) if self._gibt(pfad) else Antwort(404)
        if methode == "MKCOL":
            if self._gibt(pfad):
                return Antwort(405)
            if (pfad.rpartition("/")[0] or "/") not in self.ordner:
                return Antwort(409)
            self.ordner.add(pfad)
            return Antwort(201)
        if methode == "MOVE":
            ziel = self._pfad((headers or {})["Destination"])
            if not self._gibt(pfad):
                return Antwort(404)
            if self._gibt(ziel):
                return Antwort(412)
            if (ziel.rpartition("/")[0] or "/") not in self.ordner:
                return Antwort(409)
            if pfad in self.dateien:
                self.dateien[ziel] = self.dateien.pop(pfad)
            else:
                for p in sorted([p for p in self.ordner if p == pfad or p.startswith(pfad + "/")]):
                    self.ordner.discard(p)
                    self.ordner.add(ziel + p[len(pfad):])
                for p in [p for p in self.dateien if p.startswith(pfad + "/")]:
                    self.dateien[ziel + p[len(pfad):]] = self.dateien.pop(p)
            return Antwort(201)
        if methode == "DELETE":
            if not self._gibt(pfad):
                return Antwort(404)
            self.ordner -= {p for p in self.ordner if p == pfad or p.startswith(pfad + "/")}
            for p in [p for p in self.dateien if p == pfad or p.startswith(pfad + "/")]:
                del self.dateien[p]
            return Antwort(204)
        return Antwort(405)

    def get(self, url: str, auth: Any = None) -> Antwort:
        pfad = self._pfad(url)
        self.anfragen.append(("GET", pfad))
        if pfad not in self.dateien:
            return Antwort(404)
        return Antwort(200, daten=self.dateien[pfad])
