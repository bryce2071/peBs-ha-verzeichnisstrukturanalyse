"""„So lassen“, selbst gewählte Ziele und „Umbenennen oder verschieben“ – Planung und ganze Läufe samt Rückgängig."""

from __future__ import annotations

from typing import Any

import pytest
from beispiele import baum
from ha_attrappe import ServiceValidationError
from postfach import KORB, Postfach
from test_ablauf import _fertig, _neu, _umgebung, postfach  # noqa: F401  (postfach ist eine Fixture)

from pebs_ordnerstruktur import plan as plan_drive
from pebs_ordnerstruktur import plan_mail
from pebs_ordnerstruktur.vorschlag import dateien_einordnen, drive_alle, gmail_alle

STRUKTUR = [{"pfad": "00 Eingang", "kat": "eingang"}, {"pfad": "01 Finanzen", "kat": "finanzen"},
            {"pfad": "06 Technik", "kat": "technik"}]
TOOLS = {"Tools/Liesmich.txt": 10, "Tools/Rechnung Werkzeug.pdf": 20, "Tools/Prog/app.exe": 30,
         "Tools/Prog/app.dll": 40, "Tools/Prog/Doku/Handbuch.pdf": 50, "Tools/Alt/Kontoauszug_2020-01.pdf": 60,
         "Tools/Prog/Kontoauszug_2020-01.pdf": 60}


def _schritte(plan: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(op["op"], op.get("pfad") or op.get("von"), op.get("nach")) for op in plan["ops"]]


def _tools_plan(auswahl: list[dict[str, Any]], pruefsummen: dict[str, str] | None = None) -> dict[str, Any]:
    w = baum(TOOLS)
    for e in STRUKTUR:
        w.ordner_anlegen(e["pfad"])
    w.datei_setzen("01 Finanzen/Kontoauszug_2020-01.pdf", 60)
    return plan_drive.planen(w, STRUKTUR, dateien_einordnen(w), auswahl, pruefsummen or {}, "z")


# ---------------------------------------------------------------- So lassen (Drive)

def test_so_lassen_schuetzt_unterordner_beim_einzeln_einsortieren() -> None:
    summen = {"Tools/Prog/Kontoauszug_2020-01.pdf": "k", "01 Finanzen/Kontoauszug_2020-01.pdf": "k",
              "Tools/Alt/Kontoauszug_2020-01.pdf": "k"}
    p = _tools_plan([{"quelle": "Tools", "ziel": None, "art": "je_datei"},
                     {"quelle": "Tools/Prog", "ziel": None, "art": "bleibt"}], summen)
    bewegt = {op["von"] for op in p["ops"] if op["op"] in ("verschieben", "duplikat")}
    assert not any(b.startswith("Tools/Prog") for b in bewegt), bewegt  # auch kein Duplikat aus „Prog“
    assert {"Tools/Liesmich.txt", "Tools/Rechnung Werkzeug.pdf"} <= bewegt
    assert ("duplikat", "Tools/Alt/Kontoauszug_2020-01.pdf", "_Duplikate/z/Tools/Alt/Kontoauszug_2020-01.pdf") in \
        _schritte(p)
    aufr = {op["pfad"] for op in p["ops"] if op["op"] == "aufraeumen"}
    assert "Tools" not in aufr and "Tools/Prog" not in aufr and "Tools/Alt" in aufr
    assert {"quelle": "Tools/Prog", "art": "bleibt"}.items() <= next(q for q in p["quellen"]
                                                                     if q["quelle"] == "Tools/Prog").items()
    assert p["zahlen"]["aufgeloest"] == 1


def test_so_lassen_beim_verschieben_als_unterordner() -> None:
    p = _tools_plan([{"quelle": "Tools", "ziel": "06 Technik", "art": "unterordner"},
                     {"quelle": "Tools/Prog", "ziel": None, "art": "bleibt"}])
    s = _schritte(p)
    assert ("verschieben", "Tools", "06 Technik/Tools") not in s  # nicht als Ganzes – „Prog“ bleibt
    assert ("ordner", "06 Technik/Tools", None) in s
    assert ("verschieben", "Tools/Alt", "06 Technik/Tools/Alt") in s
    assert ("verschieben", "Tools/Liesmich.txt", "06 Technik/Tools/Liesmich.txt") in s
    assert not any(x[1].startswith("Tools/Prog") for x in s if x[0] == "verschieben")


