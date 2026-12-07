"""Auflösen planen (Gmail): Labels auflösen, Mails ins neue Label verschieben, doppelte Mails in den Papierkorb.

Reine Logik ohne Home Assistant. Mails sind über die Gmail-Kennung (X-GM-MSGID) bekannt – sie bleibt beim Verschieben
gleich. Schritte:

    {"op": "label", "label": T}                               Label anlegen
    {"op": "papierkorb", "label": L, "msgids": [...]}           doppelte Mails (aus Label L) in den Papierkorb
    {"op": "verschieben", "von": L, "nach": T, "msgids": [...]} Label L → T (die Mail verliert L und bekommt T)
    {"op": "label_loeschen", "label": L}                        leeres altes Label löschen

Doppelt = gleiche Message-ID im Kopf, aber verschiedene Gmail-Kennung (z. B. zweimal importiert). Es bleibt die Mail,
die schon im neuen Label liegt, sonst die älteste. Der Papierkorb leert sich nach 30 Tagen von selbst.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any

from .baum import blatt, liegt_in, verbinden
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


def umkehren(protokoll: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Schritte, die einen Gmail-Lauf rückgängig machen: gelöschte Labels neu anlegen, Mails zurück ins alte Label
    (auch aus dem Papierkorb), neu angelegte Labels löschen, wenn sie danach leer sind."""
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
        elif e["op"] == "label" and e.get("neu", True):
            rest.append({"op": "label_loeschen", "label": e["label"]})
    neu.sort(key=lambda s: s["label"].count("/"))
    return neu + rest
