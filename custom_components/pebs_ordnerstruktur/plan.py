"""Auflösen und Umbauen planen (Synology Drive): aus Auswahl, Ordnerbaum und Prüfsummen wird eine Liste von Schritten.

Reine Logik ohne Home Assistant. Zwei Arten von Plänen:

    planen()        vorhandene Ordner in die neue Struktur auflösen („Vorhandenes auflösen“) – je Ordner
                    zusammen, unterordner, je_datei oder bleibt („so lassen“: der Ordner bleibt, wie und wo er ist,
                    auch wenn ein Oberordner aufgelöst wird); das Ziel darf auch ein neuer Ordner außerhalb der
                    Struktur sein. Einzelne Dateien können ein festes Ziel haben (``dateien`` je Quelle, z. B. von
                    Claude im Chat eingeordnet) – das gilt vor der Regel und auch, wenn ihr Ordner als Ganzes wandert
    umbau_planen()  einzelne Ordner umbenennen oder verschieben („Umbenennen oder verschieben“) – unabhängig von der
                    Struktur; gibt es das Ziel schon, wird zusammengeführt

Schritte:

    {"op": "ordner", "pfad": p}                                    Ordner anlegen
    {"op": "verschieben", "von": a, "nach": b, "ordner": bool, "dateien": n, "bytes": n}
    {"op": "duplikat", "von": a, "nach": q, "behalten": k, "bytes": n}   in den Duplikate-Ordner (_Duplikate/<Zeit>/…)
    {"op": "aufraeumen", "pfad": p}                                alten Ordner löschen – nur, wenn er leer ist

Geplant wird auf einem nachgebildeten Dateisystem: Was ein Schritt verschiebt, liegt für die folgenden Schritte schon
am neuen Ort. Ordner, die es im Ziel noch nicht gibt, wandern als Ganzes (ein Schritt, Synology Drive benennt nur
um); sonst werden sie zusammengeführt. Gleichnamige Dateien mit anderem Inhalt bekommen „ (2)“ angehängt.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

from .baum import Datei, Knoten, blatt, eltern_pfad, liegt_in, tiefe, verbinden
from .ordnung import AUFFANG, DRIVE, MUELL_DATEIEN, QUARANTAENE, UNSORTIERT, Einordnung, ohne_endung
from .vorschlag import Inhalt, entscheiden, ist_system, oberste, struktur_index, ziel_fuer

KOPIE = re.compile(r"(?i)(?:\bkopie\b|\bcopy\b|\bduplikat|\(\d+\)\s*$|\s\d\s*$)")
WURZEL_DATEIEN = "."
MAX_PRUEF_BYTES = 4 * 1024**3  # größere Dateien werden nicht auf Duplikate geprüft


class PlanFehler(Exception):
    """Die Auswahl lässt sich so nicht planen."""


# ---------------------------------------------------------------- nachgebildetes Dateisystem

class VirtFS:
    """Was nach den geplanten Schritten wo liegt – Pfade ohne Rücksicht auf Groß- und Kleinschreibung."""

    def __init__(self) -> None:
        self.art: dict[str, str] = {"": "d"}
        self.echt: dict[str, str] = {"": ""}
        self.groesse: dict[str, int] = {}
        self.kinder: dict[str, set[str]] = defaultdict(set)

    @classmethod
    def aus_baum(cls, wurzel: Knoten) -> VirtFS:
        fs = cls()
        for k in wurzel.alle_ordner():
            fs.hinzu(k.pfad, "d")
        for pfad, d in wurzel.alle_dateien():
            fs.hinzu(pfad, "f", d.groesse)
        return fs

    def hinzu(self, pfad: str, art: str, groesse: int = 0) -> None:
        cf = pfad.casefold()
        if cf in self.art:
            return
        self.art[cf] = art
        self.echt[cf] = pfad
        if art == "f":
            self.groesse[cf] = groesse
        self.kinder[eltern_pfad(pfad).casefold()].add(cf)

    def gibt(self, pfad: str) -> str | None:
        return self.art.get(pfad.casefold())

    def echter_pfad(self, pfad: str) -> str:
        return self.echt.get(pfad.casefold(), pfad)

    def namen_in(self, ordner: str) -> set[str]:
        return {blatt(c) for c in self.kinder.get(ordner.casefold(), set())}

    def teilbaum(self, pfad: str) -> list[str]:
        aus, stapel = [], [pfad.casefold()]
        while stapel:
            c = stapel.pop()
            if c not in self.art:
                continue
            aus.append(c)
            stapel.extend(self.kinder.get(c, ()))
        return aus

    def zaehlen(self, pfad: str) -> tuple[int, int]:
        dateien = [c for c in self.teilbaum(pfad) if self.art.get(c) == "f"]
        return len(dateien), sum(self.groesse.get(c, 0) for c in dateien)

    def schreibweise(self, alt: str, neu: str) -> None:
        """Nur die Groß-/Kleinschreibung ändert sich: echte Namen im Teilbaum anpassen."""
        alt_echt = self.echter_pfad(alt)
        for c in self.teilbaum(alt):
            self.echt[c] = neu + self.echt[c][len(alt_echt):]

    def verschieben(self, von: str, nach: str) -> None:
        teil = sorted(self.teilbaum(von), key=lambda c: c.count("/"))
        von_echt = self.echter_pfad(von)
        for c in teil:
            rest = self.echt[c][len(von_echt):]
            self.hinzu(nach + rest, self.art[c], self.groesse.get(c, 0))
        for c in reversed(teil):
            self.kinder[eltern_pfad(c)].discard(c)
            self.art.pop(c, None)
            self.echt.pop(c, None)
            self.groesse.pop(c, None)
            self.kinder.pop(c, None)


# ---------------------------------------------------------------- Auswahl lesen

def _quelle_knoten(wurzel: Knoten, quelle: str) -> Knoten | None:
    if quelle == WURZEL_DATEIEN:
        return wurzel
    return wurzel.finden(quelle)


def feste_ordner(auswahl: list[dict[str, Any]]) -> set[str]:
    """Ordner, die bleiben sollen („so lassen“) – klein geschrieben."""
    return {a["quelle"].casefold() for a in auswahl if a.get("art") == "bleibt" and a["quelle"] != WURZEL_DATEIEN}


def _fest_in(quelle: str, fest: set[str]) -> set[str]:
    """Feste Ordner unterhalb von ``quelle`` – nur sie schützen etwas, wenn ``quelle`` aufgelöst wird."""
    cf = quelle.casefold() + "/"
    return {f for f in fest if f.startswith(cf)}


def _geschuetzt(pfad: str, fest: set[str]) -> bool:
    cf = pfad.casefold()
    return any(cf == f or cf.startswith(f + "/") for f in fest)


def quellen_dateien(wurzel: Knoten, auswahl: list[dict[str, Any]]) -> dict[str, Datei]:
    """Dateien, die beim Auflösen wandern (ohne die Ordner, die bleiben sollen)."""
    fest = feste_ordner(auswahl)
    aus: dict[str, Datei] = {}
    for a in auswahl:
        if a.get("art") == "bleibt":
            continue
        k = _quelle_knoten(wurzel, a["quelle"])
        if k is None:
            continue
        if a["quelle"] == WURZEL_DATEIEN:
            aus.update({verbinden(k.pfad, d.name): d for d in k.dateien.values()})
        else:
            hier = _fest_in(a["quelle"], fest)
            aus.update({p: d for p, d in _sichtbare_dateien(k) if not _geschuetzt(p, hier)})
    return aus


def _muell(name: str, ordner: bool) -> bool:
    """Systemmüll, der einen Ordner nicht „voll“ macht (wie beim Löschen auf dem WebDAV-Server)."""
    n = name.casefold()
    if ordner:
        return n == "@eadir"
    return n in MUELL_DATEIEN or n.startswith("._") or n.startswith(".~lock")


def leere_ordner(wurzel: Knoten, schutz: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Ordner ohne eine einzige Datei – auch nicht in Unterordnern (Systemmüll zählt nicht); tiefste zuerst.

    Nie die Wurzel, nie System- und Duplikate-Ordner samt Inhalt, nie die Ordner in ``schutz`` selbst (z. B. der
    Eingang, den peBs Assistent beobachtet) – deren leere Unterordner schon. Ein geschützter Ordner zählt für seine
    Oberordner als Inhalt."""
    schutz_cf = {s.casefold().strip("/") for s in schutz}
    aus: list[str] = []

    def leer(k: Knoten) -> bool:
        ist_leer = not any(not _muell(d.name, False) for d in k.dateien.values())
        for kind in k.ordner.values():
            if _muell(kind.name, True):
                continue
            if ist_system(kind.name):
                ist_leer = False  # Papierkorb, Duplikate, versteckte Ordner: Inhalt, der bleibt
                continue
            if not leer(kind):
                ist_leer = False
        if not k.pfad:
            return ist_leer
        if k.pfad.casefold() in schutz_cf:
            return False
        if ist_leer:
            aus.append(k.pfad)
        return ist_leer

    leer(wurzel)
    return sorted(aus, key=lambda p: (-tiefe(p), p.casefold()))


