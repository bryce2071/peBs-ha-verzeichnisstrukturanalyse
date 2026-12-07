"""Auflösen planen (Synology Drive): aus Auswahl, Ordnerbaum und Prüfsummen wird eine Liste von Schritten.

Reine Logik ohne Home Assistant. Schritte:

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
from .ordnung import AUFFANG, DRIVE, QUARANTAENE, Einordnung, ohne_endung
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


def quellen_dateien(wurzel: Knoten, auswahl: list[dict[str, Any]]) -> dict[str, Datei]:
    aus: dict[str, Datei] = {}
    for a in auswahl:
        k = _quelle_knoten(wurzel, a["quelle"])
        if k is None:
            continue
        if a["quelle"] == WURZEL_DATEIEN:
            aus.update({verbinden(k.pfad, d.name): d for d in k.dateien.values()})
        else:
            aus.update(dict(_sichtbare_dateien(k)))
    return aus


def _sichtbare_dateien(k: Knoten) -> Iterator[tuple[str, Datei]]:
    for d in k.dateien.values():
        yield verbinden(k.pfad, d.name), d
    for kind in k.ordner.values():
        if not ist_system(kind.name):
            yield from _sichtbare_dateien(kind)


def ziel_dateien(wurzel: Knoten, struktur: list[dict[str, Any]]) -> dict[str, Datei]:
    top = oberste(struktur)
    aus: dict[str, Datei] = {}
    for name, k in wurzel.ordner.items():
        if name.casefold() in top:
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
        self.auffang = self.idx.get((AUFFANG, None)) or "00 Eingang"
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
                         "bytes": d.groesse})
        if name != d.name:
            self.umbenannt.append({"von": pfad, "nach": nach})
        self.fs.verschieben(pfad, nach)
        self._zaehlen(zielordner, 1, d.groesse)

    def _duplikate_raus(self, k: Knoten) -> None:
        for pfad, _d in _sichtbare_dateien(k):
            if pfad in self.dup and self.fs.gibt(pfad):
                self._duplikat(pfad)

    def _als_ganzes(self, k: Knoten, ziel: str) -> None:
        """Ordner samt Inhalt nach ``ziel`` – als ein Schritt, wenn es dort noch keinen gleichnamigen Ordner gibt."""
        if not self.fs.gibt(k.pfad):
            return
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
        self.ops.append({"op": "aufraeumen", "pfad": k.pfad})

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
        self._ordner_sicherstellen(ziel)
        for d in k.dateien.values():
            pfad = verbinden(k.pfad, d.name)
            e = self.ein.get(pfad)
            fein, _u = ziel_fuer(self.idx, e.kat, e.unter, e.jahr) if e and e.kat else (None, None)
            self._datei(pfad, d, fein if self._innerhalb(fein, ziel) else ziel)
        for kind in k.ordner.values():
            if ist_system(kind.name) or not self.fs.gibt(kind.pfad):
                continue
            v = self._entscheiden(kind)
            if v["sicherheit"] == "sicher" and self._innerhalb(v["ziel"], ziel):
                if v["art"] == "zusammen":
                    self._zusammenfuehren(kind, v["ziel"])
                    self.ops.append({"op": "aufraeumen", "pfad": kind.pfad})
                else:
                    self._als_ganzes(kind, verbinden(v["ziel"], kind.name))
                continue
            self._als_ganzes(kind, verbinden(ziel, kind.name))

    def _je_datei(self, k: Knoten, auffang: str, nur_dateien: bool = False) -> None:
        """Jede Datei und jeden Unterordner einzeln einordnen; Unklares nach ``auffang`` (mit gleichem Aufbau)."""
        for d in k.dateien.values():
            pfad = verbinden(k.pfad, d.name)
            e = self.ein.get(pfad)
            ziel, _u = ziel_fuer(self.idx, e.kat, e.unter, e.jahr) if e and e.kat else (None, None)
            self._datei(pfad, d, ziel or auffang)
        if nur_dateien:
            return
        for kind in k.ordner.values():
            if ist_system(kind.name) or not self.fs.gibt(kind.pfad):
                continue
            v = self._entscheiden(kind)
            if v["ziel"] is None:
                self._je_datei(kind, verbinden(auffang, kind.name))
                self.ops.append({"op": "aufraeumen", "pfad": kind.pfad})
            elif v["art"] == "zusammen":
                self._zusammenfuehren(kind, v["ziel"])
                self.ops.append({"op": "aufraeumen", "pfad": kind.pfad})
            else:
                self._als_ganzes(kind, verbinden(v["ziel"], kind.name))

    # -------------------------------------------------- Auswahl abarbeiten

    def planen(self, auswahl: list[dict[str, Any]]) -> dict[str, Any]:
        top = self.top
        reihe = sorted(auswahl, key=lambda a: (-tiefe(a["quelle"]) if a["quelle"] != WURZEL_DATEIEN else 99,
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
            if quelle == WURZEL_DATEIEN:
                self._je_datei(k, self.auffang, nur_dateien=True)
            elif art == "unterordner" and ziel:
                self._als_ganzes(k, verbinden(ziel, k.name))
            elif art == "zusammen" and ziel:
                self._zusammenfuehren(k, ziel)
                self.ops.append({"op": "aufraeumen", "pfad": k.pfad})
            else:
                self._je_datei(k, verbinden(self.auffang, k.name))
                self.ops.append({"op": "aufraeumen", "pfad": k.pfad})
            q = self._quelle
            q["ziele"] = [{"pfad": p, "dateien": n} for p, n in q["ziele"].most_common()]
            self.quellen.append(q)
            self._quelle = None
        return self._ergebnis()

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


def planen(wurzel: Knoten, struktur: list[dict[str, Any]], einordnungen: dict[str, Einordnung],
           auswahl: list[dict[str, Any]], pruefsummen: dict[str, str], zeit: str) -> dict[str, Any]:
    """Ganzer Plan: Duplikate aus den Prüfsummen bestimmen, dann die Auswahl abarbeiten."""
    quellen = quellen_dateien(wurzel, auswahl)
    ziele = ziel_dateien(wurzel, struktur)
    duplikate = duplikate_bestimmen(quellen, ziele, pruefsummen)
    return Planer(wurzel, struktur, einordnungen, duplikate, zeit).planen(auswahl)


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