def test_auswahl_in_einem_ordner_der_bleibt_wird_trotzdem_aufgeloest() -> None:
    p = _tools_plan([{"quelle": "Tools", "ziel": None, "art": "bleibt"},
                     {"quelle": "Tools/Prog/Doku", "ziel": "06 Technik", "art": "zusammen"}])
    s = _schritte(p)
    assert ("verschieben", "Tools/Prog/Doku/Handbuch.pdf", "06 Technik/Handbuch.pdf") in s
    assert ("aufraeumen", "Tools/Prog/Doku", None) in s
    assert not any(x[1] in ("Tools/Liesmich.txt", "Tools/Alt") for x in s)


def test_eigenes_neues_ziel() -> None:
    p = _tools_plan([{"quelle": "Tools", "ziel": "Programme/Werkzeug", "art": "unterordner"}])
    s = _schritte(p)
    assert s[:3] == [("ordner", "Programme", None), ("ordner", "Programme/Werkzeug", None),
                     ("verschieben", "Tools", "Programme/Werkzeug/Tools")]
    assert p["zahlen"]["neue_ordner"] == 2 and p["zahlen"]["ordner_ganz"] == 1


# ---------------------------------------------------------------- Umbenennen oder verschieben (Drive)

def test_umbau_drive_planen() -> None:
    dateien = {"Alt/a.pdf": 10, "Alt/Unter/b.pdf": 20, "Ziel/a.pdf": 11, "Ziel/c.pdf": 20, "Ziel/Unter/d.pdf": 40,
               "Rest/x.pdf": 5, "klein/y.pdf": 6}
    w = baum(dateien)
    auftraege = [{"quelle": "Alt", "ziel": "Ziel"}, {"quelle": "Rest", "ziel": "Archiv/2020/Rest"},
                 {"quelle": "klein", "ziel": "Klein"}]
    quellen, ziele = plan_drive.umbau_dateien(w, auftraege)
    assert set(quellen) == {"Alt/a.pdf", "Alt/Unter/b.pdf"} and "Ziel/c.pdf" in ziele
    p = plan_drive.umbau_planen(w, auftraege, {"Alt/Unter/b.pdf": "s", "Ziel/c.pdf": "s"}, "z")
    s = _schritte(p)
    assert ("verschieben", "Alt/a.pdf", "Ziel/a (2).pdf") in s  # gleicher Name, anderer Inhalt
    assert ("duplikat", "Alt/Unter/b.pdf", "_Duplikate/z/Alt/Unter/b.pdf") in s
    assert s.index(("aufraeumen", "Alt/Unter", None)) < s.index(("aufraeumen", "Alt", None))
    assert ("ordner", "Archiv", None) in s and ("ordner", "Archiv/2020", None) in s
    assert ("verschieben", "Rest", "Archiv/2020/Rest") in s
    assert ("verschieben", "klein", "Klein") in s  # nur Groß-/Kleinschreibung
    assert {q["quelle"]: q["art"] for q in p["quellen"]} == {"Alt": "zusammenfuehren", "Rest": "verschieben",
                                                             "klein": "umbenennen"}
    assert p["zahlen"]["duplikate"] == 1 and p["zahlen"]["umbenannt"] == 1

    p = plan_drive.umbau_planen(w, [{"quelle": "Alt", "ziel": "Alt/Unter/Alt"}, {"quelle": "Weg", "ziel": "X"}],
                                {}, "z")
    assert not p["ops"] and len(p["hinweise"]) == 2


def test_umbau_drive_kind_vor_eltern() -> None:
    w = baum({"A/b/x.pdf": 1, "A/y.pdf": 2})
    p = plan_drive.umbau_planen(w, [{"quelle": "A", "ziel": "Neu"}, {"quelle": "A/b", "ziel": "B"}], {}, "z")
    assert _schritte(p) == [("verschieben", "A/b", "B"), ("verschieben", "A", "Neu")]


def test_alle_ordner_und_labels() -> None:
    w = baum({"01 Finanzen/a.pdf": 1, "Tools/Prog/x.exe": 2})
    alle = {o["pfad"]: o for o in drive_alle(w, STRUKTUR)}
    assert set(alle) == {"01 Finanzen", "Tools", "Tools/Prog"}
    assert alle["01 Finanzen"]["struktur"] and not alle["Tools"]["struktur"]
    assert alle["Tools"]["gesamt"] == 1 and alle["Tools"]["unterordner"] == 1
    labels = gmail_alle([{"name": "Kram", "anzahl": 3}, {"name": "Kram/Alt", "anzahl": 1}], [])
    assert [(x["pfad"], x["dateien"], x["unterordner"]) for x in labels] == [("Kram", 3, 1), ("Kram/Alt", 1, 0)]