def _sichtbare_dateien(k: Knoten) -> Iterator[tuple[str, Datei]]:
    for d in k.dateien.values():
        yield verbinden(k.pfad, d.name), d
    for kind in k.ordner.values():
        if not ist_system(kind.name):
            yield from _sichtbare_dateien(kind)


def ziel_dateien(wurzel: Knoten, struktur: list[dict[str, Any]], zusatz: list[str] | None = None
                 ) -> dict[str, Datei]:
    """Dateien der neuen Struktur – und der Ordner in ``zusatz`` (selbst gewählte Ziele außerhalb der Struktur)."""
    top = oberste(struktur)
    aus: dict[str, Datei] = {}
    for name, k in wurzel.ordner.items():
        if name.casefold() in top:
            aus.update(dict(_sichtbare_dateien(k)))
    for pfad in zusatz or []:
        k = wurzel.finden(pfad) if pfad else None
        if k is not None and k is not wurzel:
            aus.update(dict(_sichtbare_dateien(k)))
    return aus


def pruefkandidaten(quellen: dict[str, Datei], ziele: dict[str, Datei], max_bytes: int = MAX_PRUEF_BYTES
                    ) -> list[str]:
    """Dateien, deren Größe mehrfach vorkommt (mindestens eine davon soll aufgelöst werden) – nur die brauchen eine
    Prüfsumme."""
    nach_groesse: dict[int, list[str]] = defaultdict(list)
    for pfad, d in {**ziele, **quellen}.items():
        if 0 < d.groesse <= max_bytes:
            nach_groesse[d.groesse].append(pfad)
    aus: list[str] = []
    for pfade in nach_groesse.values():
        if len(pfade) > 1 and any(p in quellen for p in pfade):
            aus.extend(sorted(pfade))
    return aus


