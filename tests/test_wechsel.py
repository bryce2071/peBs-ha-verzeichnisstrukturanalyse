"""In den anderen Drive-Bereich verschieben (z. B. Haushaltsdokumente aus „Meine Dateien“ in den gemeinsamen Ordner):
Plan mit Duplikaten, Namenskonflikten und geschützten Strukturordnern, ganzer Lauf samt Rückgängig."""

from __future__ import annotations

import pytest
from beispiele import baum
from ha_attrappe import ServiceValidationError
from test_ablauf import _fertig, _neu
from test_bereiche import ZWEITER, _angelegt, _familie, _zwei_bereiche

from pebs_ordnerstruktur import plan_wechsel
from pebs_ordnerstruktur.const import GEMEINSAM


def _ziel_baum():
    return baum({
        "05 Haus & Wohnen/Grundbuchauszug.pdf": 10_000,   # gleicher Name, anderer Inhalt → „(2)“
        "08 Familie/Liste.pdf": 5_000,
        "00 Eingang/Scans/Alt.pdf": 52_000,                 # gleich groß wie eine Quelle
    })


def test_plan_wechsel() -> None:
    quelle = baum()
    ziel = _ziel_baum()
    eintraege = [
        {"quelle": "Haus/Grundbuchauszug.pdf", "ziel": "05 Haus & Wohnen"},
        {"quelle": "Kinder/Kita Anmeldung.pdf", "ziel": "08 Familie"},
        {"quelle": "Kinder/Schule", "ziel": "08 Familie"},              # gibt es dort nicht → als Ganzes
        {"quelle": "Scans", "ziel": "00 Eingang"},                     # gibt es dort → Datei für Datei
        {"quelle": "Gibt es nicht.pdf", "ziel": "00 Eingang"},
    ]
    q_dateien = plan_wechsel.wechsel_dateien(quelle, eintraege)
    z_dateien = plan_wechsel.bereich_dateien(ziel)
    kq, kz = plan_wechsel.pruefkandidaten(q_dateien, z_dateien)
    assert "Scans/Scan_2024_02_03.pdf" in kq and "00 Eingang/Scans/Alt.pdf" in kz
    pruef_q = {"Scans/Scan_2024_02_03.pdf": "gleich"}
    pruef_z = {"00 Eingang/Scans/Alt.pdf": "gleich"}
    plan = plan_wechsel.planen(quelle, ziel, eintraege, "/home/Drive", "/Familie", pruef_q, pruef_z,
                               "2026-01-01 1200", geschuetzt={"Haus"})
    ops = plan["ops"]
    verschoben = {o["von"]: o["nach"] for o in ops if o["op"] == "verschieben"}
    # Pfade relativ zur Server-Wurzel, damit ein Zugang beide Bereiche erreicht
    assert verschoben["home/Drive/Haus/Grundbuchauszug.pdf"] == "Familie/05 Haus & Wohnen/Grundbuchauszug (2).pdf"
    assert verschoben["home/Drive/Kinder/Schule"] == "Familie/08 Familie/Schule"
    assert [o for o in ops if o.get("von") == "home/Drive/Kinder/Schule"][0]["ordner"] is True
    assert verschoben["home/Drive/Scans/Scan_2024_01_15.pdf"] == "Familie/00 Eingang/Scans/Scan_2024_01_15.pdf"
    dup = [o for o in ops if o["op"] == "duplikat"]
    assert [(o["von"], o["nach"]) for o in dup] == [
        ("home/Drive/Scans/Scan_2024_02_03.pdf", "home/Drive/_Duplikate/2026-01-01 1200/Scans/Scan_2024_02_03.pdf")]
    assert plan["duplikate"][0] == {"von": "Scans/Scan_2024_02_03.pdf", "behalten": "00 Eingang/Scans/Alt.pdf",
                                    "groesse": 52_000}
    # Duplikate-Ordner im Quell-Bereich wird angelegt, bevor etwas hineinwandert
    ordner = [o["pfad"] for o in ops if o["op"] == "ordner"]
    assert "home/Drive/_Duplikate/2026-01-01 1200/Scans" in ordner
    assert ops.index([o for o in ops if o["op"] == "ordner" and o["pfad"].endswith("1200/Scans")][0]) < ops.index(dup[0])
    # leer gewordene Ordner verschwinden, der geschützte Strukturordner „Haus“ bleibt
    weg = [o["pfad"] for o in ops if o["op"] == "aufraeumen"]
    assert "home/Drive/Kinder" in weg and "home/Drive/Scans" in weg
    assert not any(p.endswith("/Haus") for p in weg)
    assert plan["umbenannt"] == [{"von": "Haus/Grundbuchauszug.pdf", "nach": "05 Haus & Wohnen/Grundbuchauszug (2).pdf"}]
    assert plan["hinweise"] == ["„Gibt es nicht.pdf“ gibt es nicht (mehr)."]
    z = plan["zahlen"]
    assert (z["ordner_ganz"], z["duplikate"], z["umbenannt"]) == (1, 1, 1)
    assert z["dateien"] == 1 + 1 + 2 + 3  # Grundbuch, Kita, Schule (2 als Ganzes), Scans ohne das Duplikat