# ---------------------------------------------------------------- Gmail

def test_gmail_so_lassen_und_eigenes_label() -> None:
    labels = {"Kram", "Kram/Wichtig", "Sonstiges"}
    mails = {"Kram": [{"msgid": 1, "mid": "<1@x>", "von": "A <a@firma-xyz.de>", "betreff": "x"}],
             "Kram/Wichtig": [{"msgid": 2, "mid": "<2@x>", "von": "A <a@firma-xyz.de>", "betreff": "y"}]}
    auswahl = [{"quelle": "Kram", "ziel": "Projekte/Alt", "art": "zusammen"},
               {"quelle": "Kram/Wichtig", "ziel": None, "art": "bleibt"}]
    p = plan_mail.planen(auswahl, mails, {}, labels, [{"pfad": "Sonstiges", "kat": "eingang"}])
    ops = [(o["op"], o.get("label") or o.get("von"), o.get("nach"), o.get("msgids")) for o in p["ops"]]
    assert ("label", "Projekte", None, None) in ops and ("label", "Projekte/Alt", None, None) in ops
    assert ("verschieben", "Kram", "Projekte/Alt", [1]) in ops
    assert not any(o[1] == "Kram/Wichtig" for o in ops)
    assert ("label_loeschen", "Kram", None, None) not in ops  # bleibt wegen des Unterlabels stehen
    assert plan_mail.eigene_ziele(auswahl) == ["Projekte/Alt"]


def test_umbau_gmail_planen() -> None:
    labels = {"Alt", "Alt/Unter", "Ziel", "Ziel/Unter2", "Solo", "Solo/Kind", "klein"}
    auftraege = [{"quelle": "Alt", "ziel": "Ziel"}, {"quelle": "Solo", "ziel": "Archiv/Solo"},
                 {"quelle": "klein", "ziel": "Klein"}]
    quellen, ziele = plan_mail.umbau_bedarf(auftraege, labels)
    assert quellen == {"Alt"} and ziele == {"Ziel"}  # „Alt/Unter“ wird umbenannt, nicht gemischt
    mails = {"Alt": [{"msgid": 1, "mid": "<a@x>"}, {"msgid": 2, "mid": "<b@x>"}]}
    p = plan_mail.umbau_planen(auftraege, labels, mails, {"Ziel": [{"msgid": 9, "mid": "<A@X>"}]})
    ops = [(o["op"], o.get("label") or o.get("von"), o.get("nach"), o.get("msgids")) for o in p["ops"]]
    assert ("papierkorb", "Alt", None, [1]) in ops and ("verschieben", "Alt", "Ziel", [2]) in ops
    assert ("umbenennen", "Alt/Unter", "Ziel/Unter", None) in ops
    assert ops.index(("umbenennen", "Alt/Unter", "Ziel/Unter", None)) < ops.index(("label_loeschen", "Alt", None, None))
    assert ("label", "Archiv", None, None) in ops and ("umbenennen", "Solo", "Archiv/Solo", None) in ops
    assert ("umbenennen", "klein", "Klein", None) in ops
    assert {q["quelle"]: q["art"] for q in p["quellen"]} == {"Alt": "zusammenfuehren", "Solo": "verschieben",
                                                             "klein": "umbenennen"}
    zurueck = plan_mail.umkehren([{**o, "ok": True, "neu": True, "geloescht": True} for o in p["ops"]])
    assert zurueck[0] == {"op": "label", "label": "Alt"}
    assert {"op": "umbenennen", "von": "Archiv/Solo", "nach": "Solo"} in zurueck
    assert zurueck.index({"op": "umbenennen", "von": "Archiv/Solo", "nach": "Solo"}) < zurueck.index(
        {"op": "label_loeschen", "label": "Archiv"})

    # zuerst umbenannt, dann hineingemischt: gelesen wird unter dem heutigen Namen
    quellen, ziele = plan_mail.umbau_bedarf([{"quelle": "Alt/Unter", "ziel": "Neu"}, {"quelle": "Solo", "ziel": "Neu"}],
                                            labels)
    assert quellen == {"Solo"} and ziele == {"Alt/Unter"}


# ---------------------------------------------------------------- Ganze Läufe