def _rang(pfad: str, d: Datei, ist_ziel: bool) -> tuple[Any, ...]:
    return (0 if ist_ziel else 1, 1 if KOPIE.search(ohne_endung(d.name)) else 0, d.geaendert or "9999",
            len(pfad), pfad.casefold())


def duplikate_bestimmen(quellen: dict[str, Datei], ziele: dict[str, Datei], pruefsummen: dict[str, str]
                        ) -> dict[str, str]:
    """Duplikat (aus den aufzulösenden Ordnern) → Datei, die bleibt. Gleich = gleiche Größe und Prüfsumme."""
    gruppen: dict[tuple[int, str], list[str]] = defaultdict(list)
    alle = {**ziele, **quellen}
    for pfad, summe in pruefsummen.items():
        d = alle.get(pfad)
        if d and summe:
            gruppen[(d.groesse, summe)].append(pfad)
    aus: dict[str, str] = {}
    for pfade in gruppen.values():
        if len(pfade) < 2:
            continue
        bleibt = min(pfade, key=lambda p: _rang(p, alle[p], p in ziele and p not in quellen))
        for p in pfade:
            if p != bleibt and p in quellen:
                aus[p] = bleibt
    return aus


# ---------------------------------------------------------------- Planen

class Planer:
    def __init__(self, wurzel: Knoten, struktur: list[dict[str, Any]], einordnungen: dict[str, Einordnung],
                 duplikate: dict[str, str], zeit: str) -> None:
        self.wurzel = wurzel
        self.idx = struktur_index(struktur)
        self.top = oberste(struktur)
        # Unklares nach „00 Eingang/_Unsortiert“ (nicht direkt in den Eingang – den beobachtet peBs Assistent)
        self.auffang = verbinden(self.idx.get((AUFFANG, None)) or "00 Eingang", UNSORTIERT)
        self.ein = einordnungen
        self.dup = duplikate
        self.fs = VirtFS.aus_baum(wurzel)
        self.inhalt = Inhalt(wurzel, einordnungen)
        self.quarantaene = verbinden(QUARANTAENE, zeit)
        self.ops: list[dict[str, Any]] = []
        self.umbenannt: list[dict[str, str]] = []
        self.hinweise: list[str] = []
        self._quelle: dict[str, Any] | None = None
        self.quellen: list[dict[str, Any]] = []
        self.fest: set[str] = set()  # feste Ordner („so lassen“) unterhalb der Quelle, die gerade aufgelöst wird
        self.feste_dateien: dict[str, str] = {}  # Datei (casefold) → festes Ziel aus ``dateien`` der Auswahl

    # -------------------------------------------------- Grundschritte

    def _ordner_sicherstellen(self, pfad: str) -> None:
        teile = [t for t in pfad.split("/") if t]
        for i in range(1, len(teile) + 1):
            p = "/".join(teile[:i])
            art = self.fs.gibt(p)
            if art == "d":
                continue
            if art == "f":
                raise PlanFehler(f"„{p}“ ist eine Datei – dort kann kein Ordner entstehen.")
            echt = verbinden(self.fs.echter_pfad(eltern_pfad(p)), teile[i - 1]) if i > 1 else teile[0]
            self.ops.append({"op": "ordner", "pfad": echt})
            self.fs.hinzu(echt, "d")

    def _frei(self, ordner: str, name: str) -> str:
        vorhanden = {n.casefold() for n in self.fs.namen_in(ordner)}
        if name.casefold() not in vorhanden:
            return name
        stamm = ohne_endung(name)
        ext = name[len(stamm):]
        for n in range(2, 10000):
            neu = f"{stamm} ({n}){ext}"
            if neu.casefold() not in vorhanden:
                return neu
        raise PlanFehler(f"Kein freier Name für „{name}“ in „{ordner}“.")

    def _zaehlen(self, ziel: str, dateien: int, bytes_: int = 0) -> None:
        if self._quelle is None:
            return
        self._quelle["dateien"] += dateien
        self._quelle["bytes"] += bytes_
        self._quelle["ziele"][ziel] += dateien

    def _duplikat(self, pfad: str) -> None:
        if not self.fs.gibt(pfad):
            return
        nach = verbinden(self.quarantaene, pfad)
        self._ordner_sicherstellen(eltern_pfad(nach))
        groesse = self.fs.groesse.get(pfad.casefold(), 0)
        self.ops.append({"op": "duplikat", "von": self.fs.echter_pfad(pfad), "nach": nach,
                         "behalten": self.dup[pfad], "bytes": groesse})
        self.fs.verschieben(pfad, nach)
        if self._quelle is not None:
            self._quelle["duplikate"] += 1

    def _datei(self, pfad: str, d: Datei, zielordner: str) -> None:
        if not self.fs.gibt(pfad):
            return
        if pfad in self.dup:
            self._duplikat(pfad)
            return
        self._ordner_sicherstellen(zielordner)
        zielordner = self.fs.echter_pfad(zielordner)
        if eltern_pfad(pfad).casefold() == zielordner.casefold():
            return  # liegt schon dort
        name = self._frei(zielordner, d.name)
        nach = verbinden(zielordner, name)
        self.ops.append({"op": "verschieben", "von": pfad, "nach": nach, "ordner": False, "dateien": 1,
                         "bytes": d.groesse, **({"umbenannt": True} if name != d.name else {})})
        if name != d.name:
            self.umbenannt.append({"von": pfad, "nach": nach})
        self.fs.verschieben(pfad, nach)
        self._zaehlen(zielordner, 1, d.groesse)

    def _duplikate_raus(self, k: Knoten) -> None:
        for pfad, _d in _sichtbare_dateien(k):
            if pfad in self.dup and self.fs.gibt(pfad):
                self._duplikat(pfad)

    # -------------------------------------------------- „so lassen“

    def _ist_fest(self, pfad: str) -> bool:
        """Soll ``pfad`` bleiben (oder liegt er in einem Ordner, der bleiben soll)?"""
        return _geschuetzt(pfad, self.fest)

    def _hat_feste(self, pfad: str) -> bool:
        """Liegt unter ``pfad`` ein Ordner, der bleiben soll?"""
        return bool(_fest_in(pfad, self.fest))

    def _aufraeumen(self, pfad: str) -> None:
        """Alten Ordner zum Löschen vormerken – nicht, wenn darin etwas bleiben soll."""
        if not self._ist_fest(pfad) and not self._hat_feste(pfad):
            self.ops.append({"op": "aufraeumen", "pfad": pfad})

    def _ohne_feste(self, k: Knoten, ziel: str) -> None:
        """Wie „als Ganzes“, aber in ``k`` soll etwas bleiben: das Ziel anlegen und alles andere einzeln hinüber –
        ``k`` bleibt mit dem, was bleiben soll, stehen."""
        rest = [p for p, _d in _sichtbare_dateien(k) if self.fs.gibt(p) and not self._ist_fest(p)]
        if not rest:
            return
        if self.fs.gibt(ziel) == "f":
            ziel = verbinden(eltern_pfad(ziel), self._frei(eltern_pfad(ziel), blatt(ziel)))
        self._ordner_sicherstellen(ziel)
        ziel = self.fs.echter_pfad(ziel)
        for d in k.dateien.values():
            pfad = verbinden(k.pfad, d.name)
            self._datei(pfad, d, self._festes_ziel(pfad) or ziel)
        for kind in k.ordner.values():
            if ist_system(kind.name) or not self.fs.gibt(kind.pfad) or self._ist_fest(kind.pfad):
                continue
            self._als_ganzes(kind, verbinden(ziel, kind.name))

    def _als_ganzes(self, k: Knoten, ziel: str) -> None:
        """Ordner samt Inhalt nach ``ziel`` – als ein Schritt, wenn es dort noch keinen gleichnamigen Ordner gibt."""
        if not self.fs.gibt(k.pfad) or self._ist_fest(k.pfad):
            return
        if self._hat_feste(k.pfad):
            self._ohne_feste(k, ziel)
            return
        self._feste_dateien_raus(k)
        self._duplikate_raus(k)
        dateien, bytes_ = self.fs.zaehlen(k.pfad)
        if dateien == 0:
            # nur leere Ordner übrig: von unten nach oben löschen (jeweils nur, wenn wirklich leer)
            leer = [self.fs.echt[c] for c in self.fs.teilbaum(k.pfad) if self.fs.art.get(c) == "d"]
            for p in sorted(leer, key=lambda x: -tiefe(x)):
                self.ops.append({"op": "aufraeumen", "pfad": p})
            return
        art = self.fs.gibt(ziel)
        if art == "f":
            ziel = verbinden(eltern_pfad(ziel), self._frei(eltern_pfad(ziel), blatt(ziel)))
            art = None
        if art is None:
            self._ordner_sicherstellen(eltern_pfad(ziel))
            ziel = verbinden(self.fs.echter_pfad(eltern_pfad(ziel)), blatt(ziel))
            self.ops.append({"op": "verschieben", "von": k.pfad, "nach": ziel, "ordner": True, "dateien": dateien,
                             "bytes": bytes_})
            self.fs.verschieben(k.pfad, ziel)
            self._zaehlen(ziel, dateien, bytes_)
            return
        self._zusammenfuehren(k, self.fs.echter_pfad(ziel))
        self._aufraeumen(k.pfad)

    def _festes_ziel(self, pfad: str) -> str | None:
        return self.feste_dateien.get(pfad.casefold()) if self.feste_dateien else None

    def _feste_dateien_raus(self, k: Knoten) -> None:
        """Dateien mit festem Ziel vorab an ihren Platz – der Rest des Ordners kann danach als Ganzes wandern."""
        if not self.feste_dateien:
            return
        for pfad, d in list(_sichtbare_dateien(k)):
            z = self._festes_ziel(pfad)
            if z and self.fs.gibt(pfad) and not self._ist_fest(pfad):
                self._datei(pfad, d, z)

    def _innerhalb(self, kandidat: str | None, ziel: str) -> bool:
        """Liegt ``kandidat`` (Ordner der Struktur) unterhalb von ``ziel``? Dann darf er Inhalte verfeinert aufnehmen."""
        return bool(kandidat) and kandidat.casefold() != ziel.casefold() and liegt_in(kandidat, ziel)

    def _entscheiden(self, kind: Knoten) -> dict[str, Any]:
        return entscheiden(kind.name, [x.name for x in kind.vorfahren()], self.inhalt.kat.get(kind.pfad, Counter()),
                           self.inhalt.unter.get(kind.pfad, Counter()), self.inhalt.jahr.get(kind.pfad, Counter()),
                           self.inhalt.gesamt.get(kind.pfad, 0), self.idx, DRIVE)

    def _zusammenfuehren(self, k: Knoten, ziel: str) -> None:
        """Inhalt von ``k`` direkt nach ``ziel``. Was eindeutig in einen Unterordner des Ziels gehört, kommt dorthin
        („Kinder/Schule“ → „08 Familie/Schule & Kita“); andere Unterordner wandern mit ihrem Namen mit."""
        if self._ist_fest(k.pfad):
            return
        self._ordner_sicherstellen(ziel)
        for d in k.dateien.values():
            pfad = verbinden(k.pfad, d.name)
            fest = self._festes_ziel(pfad)
            if fest:
                self._datei(pfad, d, fest)
                continue
            e = self.ein.get(pfad)
            fein, _u = ziel_fuer(self.idx, e.kat, e.unter, e.jahr) if e and e.kat else (None, None)
            self._datei(pfad, d, fein if self._innerhalb(fein, ziel) else ziel)
        for kind in k.ordner.values():
            if ist_system(kind.name) or not self.fs.gibt(kind.pfad) or self._ist_fest(kind.pfad):
                continue
            v = self._entscheiden(kind)
            if v["sicherheit"] == "sicher" and self._innerhalb(v["ziel"], ziel):
                if v["art"] == "zusammen":
                    self._zusammenfuehren(kind, v["ziel"])
                    self._aufraeumen(kind.pfad)
                else:
                    self._als_ganzes(kind, verbinden(v["ziel"], kind.name))
                continue
            self._als_ganzes(kind, verbinden(ziel, kind.name))

    def _je_datei(self, k: Knoten, auffang: str, nur_dateien: bool = False) -> None:
        """Jede Datei und jeden Unterordner einzeln einordnen; Unklares nach ``auffang`` (mit gleichem Aufbau)."""
        if self._ist_fest(k.pfad):
            return
        for d in k.dateien.values():
            pfad = verbinden(k.pfad, d.name)
            fest = self._festes_ziel(pfad)
            if fest:
                self._datei(pfad, d, fest)
                continue
            e = self.ein.get(pfad)
            ziel, _u = ziel_fuer(self.idx, e.kat, e.unter, e.jahr) if e and e.kat else (None, None)
            self._datei(pfad, d, ziel or auffang)
        if nur_dateien:
            return
        for kind in k.ordner.values():
            if ist_system(kind.name) or not self.fs.gibt(kind.pfad) or self._ist_fest(kind.pfad):
                continue
            v = self._entscheiden(kind)
            if v["ziel"] is None:
                self._je_datei(kind, verbinden(auffang, kind.name))
                self._aufraeumen(kind.pfad)
            elif v["art"] == "zusammen":
                self._zusammenfuehren(kind, v["ziel"])
                self._aufraeumen(kind.pfad)
            else:
                self._als_ganzes(kind, verbinden(v["ziel"], kind.name))

    # -------------------------------------------------- Auswahl abarbeiten

    def planen(self, auswahl: list[dict[str, Any]]) -> dict[str, Any]:
        top = self.top
        alle_festen = feste_ordner(auswahl)
        aktiv = [a for a in auswahl if a.get("art") != "bleibt"]
        self.feste_dateien = {str(p).casefold(): z for a in aktiv for p, z in (a.get("dateien") or {}).items() if z}
        reihe = sorted(aktiv, key=lambda a: (-tiefe(a["quelle"]) if a["quelle"] != WURZEL_DATEIEN else 99,
                                             a["quelle"].casefold()))
        for a in reihe:
            quelle, ziel, art = a["quelle"], a.get("ziel") or None, a.get("art") or "je_datei"
            k = _quelle_knoten(self.wurzel, quelle)
            if k is None or (quelle != WURZEL_DATEIEN and not self.fs.gibt(quelle)):
                self.hinweise.append(f"„{quelle}“ gibt es nicht mehr – übersprungen.")
                continue
            if quelle != WURZEL_DATEIEN and quelle.split("/")[0].casefold() in top:
                self.hinweise.append(f"„{quelle}“ gehört zur neuen Struktur – übersprungen.")
                continue
            if ziel and quelle != WURZEL_DATEIEN and liegt_in(ziel, quelle):
                self.hinweise.append(f"Ziel „{ziel}“ liegt in „{quelle}“ – übersprungen.")
                continue
            self._quelle = {"quelle": quelle, "ziel": ziel, "art": art, "dateien": 0, "bytes": 0, "duplikate": 0,
                            "ziele": Counter()}
            # was bleiben soll, schützt nur innerhalb dieser Quelle (eine Auswahl darin wird trotzdem aufgelöst)
            self.fest = _fest_in(quelle, alle_festen) if quelle != WURZEL_DATEIEN else set()
            try:
                if quelle == WURZEL_DATEIEN:
                    self._je_datei(k, self.auffang, nur_dateien=True)
                elif art == "unterordner" and ziel:
                    self._als_ganzes(k, verbinden(ziel, k.name))
                elif art == "zusammen" and ziel:
                    self._zusammenfuehren(k, ziel)
                    self._aufraeumen(k.pfad)
                else:
                    self._je_datei(k, verbinden(self.auffang, k.name))
                    self._aufraeumen(k.pfad)
            except PlanFehler as err:
                self.hinweise.append(f"„{quelle}“: {err} – nicht weiter aufgelöst.")
            self.fest = set()
            q = self._quelle
            q["ziele"] = [{"pfad": p, "dateien": n} for p, n in q["ziele"].most_common()]
            self.quellen.append(q)
            self._quelle = None
        # „so lassen“ in einem gewählten Oberordner: in der Vorschau zeigen, dass es bleibt
        for a in auswahl:
            if a.get("art") == "bleibt" and any(
                    b["quelle"] != WURZEL_DATEIEN and a["quelle"].casefold() != b["quelle"].casefold()
                    and liegt_in(a["quelle"], b["quelle"]) for b in aktiv):
                self.quellen.append({"quelle": a["quelle"], "ziel": None, "art": "bleibt", "dateien": 0, "bytes": 0,
                                     "duplikate": 0, "ziele": []})
        return self._ergebnis()

    # -------------------------------------------------- Umbenennen und verschieben

    def _ordner_hinueber(self, von: str, nach: str) -> None:
        """Ordner samt Inhalt in einem Schritt nach ``nach`` (dort gibt es ihn noch nicht)."""
        for c in [c for c in self.fs.teilbaum(von) if self.fs.art.get(c) == "f"]:
            pfad = self.fs.echt[c]
            if pfad in self.dup:
                self._duplikat(pfad)
        dateien, bytes_ = self.fs.zaehlen(von)
        self.ops.append({"op": "verschieben", "von": von, "nach": nach, "ordner": True, "dateien": dateien,
                         "bytes": bytes_})
        self.fs.verschieben(von, nach)
        self._zaehlen(nach, dateien, bytes_)

    def _mischen(self, von: str, nach: str) -> None:
        """Inhalt von ``von`` (so, wie er gerade liegt) in den vorhandenen Ordner ``nach``: Dateien einzeln (Duplikate
        aussortiert, gleiche Namen mit „ (2)“), Unterordner als Ganzes – oder, gibt es sie dort schon, ebenso
        gemischt. Danach ist ``von`` leer und wird gelöscht."""
        for c in sorted(self.fs.kinder.get(von.casefold(), set())):
            pfad = self.fs.echt.get(c)
            if pfad is None:
                continue
            name = blatt(pfad)
            if self.fs.art.get(c) == "f":
                self._datei(pfad, Datei(name, self.fs.groesse.get(c, 0)), nach)
                continue
            ziel = verbinden(nach, name)
            art = self.fs.gibt(ziel)
            if art == "d":
                self._mischen(pfad, self.fs.echter_pfad(ziel))
                continue
            if art == "f":
                ziel = verbinden(nach, self._frei(nach, name))
            self._ordner_hinueber(pfad, ziel)
        self.ops.append({"op": "aufraeumen", "pfad": von})

    def umbauen(self, auftraege: list[dict[str, Any]]) -> dict[str, Any]:
        """Aufträge {quelle, ziel}: ``ziel`` ist der neue vollständige Pfad des Ordners. Tiefste Ordner zuerst."""
        reihe = sorted(auftraege, key=lambda a: (-tiefe(a["quelle"]), a["quelle"].casefold()))
        for a in reihe:
            quelle, ziel = a["quelle"], a["ziel"]
            if self.fs.gibt(quelle) != "d":
                self.hinweise.append(f"„{quelle}“ gibt es nicht mehr – übersprungen.")
                continue
            quelle = self.fs.echter_pfad(quelle)
            if not ziel or ziel == quelle:
                continue
            gleich = ziel.casefold() == quelle.casefold()
            if not gleich and liegt_in(ziel, quelle):
                self.hinweise.append(f"„{ziel}“ liegt in „{quelle}“ selbst – übersprungen.")
                continue
            if liegt_in(ziel, QUARANTAENE):
                self.hinweise.append(f"„{ziel}“ liegt im Duplikate-Ordner – übersprungen.")
                continue
            vorhanden = None if gleich else self.fs.gibt(ziel)
            if vorhanden == "f":
                self.hinweise.append(f"Am Ziel „{ziel}“ liegt eine Datei – „{quelle}“ übersprungen.")
                continue
            self._quelle = {"quelle": quelle, "ziel": ziel, "art": "", "dateien": 0, "bytes": 0, "duplikate": 0,
                            "ziele": Counter()}
            try:
                self._umbau_schritt(quelle, ziel, gleich, vorhanden)
            except PlanFehler as err:
                self.hinweise.append(f"„{quelle}“: {err} – übersprungen.")
                self._quelle = None
                continue
            q = self._quelle
            q["ziele"] = [{"pfad": p, "dateien": n} for p, n in q["ziele"].most_common()]
            self.quellen.append(q)
            self._quelle = None
        return self._ergebnis()

    def _umbau_schritt(self, quelle: str, ziel: str, gleich: bool, vorhanden: str | None) -> None:
        q = self._quelle
        assert q is not None
        if gleich:
            # nur die Groß-/Kleinschreibung ändert sich
            dateien, bytes_ = self.fs.zaehlen(quelle)
            self.ops.append({"op": "verschieben", "von": quelle, "nach": ziel, "ordner": True, "dateien": dateien,
                             "bytes": bytes_})
            self.fs.schreibweise(quelle, ziel)
            self._zaehlen(ziel, dateien, bytes_)
            q["art"] = "umbenennen"
        elif vorhanden is None:
            self._ordner_sicherstellen(eltern_pfad(ziel))
            ziel = verbinden(self.fs.echter_pfad(eltern_pfad(ziel)), blatt(ziel))
            q["ziel"] = ziel
            self._ordner_hinueber(quelle, ziel)
            q["art"] = "umbenennen" if eltern_pfad(quelle).casefold() == eltern_pfad(ziel).casefold() else "verschieben"
        else:
            ziel = self.fs.echter_pfad(ziel)
            q["ziel"] = ziel
            self._mischen(quelle, ziel)
            q["art"] = "zusammenfuehren"

    def _verbleib(self, pfad: str) -> str:
        for op in self.ops:
            if op["op"] in ("verschieben", "duplikat") and liegt_in(pfad, op["von"]):
                pfad = op["nach"] + pfad[len(op["von"]):]
        return pfad

    def _ergebnis(self) -> dict[str, Any]:
        ziele: Counter[str] = Counter()
        for q in self.quellen:
            for z in q["ziele"]:
                ziele[z["pfad"]] += z["dateien"]
        duplikate = [{"von": op["von"], "behalten": self._verbleib(op["behalten"]), "groesse": op["bytes"]}
                     for op in self.ops if op["op"] == "duplikat"]
        zahlen = {
            "schritte": len(self.ops),
            "dateien": sum(op["dateien"] for op in self.ops if op["op"] == "verschieben"),
            "bytes": sum(op["bytes"] for op in self.ops if op["op"] == "verschieben"),
            "ordner_ganz": sum(1 for op in self.ops if op["op"] == "verschieben" and op["ordner"]),
            "duplikate": len(duplikate),
            "duplikat_bytes": sum(d["groesse"] for d in duplikate),
            "umbenannt": len(self.umbenannt),
            "neue_ordner": sum(1 for op in self.ops if op["op"] == "ordner"
                               and not liegt_in(op["pfad"], QUARANTAENE)),
            "aufgeloest": sum(1 for op in self.ops if op["op"] == "aufraeumen"),
        }
        return {"ops": self.ops, "quellen": self.quellen,
                "ziele": [{"pfad": p, "dateien": n} for p, n in ziele.most_common()],
                "duplikate": duplikate, "umbenannt": self.umbenannt, "zahlen": zahlen, "hinweise": self.hinweise,
                "quarantaene": self.quarantaene}


