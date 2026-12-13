"""In den anderen Drive-Bereich verschieben – z. B. Haushaltsdokumente aus „Meine Dateien“ in den gemeinsamen Ordner.

Einträge: ``{"quelle": Datei oder Ordner im Quell-Bereich, "ziel": Ordner im Ziel-Bereich}``. Eine Datei wandert in den
Zielordner, ein Ordner als Unterordner dorthin (gibt es ihn dort schon, Datei für Datei hinein). Schon im Ziel-Bereich
vorhandene Dateien (gleiche Prüfsumme) und doppelte Quellen wandern in den Duplikate-Ordner des Quell-Bereichs – nichts
wird gelöscht. Ordner, die dabei leer werden, verschwinden; Ordner der angelegten Struktur bleiben.

Alle Pfade in den Schritten sind relativ zur Wurzel des WebDAV-Servers (Bereichswurzel + Pfad im Bereich), damit ein
Zugang ohne Bereichswurzel beide Bereiche erreicht und „Rückgängig“ (``plan.umkehren``) unverändert funktioniert.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .baum import Datei, Knoten, blatt, eltern_pfad, liegt_in, tiefe, verbinden
from .ordnung import QUARANTAENE, ohne_endung
from .plan import MAX_PRUEF_BYTES, PlanFehler
from .vorschlag import ist_system


def finden(wurzel: Knoten, pfad: str) -> tuple[str, Knoten | Datei | None]:
    """(„ordner“, Knoten), („datei“, Datei) oder („“, None)."""
    pfad = pfad.strip("/")
    if not pfad or pfad == ".":
        return "", None
    k = wurzel.finden(pfad)
    if k is not None:
        return "ordner", k
    eltern = wurzel.finden(eltern_pfad(pfad)) if eltern_pfad(pfad) else wurzel
    d = eltern.datei_holen(blatt(pfad)) if eltern is not None else None
    return ("datei", d) if d is not None else ("", None)


def _intern(pfad: str) -> bool:
    """System- und Duplikate-Ordner wandern nie mit."""
    teile = pfad.split("/")
    return any(ist_system(t) or t == QUARANTAENE for t in teile)


def _dateien_von(k: Knoten) -> list[tuple[str, Datei]]:
    return [(p, d) for p, d in k.alle_dateien() if not _intern(p)]


def wechsel_dateien(wurzel: Knoten, eintraege: list[dict[str, Any]]) -> dict[str, Datei]:
    """Alle Dateien, die wandern sollen (Pfad im Quell-Bereich → Datei)."""
    aus: dict[str, Datei] = {}
    for e in eintraege:
        art, obj = finden(wurzel, e["quelle"])
        if art == "datei" and not _intern(e["quelle"]):
            aus[e["quelle"].strip("/")] = obj  # type: ignore[assignment]
        elif art == "ordner":
            aus.update(_dateien_von(obj))  # type: ignore[arg-type]
    return aus


def bereich_dateien(wurzel: Knoten) -> dict[str, Datei]:
    return dict(_dateien_von(wurzel))


def pruefkandidaten(quellen: dict[str, Datei], ziele: dict[str, Datei], max_bytes: int = MAX_PRUEF_BYTES
                    ) -> tuple[list[str], list[str]]:
    """Gleich große Dateien (Quelle mit Ziel oder Quelle mit Quelle) – nur die brauchen eine Prüfsumme."""
    nach_groesse: dict[int, list[tuple[str, bool]]] = defaultdict(list)
    for pfad, d in quellen.items():
        if 0 < d.groesse <= max_bytes:
            nach_groesse[d.groesse].append((pfad, True))
    for pfad, d in ziele.items():
        if d.groesse in nach_groesse:
            nach_groesse[d.groesse].append((pfad, False))
    q: list[str] = []
    z: list[str] = []
    for paare in nach_groesse.values():
        if len(paare) > 1:
            q.extend(p for p, ist_q in paare if ist_q)
            z.extend(p for p, ist_q in paare if not ist_q)
    return sorted(q), sorted(z)


class _Ziel:
    """Nachgebildeter Ziel-Bereich: Ordner (casefold → echter Pfad) und Namen je Ordner."""

    def __init__(self, wurzel: Knoten) -> None:
        self.ordner: dict[str, str] = {"": ""}
        self.namen: dict[str, set[str]] = defaultdict(set)
        for k in wurzel.alle_ordner():
            if k.pfad:
                self.ordner[k.pfad.casefold()] = k.pfad
            for n in [*k.ordner, *k.dateien]:
                self.namen[k.pfad.casefold()].add(n.casefold())

    def gibt(self, pfad: str) -> bool:
        return pfad.casefold() in self.ordner

    def echt(self, pfad: str) -> str:
        return self.ordner.get(pfad.casefold(), pfad)

    def frei(self, ordner: str, name: str) -> str:
        vorhanden = self.namen[ordner.casefold()]
        if name.casefold() not in vorhanden:
            return name
        stamm = ohne_endung(name)
        ext = name[len(stamm):]
        for n in range(2, 10000):
            neu = f"{stamm} ({n}){ext}"
            if neu.casefold() not in vorhanden:
                return neu
        raise PlanFehler(f"Kein freier Name für „{name}“ in „{ordner}“.")

    def hinzu(self, ordner: str, name: str, ist_ordner: bool = False) -> str:
        echt = verbinden(self.echt(ordner), name) if ordner else name
        self.namen[ordner.casefold()].add(name.casefold())
        if ist_ordner:
            self.ordner[echt.casefold()] = echt
        return echt


class Wechselplaner:
    def __init__(self, quelle: Knoten, ziel: Knoten, q_basis: str, z_basis: str, pruef_q: dict[str, str],
                 pruef_z: dict[str, str], zeit: str, geschuetzt: set[str] | frozenset[str] = frozenset()) -> None:
        self.quelle = quelle
        self.z = _Ziel(ziel)
        self.q_basis = q_basis.strip("/")
        self.z_basis = z_basis.strip("/")
        self.pruef_q = pruef_q
        self.geschuetzt = {g.casefold() for g in geschuetzt}
        self.quarantaene = verbinden(QUARANTAENE, zeit)
        self.ops: list[dict[str, Any]] = []
        self.weg: set[str] = set()          # Quell-Dateien, die wandern (verschoben oder Duplikat)
        self.weg_ordner: set[str] = set()   # Quell-Ordner, die als Ganzes wandern
        self.angefasst: set[str] = set()    # Quell-Ordner, aus denen etwas wandert
        self.q_ordner_neu: set[str] = set()  # angelegte Ordner im Quell-Bereich (Duplikate-Ordner)
        self.hashes: dict[str, str] = defaultdict(str)  # Prüfsumme → Pfad (Ziel-Bereich oder schon geplante Quelle)
        for pfad, h in pruef_z.items():
            if h and not self.hashes.get(h):
                self.hashes[h] = "Ziel:" + pfad
        self.duplikate: list[dict[str, Any]] = []
        self.umbenannt: list[dict[str, Any]] = []
        self.ziele: dict[str, int] = defaultdict(int)
        self.quellen: list[dict[str, Any]] = []
        self.hinweise: list[str] = []
        self._q: dict[str, Any] | None = None
        self.neue_ordner = 0

    # -------------------------------------------------- Pfade
    def _qp(self, rel: str) -> str:
        return verbinden(self.q_basis, rel) if self.q_basis else rel

    def _zp(self, rel: str) -> str:
        return verbinden(self.z_basis, rel) if self.z_basis else rel

    # -------------------------------------------------- Ziel-Ordner
    def _ziel_ordner(self, pfad: str) -> str:
        """Ordner im Ziel-Bereich sicherstellen (fehlende Ebenen als Schritte); Rückgabe: echter Pfad."""
        pfad = pfad.strip("/")
        if not pfad or self.z.gibt(pfad):
            return self.z.echt(pfad)
        teile = pfad.split("/")
        aktuell = ""
        for t in teile:
            weiter = verbinden(aktuell, t) if aktuell else t
            if not self.z.gibt(weiter):
                if t.casefold() in self.z.namen[aktuell.casefold()]:
                    raise PlanFehler(f"„{weiter}“ ist im Ziel eine Datei – dort kann kein Ordner entstehen.")
                echt = self.z.hinzu(aktuell, t, ist_ordner=True)
                self.ops.append({"op": "ordner", "pfad": self._zp(echt)})
                self.neue_ordner += 1
            aktuell = self.z.echt(weiter)
        return aktuell

    def _quell_ordner(self, pfad: str) -> None:
        """Duplikate-Ordner im Quell-Bereich sicherstellen."""
        teile = pfad.strip("/").split("/")
        for i in range(1, len(teile) + 1):
            p = "/".join(teile[:i])
            if p.casefold() in self.q_ordner_neu or self.quelle.finden(p) is not None:
                continue
            self.q_ordner_neu.add(p.casefold())
            self.ops.append({"op": "ordner", "pfad": self._qp(p)})

    def _anfassen(self, pfad: str) -> None:
        e = eltern_pfad(pfad)
        while e:
            self.angefasst.add(e)
            e = eltern_pfad(e)

    # -------------------------------------------------- Dateien
    def _datei(self, pfad: str, d: Datei, zielordner: str) -> None:
        if pfad in self.weg or _intern(pfad):
            return
        self.weg.add(pfad)
        self._anfassen(pfad)
        h = self.pruef_q.get(pfad) or ""
        if h and self.hashes.get(h):
            nach = verbinden(self.quarantaene, pfad)
            self._quell_ordner(eltern_pfad(nach))
            self.ops.append({"op": "duplikat", "von": self._qp(pfad), "nach": self._qp(nach), "dateien": 1,
                             "behalten": self.hashes[h], "bytes": d.groesse})
            self.duplikate.append({"von": pfad, "behalten": self.hashes[h].removeprefix("Ziel:"), "groesse": d.groesse})
            if self._q is not None:
                self._q["duplikate"] += 1
            return
        ordner = self._ziel_ordner(zielordner)
        name = self.z.frei(ordner, d.name)
        nach = self.z.hinzu(ordner, name)
        self.ops.append({"op": "verschieben", "von": self._qp(pfad), "nach": self._zp(nach), "ordner": False,
                         "dateien": 1, "bytes": d.groesse, **({"umbenannt": True} if name != d.name else {})})
        if name != d.name:
            self.umbenannt.append({"von": pfad, "nach": nach})
        if h:
            self.hashes[h] = pfad
        self._zaehlen(ordner, 1, d.groesse)

    def _zaehlen(self, ordner: str, dateien: int, bytes_: int) -> None:
        self.ziele[ordner] += dateien
        if self._q is not None:
            self._q["dateien"] += dateien
            self._q["bytes"] += bytes_
            self._q["ziele"][ordner] += dateien

    # -------------------------------------------------- Ordner
    def _ordner(self, k: Knoten, zielordner: str) -> None:
        if k.pfad in self.weg_ordner or any(liegt_in(k.pfad, w) for w in self.weg_ordner):
            return
        dateien = _dateien_von(k)
        offen = [(p, d) for p, d in dateien if p not in self.weg]
        ziel_neu = verbinden(zielordner.strip("/"), k.name) if zielordner.strip("/") else k.name
        doppelt = any((self.pruef_q.get(p) or "") and self.hashes.get(self.pruef_q[p]) for p, _d in offen)
        geschuetzt_drin = any(liegt_in(g, k.pfad.casefold()) for g in self.geschuetzt)
        if (offen and len(offen) == len(dateien) and not doppelt and not geschuetzt_drin
                and not self.z.gibt(ziel_neu) and k.name.casefold() not in self.z.namen[zielordner.strip("/").casefold()]
                and not any(_intern(p) for p, _d in k.alle_dateien())):
            # als Ganzes: ein Schritt, Name im Ziel frei
            eltern = self._ziel_ordner(zielordner)
            echt = self.z.hinzu(eltern, k.name, ist_ordner=True)
            groesse = sum(d.groesse for _p, d in offen)
            self.ops.append({"op": "verschieben", "von": self._qp(k.pfad), "nach": self._zp(echt), "ordner": True,
                             "dateien": len(offen), "bytes": groesse})
            for p, d in offen:
                self.weg.add(p)
                h = self.pruef_q.get(p) or ""
                if h:
                    self.hashes[h] = p
                self.z.namen[verbinden(echt, eltern_pfad(p[len(k.pfad) + 1:])).rstrip("/").casefold()].add(
                    d.name.casefold())
            for unter in k.alle_ordner():
                if unter.pfad != k.pfad:
                    self.z.ordner[verbinden(echt, unter.pfad[len(k.pfad) + 1:]).casefold()] = verbinden(
                        echt, unter.pfad[len(k.pfad) + 1:])
            self.weg_ordner.add(k.pfad)
            self._anfassen(k.pfad)
            self._zaehlen(echt, len(offen), groesse)
            return
        # sonst Datei für Datei, Unterordner nachgebildet
        for p, d in sorted(offen, key=lambda x: x[0].casefold()):
            rel = p[len(k.pfad) + 1:]
            self._datei(p, d, verbinden(ziel_neu, eltern_pfad(rel)) if eltern_pfad(rel) else ziel_neu)
        self.angefasst.add(k.pfad)

    # -------------------------------------------------- Aufräumen
    def _aufraeumen(self) -> None:
        """Quell-Ordner, die leer werden, entfernen (tiefste zuerst) – nie die Wurzel, Struktur- oder Duplikate-Ordner."""
        leer: set[str] = set()
        for k in sorted(self.quelle.alle_ordner(), key=lambda x: tiefe(x.pfad), reverse=True):
            p = k.pfad
            if not p or p in self.weg_ordner or any(liegt_in(p, w) for w in self.weg_ordner):
                continue
            if _intern(p) or p not in self.angefasst:
                continue
            # Systemmüll (@eaDir, .DS_Store …) zählt nicht – den lässt das Löschen leerer Ordner ohnehin liegen
            dateien_weg = all(verbinden(p, n) in self.weg for n in k.dateien if not ist_system(n))
            kinder_weg = all(u.pfad in leer or u.pfad in self.weg_ordner for u in k.ordner.values()
                             if not ist_system(u.name))
            if dateien_weg and kinder_weg:
                leer.add(p)
                if p.casefold() not in self.geschuetzt:
                    self.ops.append({"op": "aufraeumen", "pfad": self._qp(p)})

    # -------------------------------------------------- Ablauf
    def planen(self, eintraege: list[dict[str, Any]]) -> dict[str, Any]:
        for e in eintraege:
            quelle = e["quelle"].strip("/")
            ziel = (e.get("ziel") or "").strip("/")
            self._q = {"quelle": quelle, "ziel": ziel, "art": "wechsel", "dateien": 0, "bytes": 0, "duplikate": 0,
                       "ziele": defaultdict(int)}
            art, obj = finden(self.quelle, quelle)
            if art == "datei":
                self._datei(quelle, obj, ziel)  # type: ignore[arg-type]
            elif art == "ordner":
                self._ordner(obj, ziel)  # type: ignore[arg-type]
            else:
                self.hinweise.append(f"„{quelle}“ gibt es nicht (mehr).")
            q = self._q
            q["ziele"] = [{"pfad": p, "dateien": n} for p, n in sorted(q["ziele"].items())]
            self.quellen.append(q)
            self._q = None
        self._aufraeumen()
        verschoben = [o for o in self.ops if o["op"] == "verschieben"]
        dups = [o for o in self.ops if o["op"] == "duplikat"]
        return {
            "ops": self.ops,
            "zahlen": {
                "schritte": len(self.ops),
                "dateien": sum(o["dateien"] for o in verschoben),
                "bytes": sum(o["bytes"] for o in verschoben),
                "ordner_ganz": sum(1 for o in verschoben if o.get("ordner")),
                "duplikate": len(dups),
                "duplikat_bytes": sum(o["bytes"] for o in dups),
                "umbenannt": len(self.umbenannt),
                "neue_ordner": self.neue_ordner,
                "aufgeloest": sum(1 for o in self.ops if o["op"] == "aufraeumen"),
            },
            "hinweise": self.hinweise,
            "quellen": self.quellen,
            "ziele": [{"pfad": p, "dateien": n} for p, n in sorted(self.ziele.items())],
            "duplikate": self.duplikate,
            "umbenannt": self.umbenannt,
            "quarantaene": self.quarantaene,
        }


def planen(quelle: Knoten, ziel: Knoten, eintraege: list[dict[str, Any]], q_basis: str, z_basis: str,
           pruef_q: dict[str, str], pruef_z: dict[str, str], zeit: str,
           geschuetzt: set[str] | frozenset[str] = frozenset()) -> dict[str, Any]:
    return Wechselplaner(quelle, ziel, q_basis, z_basis, pruef_q, pruef_z, zeit, geschuetzt).planen(eintraege)