async def test_drive_so_lassen_und_eigenes_ziel_im_lauf() -> None:
    hass, nas, eigen = _umgebung()
    vorher = dict(nas.rel_dateien())
    k = await _neu(eigen, hass)
    await k.async_ueberlegen("drive")
    await _fertig(k, "drive")
    await k.async_anlegen("drive")
    await _fertig(k, "drive")
    with pytest.raises(ServiceValidationError, match="selbst"):
        await k.async_auswahl_setzen("drive", [{"quelle": "Rezepte", "ziel": "Rezepte/Neu", "art": "zusammen"}])
    with pytest.raises(ServiceValidationError, match="_Duplikate"):
        await k.async_auswahl_setzen("drive", [{"quelle": "Rezepte", "ziel": "_Duplikate/x", "art": "zusammen"}])
    await k.async_auswahl_setzen("drive", [{"quelle": "Dokumente/Auto", "ziel": None, "art": "bleibt"}])
    with pytest.raises(ServiceValidationError, match="nichts"):
        await k.async_vorschau("drive")  # nur „so lassen“ – nichts aufzulösen
    await k.async_auswahl_setzen("drive", [
        {"quelle": "Dokumente", "ziel": None, "art": "je_datei"},
        {"quelle": "Dokumente/Auto", "ziel": "irgendwas", "art": "bleibt"},
        {"quelle": "Rezepte", "ziel": "Hobby/Kochen", "art": "zusammen"}])
    assert k.d["ziele"]["drive"]["auswahl"][1]["ziel"] is None
    assert k.zustand("drive")["auswahl"] == 2 and k.zustand("drive")["bleibt"] == 1
    await k.async_vorschau("drive")
    await _fertig(k, "drive")
    v = k.daten()["ziele"]["drive"]["vorschau"]
    assert v and v["modus"] == "aufloesen", k.d["ziele"]["drive"]["fehler"]
    with pytest.raises(ServiceValidationError):
        await k.async_umbauen("drive")  # die Vorschau gehört zum Auflösen
    await k.async_aufloesen("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["titel"] == "Aufgelöst" and lauf["status"] == "fertig", lauf
    jetzt = nas.rel_dateien()
    auto = {p for p in vorher if p.startswith("Dokumente/Auto/")}
    assert auto and auto <= set(jetzt)  # „so lassen“: unverändert
    assert "Hobby/Kochen/Lasagne.pdf" in jetzt and "Rezepte" not in nas.rel_ordner()
    assert "Dokumente" in nas.rel_ordner() and not any(p.startswith("Dokumente/Bank/") for p in jetzt)
    assert [a["quelle"] for a in k.d["ziele"]["drive"]["auswahl"]] == ["Dokumente", "Dokumente/Auto"]
    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "drive")
    assert nas.rel_dateien() == vorher
    assert "Hobby" not in nas.rel_ordner()


async def test_drive_umbenennen_verschieben_und_rueckgaengig() -> None:
    hass, nas, eigen = _umgebung()
    vorher = dict(nas.rel_dateien())
    ordner_vorher = set(nas.rel_ordner())
    k = await _neu(eigen, hass)
    with pytest.raises(ServiceValidationError, match="nichts"):
        await k.async_vorschau("drive", "umbau")
    await k.async_einlesen("drive")
    await _fertig(k, "drive")
    alle = {o["pfad"] for o in k.bestand["drive"]["alle"]}
    assert {"Rezepte", "Fotos/Urlaub", "Scans", "Dokumente"} <= alle
    with pytest.raises(ServiceValidationError, match="selbst"):
        await k.async_umbau_setzen("drive", [{"quelle": "Haus", "ziel": "Haus/Neu"}])
    with pytest.raises(ServiceValidationError):
        await k.async_umbau_setzen("drive", [{"quelle": "@eaDir", "ziel": "X"}])
    await k.async_umbau_setzen("drive", [
        {"quelle": "Rezepte", "ziel": "Kochen"},
        {"quelle": "Fotos/Urlaub", "ziel": "Reisen/2023/Urlaub"},
        {"quelle": "Scans", "ziel": "Dokumente"},
        {"quelle": "Haus", "ziel": "Haus"},  # unverändert – fällt weg
    ])
    assert [a["quelle"] for a in k.d["ziele"]["drive"]["umbau"]] == ["Rezepte", "Fotos/Urlaub", "Scans"]
    await k.async_vorschau("drive", "umbau")
    await _fertig(k, "drive")
    v = k.daten()["ziele"]["drive"]["vorschau"]
    assert v and v["modus"] == "umbau" and v["zahlen"]["duplikate"] == 1, k.d["ziele"]["drive"]["fehler"]
    await k.async_auswahl_setzen("drive", [])  # Auswahl beim Auflösen ändert die Umbau-Vorschau nicht
    assert k.daten()["ziele"]["drive"]["vorschau"]
    with pytest.raises(ServiceValidationError):
        await k.async_aufloesen("drive")
    assert nas.rel_dateien() == vorher

    await k.async_umbauen("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["titel"] == "Umbenannt/verschoben" and lauf["status"] == "fertig", lauf
    assert lauf["zahlen"]["auftraege"] == 2 and lauf["zahlen"]["zusammengefuehrt"] == 1
    assert "umbenannt bzw. verschoben" in lauf["text"]
    jetzt = nas.rel_dateien()
    assert "Kochen/Lasagne.pdf" in jetzt and not any(p.startswith("Rezepte/") for p in jetzt)
    assert "Reisen/2023/Urlaub/IMG_0100.HEIC" in jetzt
    assert "Dokumente/Scan_2024_01_15.pdf" in jetzt and "Scans" not in nas.rel_ordner()
    assert any(p.startswith("_Duplikate/") and p.endswith("Kontoauszug_2023-01 (1).pdf") for p in jetzt)
    assert len(jetzt) == len(vorher)
    assert lauf["rueckgaengig"] == "moeglich" and k.d["ziele"]["drive"]["umbau"] == []

    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "drive")
    assert nas.rel_dateien() == vorher
    assert set(nas.rel_ordner()) - {"_Duplikate"} == ordner_vorher