def eigene_ziele(auswahl: list[dict[str, Any]]) -> list[str]:
    """Ziele der Auswahl (auch selbst gewählte außerhalb der Struktur und feste Ziele einzelner Dateien) – dort wird
    auf Duplikate geprüft."""
    ziele = {a["ziel"] for a in auswahl if a.get("ziel") and a.get("art") in ("zusammen", "unterordner")}
    ziele |= {z for a in auswahl if a.get("art") != "bleibt" for z in (a.get("dateien") or {}).values() if z}
    return sorted(ziele)


def planen(wurzel: Knoten, struktur: list[dict[str, Any]], einordnungen: dict[str, Einordnung],
           auswahl: list[dict[str, Any]], pruefsummen: dict[str, str], zeit: str) -> dict[str, Any]:
    """Ganzer Plan: Duplikate aus den Prüfsummen bestimmen, dann die Auswahl abarbeiten."""
    quellen = quellen_dateien(wurzel, auswahl)
    ziele = ziel_dateien(wurzel, struktur, eigene_ziele(auswahl))
    duplikate = duplikate_bestimmen(quellen, ziele, pruefsummen)
    return Planer(wurzel, struktur, einordnungen, duplikate, zeit).planen(auswahl)


def umbau_dateien(wurzel: Knoten, auftraege: list[dict[str, Any]]) -> tuple[dict[str, Datei], dict[str, Datei]]:
    """Quell- und Zieldateien der Aufträge, bei denen es das Ziel schon gibt – nur dort kann es Duplikate geben."""
    quellen: dict[str, Datei] = {}
    ziele: dict[str, Datei] = {}
    for a in auftraege:
        if not a.get("ziel") or a["ziel"].casefold() == a["quelle"].casefold() or liegt_in(a["ziel"], a["quelle"]):
            continue
        k = wurzel.finden(a["quelle"])
        z = wurzel.finden(a["ziel"])
        if k is None or z is None or k is wurzel or z is wurzel:
            continue
        quellen.update(dict(_sichtbare_dateien(k)))
        ziele.update(dict(_sichtbare_dateien(z)))
    return quellen, ziele


