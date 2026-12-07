"""Auflösen und Umbauen planen (Gmail): Labels auflösen, Mails ins neue Label verschieben, doppelte Mails in den
Papierkorb; Labels umbenennen oder verschieben.

Reine Logik ohne Home Assistant. Mails sind über die Gmail-Kennung (X-GM-MSGID) bekannt – sie bleibt beim Verschieben
gleich. Schritte:

    {"op": "label", "label": T}                               Label anlegen
    {"op": "papierkorb", "label": L, "msgids": [...]}           doppelte Mails (aus Label L) in den Papierkorb
    {"op": "verschieben", "von": L, "nach": T, "msgids": [...]} Label L → T (die Mail verliert L und bekommt T)
    {"op": "umbenennen", "von": L, "nach": T}                   Label umbenennen (Unterlabels gehen mit)
    {"op": "label_loeschen", "label": L}                        leeres altes Label löschen

Beim Auflösen bleibt ein Label mit der Art „bleibt“ („so lassen“) unberührt; Unterlabels gehen in Gmail ohnehin nur
mit, wenn sie selbst gewählt sind.

Doppelt = gleiche Message-ID im Kopf, aber verschiedene Gmail-Kennung (z. B. zweimal importiert). Es bleibt die Mail,
die schon im neuen Label liegt, sonst die älteste. Der Papierkorb leert sich nach 30 Tagen von selbst.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any

from .baum import blatt, eltern_pfad, liegt_in, verbinden
from .ordnung import AUFFANG, mail_einordnen
from .vorschlag import oberste, struktur_index, ziel_fuer

GROESSE_TOLERANZ = 0.2


def mail_schluessel(m: dict[str, Any]) -> str:
    mid = str(m.get("mid") or "").strip().strip("<>").lower()
    if mid:
        return "mid:" + mid
    roh = f"{m.get('von')}|{m.get('betreff')}|{m.get('datum')}|{m.get('groesse')}"
    return "kopf:" + hashlib.sha1(roh.encode("utf-8", "replace")).hexdigest()


def duplikate_bestimmen(quellen: dict[str, list[dict[str, Any]]], ziele: dict[str, list[dict[str, Any]]]
                        ) -> dict[int, int]:
    """Gmail-Kennung einer doppelten Mail (aus einem aufzulösenden Label) → Kennung der Mail, die bleibt."""
    gruppen: dict[str, dict[int, tuple[dict[str, Any], bool]]] = defaultdict(dict)
    for ist_ziel, labels in ((True, ziele), (False, quellen)):
        for mails in labels.values():
            for m in mails:
                eintrag = gruppen[mail_schluessel(m)]
                msgid = int(m["msgid"])
                if msgid not in eintrag or ist_ziel:
                    eintrag[msgid] = (m, ist_ziel or eintrag.get(msgid, (None, False))[1])
    in_quellen = {int(m["msgid"]) for mails in quellen.values() for m in mails}
    aus: dict[int, int] = {}
    for eintrag in gruppen.values():
        if len(eintrag) < 2:
            continue
        bleibt = min(eintrag, key=lambda k: (0 if eintrag[k][1] else 1, str(eintrag[k][0].get("datum") or "9999"), k))
        g_bleibt = int(eintrag[bleibt][0].get("groesse") or 0)
        for msgid, (m, _z) in eintrag.items():
            if msgid == bleibt or msgid not in in_quellen:
                continue
            g = int(m.get("groesse") or 0)
            if g_bleibt and g and abs(g - g_bleibt) > GROESSE_TOLERANZ * max(g, g_bleibt):
                continue
            aus[msgid] = bleibt
    return aus


def planen(auswahl: list[dict[str, Any]], mails: dict[str, list[dict[str, Any]]],
           ziel_mails: dict[str, list[dict[str, Any]]], labels: set[str], struktur: list[dict[str, Any]]
           ) -> dict[str, Any]:
    """auswahl: [{"quelle": Label, "ziel": Label, "art": "zusammen"|"unterordner"|"je_datei"}];
    mails: Label → Mails der aufzulösenden Labels; ziel_mails: Label → Mails der Ziel-Labels (für Duplikate)."""
    idx = struktur_index(struktur)
    top = oberste(struktur)
    auffang = idx.get((AUFFANG, None)) or "Sonstiges"
    vorhanden = {lab.casefold() for lab in labels}
    auswahl = [a for a in auswahl if a.get("art") != "bleibt"]
    duplikate = duplikate_bestimmen({a["quelle"]: mails.get(a["quelle"]) or [] for a in auswahl}, ziel_mails)

    neue_labels: list[str] = []
    papierkorb: list[dict[str, Any]] = []
    verschieben: dict[tuple[str, str], list[int]] = defaultdict(list)
    quellen: list[dict[str, Any]] = []
    hinweise: list[str] = []
    erledigt_dup: set[int] = set()
    gewaehlt = {a["quelle"] for a in auswahl}

    def label_sicher(name: str) -> None:
        teile = name.split("/")
        for i in range(1, len(teile) + 1):
            p = "/".join(teile[:i])
            if p.casefold() not in vorhanden:
                vorhanden.add(p.casefold())
                neue_labels.append(p)

    reihe = sorted(auswahl, key=lambda a: (-a["quelle"].count("/"), a["quelle"].casefold()))
    for a in reihe:
        quelle, ziel, art = a["quelle"], a.get("ziel") or None, a.get("art") or "je_datei"
        if quelle.casefold() not in {lab.casefold() for lab in labels}:
            hinweise.append(f"Label „{quelle}“ gibt es nicht mehr – übersprungen.")
            continue
        if quelle.split("/")[0].casefold() in top:
            hinweise.append(f"„{quelle}“ gehört zur neuen Struktur – übersprungen.")
            continue
        if ziel and liegt_in(ziel, quelle):
            hinweise.append(f"Ziel „{ziel}“ liegt in „{quelle}“ – übersprungen.")
            continue
        q: dict[str, Any] = {"quelle": quelle, "ziel": ziel, "art": art, "dateien": 0, "duplikate": 0,
                             "ziele": Counter()}
        dup_hier: list[int] = []
        for m in mails.get(quelle) or []:
            msgid = int(m["msgid"])
            if msgid in duplikate:
                if msgid not in erledigt_dup:
                    erledigt_dup.add(msgid)
                    dup_hier.append(msgid)
                    q["duplikate"] += 1
                continue
            if art == "zusammen" and ziel:
                t = ziel
            elif art == "unterordner" and ziel:
                t = verbinden(ziel, blatt(quelle))
            else:
                e = mail_einordnen(m.get("von") or "", m.get("betreff") or "", bool(m.get("abmelde")))
                t, _u = ziel_fuer(idx, e.kat, e.unter) if e.kat else (None, None)
                t = t or verbinden(auffang, blatt(quelle))
            label_sicher(t)
            verschieben[(quelle, t)].append(msgid)
            q["dateien"] += 1
            q["ziele"][t] += 1
        if dup_hier:
            papierkorb.append({"op": "papierkorb", "label": quelle, "msgids": dup_hier})
        q["ziele"] = [{"pfad": p, "dateien": n} for p, n in q["ziele"].most_common()]
        quellen.append(q)

    ops: list[dict[str, Any]] = [{"op": "label", "label": n} for n in neue_labels]
    ops += papierkorb
    for (von, nach), ids in verschieben.items():
        ops.append({"op": "verschieben", "von": von, "nach": nach, "msgids": ids})
    # alte Labels löschen – tiefste zuerst; ein Label mit übrig bleibenden Unterlabels bleibt stehen
    for a in sorted(reihe, key=lambda a: -a["quelle"].count("/")):
        quelle = a["quelle"]
        if not any(q["quelle"] == quelle for q in quellen):
            continue
        rest = [lab for lab in labels if lab.startswith(quelle + "/") and lab not in gewaehlt]
        if rest:
            hinweise.append(f"Label „{quelle}“ bleibt stehen, weil es Unterlabels hat, die nicht aufgelöst werden.")
            continue
        ops.append({"op": "label_loeschen", "label": quelle})

    ziele: Counter[str] = Counter()
    for q in quellen:
        for z in q["ziele"]:
            ziele[z["pfad"]] += z["dateien"]
    info = {int(m["msgid"]): m for liste in mails.values() for m in liste}
    dups = [{"msgid": k, "behalten": v, "von": (info.get(k) or {}).get("von") or "",
             "betreff": (info.get(k) or {}).get("betreff") or "", "datum": (info.get(k) or {}).get("datum") or "",
             "groesse": int((info.get(k) or {}).get("groesse") or 0)}
            for k, v in duplikate.items() if k in erledigt_dup]
    zahlen = {
        "schritte": len(ops),
        "dateien": sum(len(op["msgids"]) for op in ops if op["op"] == "verschieben"),
        "duplikate": len(dups),
        "neue_ordner": len(neue_labels),
        "aufgeloest": sum(1 for op in ops if op["op"] == "label_loeschen"),
        "umbenannt": 0, "ordner_ganz": 0, "bytes": 0, "duplikat_bytes": 0,
    }
    return {"ops": ops, "quellen": quellen, "ziele": [{"pfad": p, "dateien": n} for p, n in ziele.most_common()],
            "duplikate": dups, "umbenannt": [], "zahlen": zahlen, "hinweise": hinweise}


def eigene_ziele(auswahl: list[dict[str, Any]]) -> list[str]:
    """Ziel-Labels der Auswahl (auch selbst gewählte außerhalb der Struktur) – dort wird auf doppelte Mails geprüft."""
    return sorted({a["ziel"] for a in auswahl if a.get("ziel") and a.get("art") in ("zusammen", "unterordner")})


# ---------------------------------------------------------------- Umbenennen und verschieben

class _Umbau:
    """Labels umbenennen oder verschieben. Gibt es das Ziel noch nicht, wird umbenannt (Gmail nimmt die Unterlabels
    mit); sonst wandern die Mails ins vorhandene Label, doppelte in den Papierkorb, Unterlabels genauso – danach wird
    das alte Label gelöscht.

    Ohne ``mails`` wird nur ermittelt, welche Labels dafür gelesen werden müssen (``brauche_quellen``,
    ``brauche_ziele`` – mit ihren heutigen Namen)."""

    def __init__(self, labels: set[str], mails: dict[str, list[dict[str, Any]]] | None = None,
                 ziel_mails: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.namen: dict[str, str] = {lab.casefold(): lab for lab in labels}
        self.heute: dict[str, str | None] = {lab.casefold(): lab for lab in labels}  # Name jetzt → Name heute
        self.mails = mails or {}
        self.dup = duplikate_bestimmen(self.mails, ziel_mails or {}) if mails else {}
        self.erledigt: set[int] = set()
        self.ops: list[dict[str, Any]] = []
        self.hinweise: list[str] = []
        self.quellen: list[dict[str, Any]] = []
        self.brauche_quellen: set[str] = set()
        self.brauche_ziele: set[str] = set()

    def _gibt(self, name: str) -> bool:
        return name.casefold() in self.namen

    def _echt(self, name: str) -> str:
        return self.namen.get(name.casefold(), name)

    def _anlegen(self, name: str) -> None:
        """Fehlende Oberlabels von ``name`` anlegen."""
        teile = name.split("/")
        for i in range(1, len(teile)):
            p = "/".join(teile[:i])
            if not self._gibt(p):
                self.namen[p.casefold()] = p
                self.heute[p.casefold()] = None
                self.ops.append({"op": "label", "label": p})

    def _umbenennen(self, von: str, nach: str) -> None:
        self._anlegen(nach)
        self.ops.append({"op": "umbenennen", "von": von, "nach": nach})
        vcf = von.casefold()
        for cf, n in list(self.namen.items()):
            if cf == vcf or cf.startswith(vcf + "/"):
                del self.namen[cf]
                heute = self.heute.pop(cf, None)
                neu = nach + n[len(von):]
                self.namen[neu.casefold()] = neu
                self.heute[neu.casefold()] = heute

    def _mischen(self, von: str, nach: str, q: dict[str, Any]) -> None:
        heute_von = self.heute.get(von.casefold())
        heute_nach = self.heute.get(nach.casefold())
        if heute_von:
            self.brauche_quellen.add(heute_von)
        if heute_nach:
            self.brauche_ziele.add(heute_nach)
        ids: list[int] = []
        dups: list[int] = []
        for m in self.mails.get(heute_von or "") or []:
            msgid = int(m["msgid"])
            if msgid in self.dup:
                if msgid not in self.erledigt:
                    self.erledigt.add(msgid)
                    dups.append(msgid)
                continue
            ids.append(msgid)
        if dups:
            self.ops.append({"op": "papierkorb", "label": von, "msgids": dups})
            q["duplikate"] += len(dups)
        if ids:
            self.ops.append({"op": "verschieben", "von": von, "nach": nach, "msgids": ids})
            q["dateien"] += len(ids)
            q["ziele"][nach] += len(ids)
        vcf = von.casefold() + "/"
        kinder = sorted({n for cf, n in self.namen.items() if cf.startswith(vcf) and "/" not in n[len(von) + 1:]},
                        key=str.casefold)
        for kind in kinder:
            ziel_kind = nach + "/" + blatt(kind)
            if self._gibt(ziel_kind):
                self._mischen(kind, self._echt(ziel_kind), q)
            else:
                self._umbenennen(kind, ziel_kind)
        self.ops.append({"op": "label_loeschen", "label": von})
        self.namen.pop(von.casefold(), None)
        self.heute.pop(von.casefold(), None)

    def planen(self, auftraege: list[dict[str, Any]]) -> dict[str, Any]:
        reihe = sorted(auftraege, key=lambda a: (-a["quelle"].count("/"), a["quelle"].casefold()))
        for a in reihe:
            quelle, ziel = a["quelle"], a.get("ziel") or ""
            if not self._gibt(quelle):
                self.hinweise.append(f"Label „{quelle}“ gibt es nicht mehr – übersprungen.")
                continue
            quelle = self._echt(quelle)
            if not ziel or ziel == quelle:
                continue
            gleich = ziel.casefold() == quelle.casefold()
            if not gleich and liegt_in(ziel, quelle):
                self.hinweise.append(f"„{ziel}“ liegt in „{quelle}“ selbst – übersprungen.")
                continue
            q: dict[str, Any] = {"quelle": quelle, "ziel": ziel, "art": "", "dateien": 0, "duplikate": 0,
                                 "ziele": Counter()}
            if gleich or not self._gibt(ziel):
                self._umbenennen(quelle, ziel)
                q["art"] = ("umbenennen" if eltern_pfad(quelle).casefold() == eltern_pfad(ziel).casefold()
                            else "verschieben")
            else:
                ziel = self._echt(ziel)
                q["ziel"] = ziel
                self._mischen(quelle, ziel, q)
                q["art"] = "zusammenfuehren"
            q["ziele"] = [{"pfad": p, "dateien": n} for p, n in q["ziele"].most_common()]
            self.quellen.append(q)
        return self._ergebnis()

    def _ergebnis(self) -> dict[str, Any]:
        info = {int(m["msgid"]): m for liste in self.mails.values() for m in liste}
        dups = [{"msgid": k, "behalten": v, "von": (info.get(k) or {}).get("von") or "",
                 "betreff": (info.get(k) or {}).get("betreff") or "", "datum": (info.get(k) or {}).get("datum") or "",
                 "groesse": int((info.get(k) or {}).get("groesse") or 0)}
                for k, v in self.dup.items() if k in self.erledigt]
        ziele: Counter[str] = Counter()
        for q in self.quellen:
            for z in q["ziele"]:
                ziele[z["pfad"]] += z["dateien"]
        zahlen = {
            "schritte": len(self.ops),
            "dateien": sum(len(op["msgids"]) for op in self.ops if op["op"] == "verschieben"),
            "duplikate": len(dups),
            "neue_ordner": sum(1 for op in self.ops if op["op"] == "label"),
            "aufgeloest": sum(1 for op in self.ops if op["op"] == "label_loeschen"),
            "umbenannt": 0, "ordner_ganz": sum(1 for op in self.ops if op["op"] == "umbenennen"), "bytes": 0,
            "duplikat_bytes": 0,
        }
        return {"ops": self.ops, "quellen": self.quellen,
                "ziele": [{"pfad": p, "dateien": n} for p, n in ziele.most_common()], "duplikate": dups,
                "umbenannt": [], "zahlen": zahlen, "hinweise": self.hinweise}


def umbau_bedarf(auftraege: list[dict[str, Any]], labels: set[str]) -> tuple[set[str], set[str]]:
    """Welche Labels für den Umbau gelesen werden müssen: (Quellen mit allen Mails, Ziele nur für Duplikate)."""
    u = _Umbau(labels)
    u.planen(auftraege)
    return u.brauche_quellen, u.brauche_ziele


def umbau_planen(auftraege: list[dict[str, Any]], labels: set[str], mails: dict[str, list[dict[str, Any]]],
                 ziel_mails: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Labels umbenennen oder verschieben – ``mails``/``ziel_mails`` nach ``umbau_bedarf`` gelesen."""
    return _Umbau(labels, mails or {}, ziel_mails).planen(auftraege)


def umkehren(protokoll: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Schritte, die einen Gmail-Lauf rückgängig machen: gelöschte Labels neu anlegen, Mails zurück ins alte Label
    (auch aus dem Papierkorb), Umbenennungen zurückdrehen, neu angelegte Labels löschen, wenn sie danach leer sind."""
    neu: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for e in reversed(protokoll):
        if not e.get("ok"):
            continue
        if e["op"] == "label_loeschen":
            neu.append({"op": "label", "label": e["label"]})
        elif e["op"] == "verschieben":
            rest.append({"op": "verschieben", "von": e["nach"], "nach": e["von"], "msgids": e.get("msgids") or []})
        elif e["op"] == "papierkorb":
            rest.append({"op": "zurueck_aus_papierkorb", "nach": e["label"], "msgids": e.get("msgids") or []})
        elif e["op"] == "umbenennen":
            rest.append({"op": "umbenennen", "von": e["nach"], "nach": e["von"]})
        elif e["op"] == "label" and e.get("neu", True):
            rest.append({"op": "label_loeschen", "label": e["label"]})
    neu.sort(key=lambda s: s["label"].count("/"))
    return neu + rest