def test_plan_wechsel_ordner_mit_duplikat_geht_einzeln() -> None:
    quelle = baum({"Alt/A.pdf": 1_000, "Alt/B.pdf": 2_000})
    ziel = baum({"Ziel/X.pdf": 1_000})
    plan = plan_wechsel.planen(quelle, ziel, [{"quelle": "Alt", "ziel": "Ziel"}], "", "", {"Alt/A.pdf": "h"},
                               {"Ziel/X.pdf": "h"}, "t")
    arten = [(o["op"], o.get("von")) for o in plan["ops"] if o["op"] in ("verschieben", "duplikat")]
    assert ("duplikat", "Alt/A.pdf") in arten and ("verschieben", "Alt/B.pdf") in arten
    assert not any(o.get("ordner") for o in plan["ops"] if o["op"] == "verschieben")


async def test_wechsel_ganzer_lauf_und_rueckgaengig() -> None:
    hass, nas, eigen = _zwei_bereiche()
    police = nas.dateien[f"{ZWEITER}/Alt/Versicherung/Hausrat Police.pdf"]
    nas.datei("/home/Drive/Scans/Kopie Police.pdf", police)  # gibt es im gemeinsamen Ordner schon
    k = await _neu(eigen, hass)
    await _angelegt(k, GEMEINSAM)
    familie_vorher = _familie(nas)
    meine_vorher = dict(nas.rel_dateien())

    with pytest.raises(ServiceValidationError):
        await k.async_wechseln("drive")  # ohne Vorschau nicht
    r = await k.async_wechsel_setzen("drive", [
        {"quelle": "Haus/Grundbuchauszug.pdf", "ziel": "05 Haus & Wohnen"},
        {"quelle": "Kinder", "ziel": "08 Familie"},
        {"quelle": "Scans/Kopie Police.pdf", "ziel": "02 Versicherungen"},
    ])
    assert r == {"eintraege": 3, "nach": GEMEINSAM, "name": "Familie"}
    assert k.daten()["ziele"]["drive"]["andere"] == GEMEINSAM
    assert k.zustand("drive")["wechsel"] == 3

    await k.async_vorschau("drive", "wechsel")
    await _fertig(k, "drive")
    assert k.d["ziele"]["drive"]["fehler"] is None, k.d["ziele"]["drive"]["fehler"]
    v = k.d["ziele"]["drive"]["vorschau"]
    assert v["modus"] == "wechsel" and v["nach"] == GEMEINSAM
    assert v["zahlen"]["duplikate"] == 1 and v["zahlen"]["ordner_ganz"] == 1
    assert nas.rel_dateien() == meine_vorher and _familie(nas) == familie_vorher  # Vorschau ändert nichts

    await k.async_wechseln("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert (lauf["art"], lauf["status"], lauf["nach"], lauf["rueckgaengig"]) == ("wechsel", "fertig", GEMEINSAM,
                                                                                "moeglich")
    assert lauf["zahlen"]["fehler"] == 0
    familie = _familie(nas)
    meine = nas.rel_dateien()
    assert "05 Haus & Wohnen/Grundbuchauszug.pdf" in familie
    assert "08 Familie/Kinder/Kita Anmeldung.pdf" in familie and "08 Familie/Kinder/Schule/Zeugnis 2024.pdf" in familie
    assert "Haus/Grundbuchauszug.pdf" not in meine and not any(p.startswith("Kinder/") for p in meine)
    assert any(p.startswith("_Duplikate/") and p.endswith("Scans/Kopie Police.pdf") for p in meine)
    assert "02 Versicherungen/Kopie Police.pdf" not in familie
    assert k.d["ziele"]["drive"]["wechsel"] == []  # Erledigtes ist aus der Liste
    assert "wechsel" in lauf["titel"].lower() or "anderen Bereich" in lauf["titel"]

    # Rückgängig: alles wieder wie vorher
    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "drive")
    assert k.d["laeufe"][0]["status"] == "fertig"
    assert nas.rel_dateien() == meine_vorher
    assert _familie(nas) == familie_vorher


async def test_wechsel_pruefungen() -> None:
    hass, nas, eigen = _zwei_bereiche()
    k = await _neu(eigen, hass)
    await _angelegt(k, "drive")
    struktur = k.d["ziele"]["drive"]["struktur"]["ordner"][1]["pfad"]
    with pytest.raises(ServiceValidationError):
        await k.async_wechsel_setzen("drive", [{"quelle": struktur, "ziel": "Irgendwo"}])  # Strukturordner bleibt
    with pytest.raises(ServiceValidationError):
        await k.async_wechsel_setzen("drive", [{"quelle": "Scans", "ziel": ""}])  # Ziel fehlt
    with pytest.raises(ServiceValidationError):
        await k.async_vorschau("drive", "wechsel")  # nichts eingetragen
    lang = "Scans/" + "x" * 130 + " (1).pdf"  # lange Dateinamen bleiben, wie sie sind
    await k.async_wechsel_setzen("drive", [{"quelle": lang + "/", "ziel": "Neu"}])
    assert k.d["ziele"]["drive"]["wechsel"] == [{"quelle": lang, "ziel": "Neu"}]
    eigen.options.pop("drive_gemeinsam")
    k2 = await _neu(eigen, hass)  # Optionen geändert = Integration neu geladen
    with pytest.raises(ServiceValidationError):
        await k2.async_wechsel_setzen("drive", [{"quelle": "Scans", "ziel": "00 Eingang"}])  # nur ein Bereich
