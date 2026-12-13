"""Einzelne Dateien löschen (Dienst „dateien_loeschen“): nur Dateien aus dem eingelesenen Stand, nie Ordner, nie in
System- oder Duplikate-Ordnern; Lauf mit Protokoll, ohne Rückgängig. Alles mit erfundenen Namen."""

from __future__ import annotations

import pytest
from ha_attrappe import ServiceValidationError
from test_ablauf import _fertig, _neu, _umgebung

from pebs_ordnerstruktur.webdav import FehltWebDav, WebDavFehler


async def test_dateien_loeschen() -> None:
    hass, nas, eigen = _umgebung()
    nas.datei("/home/Drive/Alt/Passwortliste.csv", b"name,passwort\nmuster,geheim\n")
    nas.datei("/home/Drive/Alt/Bilder/Bildschirmfoto Tresor.jpg", b"\xff\xd8 bild")
    nas.datei("/home/Drive/Alt/Bilder/Urlaub.jpg", b"\xff\xd8 urlaub")
    nas.datei("/home/Drive/_Duplikate/2026-01-01 1200/Kopie.pdf", b"%PDF kopie")
    k = await _neu(eigen, hass)

    with pytest.raises(ServiceValidationError):  # ohne eingelesenen Stand nicht
        await k.async_dateien_loeschen("drive", ["Alt/Passwortliste.csv"])
    await k.async_einlesen("drive")
    await _fertig(k, "drive")
    vorher = dict(nas.rel_dateien())

    for falsch in (["Alt/Bilder"], ["Alt/Gibt es nicht.pdf"], ["_Duplikate/2026-01-01 1200/Kopie.pdf"],
                   ["Alt/../Alt/Passwortliste.csv"], [""]):
        with pytest.raises(ServiceValidationError):
            await k.async_dateien_loeschen("drive", falsch)
    with pytest.raises(ServiceValidationError):
        await k.async_dateien_loeschen("gmail", ["Alt/Passwortliste.csv"])
    assert nas.rel_dateien() == vorher  # nichts gelöscht

    antwort = await k.async_dateien_loeschen(
        "drive", ["/Alt/Passwortliste.csv", "Alt\\Bilder\\Bildschirmfoto Tresor.jpg", "alt/passwortliste.csv"])
    assert antwort == {"gestartet": True, "dateien": 2}  # doppelt genannt zählt einmal
    await _fertig(k, "drive")
    rest = nas.rel_dateien()
    assert "Alt/Passwortliste.csv" not in rest and "Alt/Bilder/Bildschirmfoto Tresor.jpg" not in rest
    assert rest == {p: d for p, d in vorher.items()
                    if p not in ("Alt/Passwortliste.csv", "Alt/Bilder/Bildschirmfoto Tresor.jpg")}
    assert "/home/Drive/Alt/Bilder" in nas.ordner  # Ordner bleiben

    lauf = k.d["laeufe"][0]
    assert lauf["art"] == "dateien_loeschen" and lauf["status"] == "fertig" and lauf["rueckgaengig"] is None
    assert lauf["zahlen"]["dateien"] == 2 and lauf["zahlen"]["fehler"] == 0
    details = await k.lauf_details(lauf["id"])
    assert [e["op"] for e in details["eintraege"]] == ["loeschen", "loeschen"]
    assert all(e["ok"] for e in details["eintraege"])
    # der eingelesene Stand kennt die Dateien nicht mehr – ein zweites Löschen wird abgelehnt
    with pytest.raises(ServiceValidationError):
        await k.async_dateien_loeschen("drive", ["Alt/Passwortliste.csv"])
    liste = k.dateien_liste("drive", ["Alt"])
    assert [d["pfad"] for d in liste["dateien"]] == ["Alt/Bilder/Urlaub.jpg"]


async def test_dateien_loeschen_fehlt_inzwischen() -> None:
    """Ist eine Datei seit dem Einlesen verschwunden, steht das als Fehler im Lauf – die anderen werden gelöscht."""
    hass, nas, eigen = _umgebung()
    nas.datei("/home/Drive/Alt/Eins.txt", b"eins")
    nas.datei("/home/Drive/Alt/Zwei.txt", b"zwei")
    k = await _neu(eigen, hass)
    await k.async_einlesen("drive")
    await _fertig(k, "drive")
    del nas.dateien["/home/Drive/Alt/Eins.txt"]
    await k.async_dateien_loeschen("drive", ["Alt/Eins.txt", "Alt/Zwei.txt"])
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["status"] == "teilweise" and lauf["zahlen"] == {"dateien": 1, "bytes": 4, "fehler": 1}
    assert "Alt/Zwei.txt" not in nas.rel_dateien()


async def test_webdav_loescht_nie_einen_ordner() -> None:
    hass, nas, eigen = _umgebung()
    nas.datei("/home/Drive/Ordner/Datei.txt", b"x")
    k = await _neu(eigen, hass)
    dav = k._webdav("drive")
    with pytest.raises(WebDavFehler):
        await dav.datei_loeschen("Ordner")
    with pytest.raises(FehltWebDav):
        await dav.datei_loeschen("Ordner/Fehlt.txt")
    assert "/home/Drive/Ordner/Datei.txt" in nas.dateien
    await dav.datei_loeschen("Ordner/Datei.txt")
    assert "/home/Drive/Ordner/Datei.txt" not in nas.dateien and "/home/Drive/Ordner" in nas.ordner
