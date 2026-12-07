"""Ordnerbaum (Synology Drive): Ordner und Dateien mit Größe – Pfade relativ zum Drive-Ordner, getrennt mit „/“.

Reine Logik ohne Home Assistant. Namen werden ohne Rücksicht auf Groß- und Kleinschreibung verglichen, weil
Windows-Rechner mit Synology Drive „Rechnung.pdf“ und „rechnung.pdf“ nicht nebeneinander halten können.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any


def verbinden(*teile: str) -> str:
    return "/".join(t.strip("/") for t in teile if t and t.strip("/"))


def eltern_pfad(pfad: str) -> str:
    return pfad.rpartition("/")[0]


def blatt(pfad: str) -> str:
    return pfad.rpartition("/")[2]


def tiefe(pfad: str) -> int:
    return pfad.count("/") + 1 if pfad else 0


def liegt_in(pfad: str, ordner: str) -> bool:
    """Liegt ``pfad`` in ``ordner`` (oder ist es)? Ohne Groß-/Kleinschreibung."""
    p, o = pfad.casefold(), ordner.casefold()
    return not o or p == o or p.startswith(o + "/")


@dataclass
class Datei:
    name: str
    groesse: int = 0
    geaendert: str = ""


@dataclass
class Knoten:
    name: str
    pfad: str
    ordner: dict[str, Knoten] = field(default_factory=dict)
    dateien: dict[str, Datei] = field(default_factory=dict)
    eltern: Knoten | None = field(default=None, repr=False, compare=False)

    # -------------------------------------------------- Aufbau

    def kind(self, name: str) -> Knoten:
        k = self.ordner_holen(name)
        if k is None:
            k = Knoten(name, verbinden(self.pfad, name), eltern=self)
            self.ordner[name] = k
        return k

    def ordner_holen(self, name: str) -> Knoten | None:
        if name in self.ordner:
            return self.ordner[name]
        cf = name.casefold()
        return next((k for n, k in self.ordner.items() if n.casefold() == cf), None)

    def datei_holen(self, name: str) -> Datei | None:
        if name in self.dateien:
            return self.dateien[name]
        cf = name.casefold()
        return next((d for n, d in self.dateien.items() if n.casefold() == cf), None)

    def finden(self, pfad: str) -> Knoten | None:
        k: Knoten | None = self
        for teil in [t for t in pfad.split("/") if t]:
            k = k.ordner_holen(teil) if k else None
        return k

    def ordner_anlegen(self, pfad: str) -> Knoten:
        k = self
        for teil in [t for t in pfad.split("/") if t]:
            k = k.kind(teil)
        return k

    def datei_setzen(self, pfad: str, groesse: int = 0, geaendert: str = "") -> Datei:
        eltern = self.ordner_anlegen(eltern_pfad(pfad))
        d = Datei(blatt(pfad), groesse, geaendert)
        eltern.dateien[d.name] = d
        return d

    # -------------------------------------------------- Lesen

    def alle_ordner(self) -> Iterator[Knoten]:
        """Alle Unterordner (ohne sich selbst), Eltern vor Kindern."""
        for k in self.ordner.values():
            yield k
            yield from k.alle_ordner()

    def alle_dateien(self) -> Iterator[tuple[str, Datei]]:
        for d in self.dateien.values():
            yield verbinden(self.pfad, d.name), d
        for k in self.ordner.values():
            yield from k.alle_dateien()

    def anzahl_dateien(self) -> int:
        return len(self.dateien) + sum(k.anzahl_dateien() for k in self.ordner.values())

    def groesse(self) -> int:
        return sum(d.groesse for d in self.dateien.values()) + sum(k.groesse() for k in self.ordner.values())

    def vorfahren(self) -> list[Knoten]:
        """Oberordner vom nächsten bis zum obersten unter dem Wurzelordner."""
        aus = []
        k = self.eltern
        while k is not None and k.pfad:
            aus.append(k)
            k = k.eltern
        return aus

    # -------------------------------------------------- Speichern (nur Ordner, ohne Dateinamen)

    def als_dict(self, mit_dateien: bool = False) -> dict[str, Any]:
        d: dict[str, Any] = {"n": self.name, "d": len(self.dateien), "g": sum(x.groesse for x in self.dateien.values())}
        if self.ordner:
            d["o"] = [k.als_dict(mit_dateien) for k in self.ordner.values()]
        if mit_dateien:
            d["f"] = [[x.name, x.groesse, x.geaendert] for x in self.dateien.values()]
        return d

    @classmethod
    def aus_dict(cls, d: dict[str, Any], pfad: str = "", eltern: Knoten | None = None) -> Knoten:
        k = cls(str(d.get("n") or ""), pfad, eltern=eltern)
        for f in d.get("f") or []:
            k.dateien[f[0]] = Datei(f[0], int(f[1] or 0), str(f[2] or ""))
        if not d.get("f") and d.get("d"):
            # nur Anzahl gespeichert: Platzhalter, damit Zahlen stimmen (Namen kennt erst der nächste Scan)
            k._anzahl_gespeichert = int(d.get("d") or 0)  # type: ignore[attr-defined]
            k._groesse_gespeichert = int(d.get("g") or 0)  # type: ignore[attr-defined]
        for o in d.get("o") or []:
            kind = cls.aus_dict(o, verbinden(pfad, str(o.get("n") or "")), k)
            k.ordner[kind.name] = kind
        return k

    def direkte_anzahl(self) -> int:
        return len(self.dateien) or int(getattr(self, "_anzahl_gespeichert", 0))

    def gesamt_anzahl(self) -> int:
        return self.direkte_anzahl() + sum(k.gesamt_anzahl() for k in self.ordner.values())

    def direkte_groesse(self) -> int:
        return sum(d.groesse for d in self.dateien.values()) or int(getattr(self, "_groesse_gespeichert", 0))

    def gesamt_groesse(self) -> int:
        return self.direkte_groesse() + sum(k.gesamt_groesse() for k in self.ordner.values())


def neue_wurzel() -> Knoten:
    return Knoten("", "")