def umbau_planen(wurzel: Knoten, auftraege: list[dict[str, Any]], pruefsummen: dict[str, str], zeit: str
                 ) -> dict[str, Any]:
    """Ordner umbenennen oder verschieben: gibt es das Ziel noch nicht, wandert der Ordner in einem Schritt;
    sonst wird zusammengeführt (Duplikate in den Duplikate-Ordner)."""
    quellen, ziele = umbau_dateien(wurzel, auftraege)
    duplikate = duplikate_bestimmen(quellen, {p: d for p, d in ziele.items() if p not in quellen}, pruefsummen)
    return Planer(wurzel, [], {}, duplikate, zeit).umbauen(auftraege)


def umkehren(protokoll: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Schritte, die einen Lauf rückgängig machen – in umgekehrter Reihenfolge.

    Verschobenes wandert zurück (gelöschte alte Ordner entstehen dabei neu), angelegte Ordner werden wieder gelöscht,
    wenn sie danach leer sind.
    """
    aus: list[dict[str, Any]] = []
    for e in reversed(protokoll):
        if not e.get("ok"):
            continue
        if e["op"] in ("verschieben", "duplikat"):
            aus.append({"op": "zurueck", "von": e["nach"], "nach": e["von"], "ordner": bool(e.get("ordner"))})
        elif e["op"] == "ordner" and e.get("neu", True):
            aus.append({"op": "aufraeumen", "pfad": e["pfad"]})
        elif e["op"] == "aufraeumen" and e.get("geloescht"):
            aus.append({"op": "ordner", "pfad": e["pfad"]})
    # alte Ordner zuerst wieder anlegen (von oben nach unten), damit das Zurückschieben sie vorfindet
    neu = sorted([s for s in aus if s["op"] == "ordner"], key=lambda s: tiefe(s["pfad"]))
    rest = [s for s in aus if s["op"] != "ordner"]
    return neu + rest