async def test_gmail_umbenennen_zusammenfuehren_und_rueckgaengig(postfach: Postfach) -> None:  # noqa: F811
    hass, _nas, eigen = _umgebung(postfach)
    postfach.mail(1, "A <a@x.de>", "Eins", "<1@x>", ["Alt", "INBOX"])
    postfach.mail(2, "A <a@x.de>", "Zwei", "<2@x>", ["Alt/Unter"])
    postfach.mail(3, "A <a@x.de>", "Drei", "<3@x>", ["Ziel"])
    postfach.mail(4, "A <a@x.de>", "Drei", "<3@x>", ["Alt"])  # doppelt zu 3
    postfach.mail(5, "B <b@x.de>", "Fünf", "<5@x>", ["Solo/Kind"])
    vorher = {m: (set(d["labels"]), d["korb"]) for m, d in postfach.mails.items()}
    labels_vorher = set(postfach.labels)
    k = await _neu(eigen, hass)
    await k.async_einlesen("gmail")
    await _fertig(k, "gmail")
    assert labels_vorher <= {o["pfad"] for o in k.bestand["gmail"]["alle"]}
    with pytest.raises(ServiceValidationError, match="Systemordner"):
        await k.async_umbau_setzen("gmail", [{"quelle": "INBOX", "ziel": "X"}])
    await k.async_umbau_setzen("gmail", [{"quelle": "Alt", "ziel": "Ziel"}, {"quelle": "Solo", "ziel": "Archiv/Solo"}])
    await k.async_vorschau("gmail", "umbau")
    await _fertig(k, "gmail")
    v = k.daten()["ziele"]["gmail"]["vorschau"]
    assert v and v["modus"] == "umbau" and v["zahlen"]["duplikate"] == 1, k.d["ziele"]["gmail"]["fehler"]
    assert postfach.labels == labels_vorher  # nur gelesen

    await k.async_umbauen("gmail")
    await _fertig(k, "gmail")
    lauf = k.d["laeufe"][0]
    assert lauf["status"] == "fertig", lauf
    assert {"Alt", "Alt/Unter", "Solo"}.isdisjoint(postfach.labels)
    assert postfach.mails[1]["labels"] == {"INBOX", "Ziel"} and postfach.mails[4]["korb"]
    assert postfach.mails[2]["labels"] == {"Ziel/Unter"} and postfach.mails[5]["labels"] == {"Archiv/Solo/Kind"}
    assert lauf["zahlen"]["umbenannt"] == 2

    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "gmail")
    nachher = {m: (set(d["labels"]), d["korb"]) for m, d in postfach.mails.items()}
    assert nachher == vorher, {m: (vorher[m], nachher[m]) for m in vorher if vorher[m] != nachher[m]}
    assert postfach.labels == labels_vorher and KORB not in postfach.labels
