"""Ganze Abläufe im Koordinator: überlegen → anlegen → Vorschau → auflösen → rückgängig (Drive und Gmail)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from beispiele import DRIVE as DRIVE_DATEIEN
from ha_attrappe import ConfigEntry, HomeAssistant, ServiceValidationError, Store
from nas import NAS
from postfach import KORB, FakeIMAP, Postfach

from pebs_ordnerstruktur import gmail as gmail_modul
from pebs_ordnerstruktur.const import STANDARD
from pebs_ordnerstruktur.koordinator import Ordnerstruktur, kat_raten


def _inhalt(pfad: str, groesse: int) -> bytes:
    roh = (pfad + "|").encode()
    return (roh * (min(groesse, 4000) // len(roh) + 1))[:min(groesse, 4000)]


@pytest.fixture
def postfach(monkeypatch: pytest.MonkeyPatch) -> Postfach:
    p = Postfach()
    FakeIMAP.postfach = p
    monkeypatch.setattr(gmail_modul.imaplib, "IMAP4_SSL", FakeIMAP)
    return p


def _umgebung(postfach: Postfach | None = None) -> tuple[HomeAssistant, NAS, ConfigEntry]:
    Store.daten.clear()
    hass = HomeAssistant()
    nas = NAS()
    dateien = {p: _inhalt(p, g) for p, g in DRIVE_DATEIEN.items()}
    dateien["Scans/Kontoauszug_2023-01 (1).pdf"] = dateien["Dokumente/Bank/Kontoauszug_2023-01.pdf"]
    nas.drive(dateien)
    hass.sitzung = nas
    hass.config_entries.liste += [
        ConfigEntry("webdav", {"url": nas.basis, "username": "peter", "password": "x"}, entry_id="w1",
                    title="peter@nas"),
        ConfigEntry("pebs_kk_leistungen", options={"drive_ordner": "/home/Drive/Gesundheit"}, entry_id="kk",
                    title="peBs Krankenkassenleistungen"),
    ]
    if postfach is not None:
        hass.config_entries.liste.append(ConfigEntry("imap", {"server": "imap.gmail.com", "port": 993,
                                                              "username": "ich@gmail.com", "password": "richtig"},
                                                     entry_id="i1", title="ich@gmail.com"))
    eigen = ConfigEntry(options=dict(STANDARD), entry_id="o1")
    hass.config_entries.liste.append(eigen)
    return hass, nas, eigen


async def _fertig(k: Ordnerstruktur, ziel: str) -> None:
    for _ in range(200):
        task = k.jobs.get(ziel)
        if task is None or task.done():
            break
        await asyncio.sleep(0)
    await asyncio.gather(*[t for t in k.jobs.values()], return_exceptions=True)
    assert not k.job.get(ziel)


async def _neu(eigen: ConfigEntry, hass: HomeAssistant) -> Ordnerstruktur:
    k = Ordnerstruktur(hass, eigen)
    eigen.runtime_data = k
    await k.async_laden()
    return k


async def test_drive_ganzer_ablauf() -> None:
    hass, nas, eigen = _umgebung()
    vorher = dict(nas.rel_dateien())
    k = await _neu(eigen, hass)
    assert k.ziele == ["drive"]

    # 1. überlegen
    await k.async_ueberlegen("drive")
    await _fertig(k, "drive")
    zd = k.d["ziele"]["drive"]
    assert zd["fehler"] is None, zd["fehler"]
    pfade = [e["pfad"] for e in zd["vorschlag"]["ordner"]]
    assert "01 Finanzen/Konten & Karten" in pfade
    assert k.d["laeufe"][0]["titel"] == "Struktur überlegt" and k.d["laeufe"][0]["status"] == "fertig"
    bestand = {o["pfad"]: o for o in k.bestand["drive"]["ordner"]}
    assert bestand["Gesundheit"]["genutzt_von"] == ["peBs Krankenkassenleistungen"]
    assert k.zustand("drive")["phase"] == "vorschlag"
    assert nas.rel_dateien() == vorher  # nur gelesen

    # 2. OK – anlegen (ohne Archiv)
    liste = [{**e, "wahl": e["pfad"] != "98 Archiv"} for e in zd["vorschlag"]["ordner"]]
    await k.async_anlegen("drive", liste)
    await _fertig(k, "drive")
    assert "01 Finanzen/Konten & Karten" in nas.rel_ordner() and "98 Archiv" not in nas.rel_ordner()
    anlegen = k.d["laeufe"][0]
    assert anlegen["titel"] == "Struktur angelegt" and anlegen["rueckgaengig"] == "moeglich"
    assert k.zustand("drive")["phase"] == "angelegt"

    # 3. Auswahl + Vorschau
    bestand = {o["pfad"]: o["vorschlag"] for o in k.bestand["drive"]["ordner"]}
    assert "01 Finanzen" not in bestand  # gehört jetzt zur Struktur
    auswahl = [{"quelle": q, "ziel": bestand[q]["ziel"], "art": bestand[q]["art"]}
               for q in (".", "Dokumente", "Scans", "Haus", "Kinder", "AXA")]
    await k.async_auswahl_setzen("drive", auswahl)
    with pytest.raises(ServiceValidationError):
        await k.async_aufloesen("drive")  # ohne Vorschau nicht
    await k.async_vorschau("drive")
    await _fertig(k, "drive")
    vorschau = k.daten()["ziele"]["drive"]["vorschau"]
    assert vorschau and vorschau["zahlen"]["duplikate"] == 1, k.d["ziele"]["drive"]["fehler"]
    assert k.zustand("drive")["phase"] == "vorschau"
    assert nas.rel_dateien() == vorher

    # 4. auflösen
    await k.async_aufloesen("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["titel"] == "Aufgelöst" and lauf["status"] == "fertig", lauf
    jetzt = nas.rel_dateien()
    assert "01 Finanzen/Konten & Karten/Kontoauszug_2023-01.pdf" in jetzt
    assert "02 Versicherungen/AXA/Beitragsrechnung 2025.pdf" in jetzt
    assert "08 Familie/Schule & Kita/Zeugnis 2024.pdf" in jetzt
    assert any(p.startswith("_Duplikate/") and p.endswith("Kontoauszug_2023-01 (1).pdf") for p in jetzt)
    assert not any(p.startswith(("Dokumente/", "Scans/", "Kinder/", "Haus/", "AXA/")) for p in jetzt)
    assert {"Dokumente", "Scans", "Kinder", "Haus", "AXA"}.isdisjoint(nas.rel_ordner())
    assert len(jetzt) == len(vorher)  # nichts verloren
    assert lauf["zahlen"]["duplikate"] == 1 and lauf["zahlen"]["aufgeloest"] >= 5
    assert lauf["rueckgaengig"] == "moeglich"
    assert k.d["ziele"]["drive"]["auswahl"] == []
    details = await k.lauf_details(lauf["id"])
    assert details["gesamt"] == lauf["eintraege"] > 0

    # Neustart: Läufe und Struktur bleiben, Pläne nicht
    k2 = await _neu(eigen, hass)
    assert k2.d["laeufe"][0]["id"] == lauf["id"]
    assert (k2.d["ziele"]["drive"]["struktur"] or {}).get("ordner")

    # 5. rückgängig: Auflösen, dann Anlegen
    await k2.async_rueckgaengig(lauf["id"])
    await _fertig(k2, "drive")
    assert k2.d["laeufe"][0]["titel"] == "Rückgängig gemacht", k2.d["laeufe"][0]
    assert nas.rel_dateien() == vorher, sorted(set(nas.rel_dateien()) ^ set(vorher))
    assert k2._lauf(lauf["id"])["rueckgaengig"] == "erledigt"
    await k2.async_rueckgaengig(anlegen["id"])
    await _fertig(k2, "drive")
    assert not any(o.startswith(("00 Eingang", "01 Finanzen")) for o in nas.rel_ordner())
    assert k2.d["ziele"]["drive"]["struktur"] is None
    with pytest.raises(ServiceValidationError):
        await k2.async_rueckgaengig(lauf["id"])


async def test_drive_duplikate_loeschen_und_abbrechen() -> None:
    hass, nas, eigen = _umgebung()
    k = await _neu(eigen, hass)
    await k.async_ueberlegen("drive")
    await _fertig(k, "drive")
    await k.async_anlegen("drive")
    await _fertig(k, "drive")
    b = {o["pfad"]: o["vorschlag"] for o in k.bestand["drive"]["ordner"]}
    # Duplikate werden innerhalb der Auswahl und gegen die neue Struktur gesucht
    await k.async_auswahl_setzen("drive", [
        {"quelle": "Scans", "ziel": b["Scans"]["ziel"], "art": "je_datei"},
        {"quelle": "Dokumente/Bank", "ziel": b["Dokumente/Bank"]["ziel"], "art": b["Dokumente/Bank"]["art"]}])
    await k.async_vorschau("drive")
    await _fertig(k, "drive")
    await k.async_aufloesen("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["quarantaene"] and any(p.startswith("_Duplikate/") for p in nas.rel_dateien())
    await k.async_duplikate_loeschen(lauf["id"])
    await _fertig(k, "drive")
    assert not any(p.startswith("_Duplikate") for p in set(nas.rel_dateien()) | nas.rel_ordner())
    assert k._lauf(lauf["id"])["duplikate_geloescht"]

    # Abbrechen mitten im Auflösen: Erledigtes steht im Protokoll und lässt sich zurückdrehen
    b = {o["pfad"]: o["vorschlag"] for o in k.bestand["drive"]["ordner"]}
    await k.async_auswahl_setzen("drive", [{"quelle": "Dokumente", "ziel": None, "art": "je_datei"}])
    await k.async_vorschau("drive")
    await _fertig(k, "drive")
    vorher = dict(nas.rel_dateien())
    alt_request = nas.request
    zaehler = {"n": 0}

    def request(methode: str, url: str, **kw: Any) -> Any:
        if methode == "MOVE":
            zaehler["n"] += 1
            if zaehler["n"] == 3:
                k.async_abbrechen("drive")
        return alt_request(methode, url, **kw)

    nas.request = request  # type: ignore[method-assign]
    await k.async_aufloesen("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["status"] == "abgebrochen" and lauf["rueckgaengig"] == "moeglich"
    assert nas.rel_dateien() != vorher
    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "drive")
    assert nas.rel_dateien() == vorher


async def test_vorschlag_von_hand_und_kategorien_raten() -> None:
    hass, _nas, eigen = _umgebung()
    k = await _neu(eigen, hass)
    with pytest.raises(ServiceValidationError, match="Auffangordner"):
        await k.async_vorschlag_setzen("drive", ["01 Geld/Konten"])
    await k.async_vorschlag_setzen("drive", ["00 Eingang", "01 Geld/Konten", "03 Verträge & Abos/Handy", "#x" * 0 + "X"])
    liste = {e["pfad"]: e for e in k.d["ziele"]["drive"]["vorschlag"]["ordner"]}
    assert liste["01 Geld"]["kat"] == "finanzen" and liste["01 Geld/Konten"]["unter"] == "konten"
    assert liste["03 Verträge & Abos/Handy"]["unter"] == "telefon"
    assert kat_raten("04 Steuern/2024", "drive") == ("steuern", "jahr:2024")
    with pytest.raises(ServiceValidationError):
        await k.async_vorschlag_setzen("drive", ["00 Eingang", "@eaDir/x"])


async def test_gmail_ganzer_ablauf(postfach: Postfach) -> None:
    hass, _nas, eigen = _umgebung(postfach)
    for i in range(12):
        postfach.mail(100 + i, "Amazon.de <bestellung@amazon.de>", f"Ihre Bestellung {i}", f"<am{i}@x>",
                      ["Rechnungen", "INBOX"])
    for i in range(11):
        postfach.mail(200 + i, "Shop <news@shop.de>", f"Nur heute {i} % Rabatt", f"<n{i}@x>", ["INBOX"],
                      abmelde=True)
    for i in range(10):
        postfach.mail(400 + i, f"Freund {i} <f{i}@web.de>", "Hallo", f"<p{i + 10}@x>", ["INBOX"])
    postfach.mail(300, "Max <max@gmx.de>", "Grillen?", "<p1@x>", ["Kram"])
    postfach.mail(301, "Amazon.de <bestellung@amazon.de>", "Ihre Bestellung 0", "<am0@x>", ["Kram"])  # doppelt
    postfach.mail(302, "X <a@firma-xyz.de>", "Projekt", "<f1@x>", ["Kram"])
    vorher = {m: (set(d["labels"]), d["korb"]) for m, d in postfach.mails.items()}
    k = await _neu(eigen, hass)
    assert k.ziele == ["drive", "gmail"]

    await k.async_ueberlegen("gmail")
    await _fertig(k, "gmail")
    zd = k.d["ziele"]["gmail"]
    assert zd["fehler"] is None, zd["fehler"]
    pfade = [e["pfad"] for e in zd["vorschlag"]["ordner"]]
    assert {"Sonstiges", "Einkäufe & Bestellungen", "Newsletter & Werbung", "Persönlich"} <= set(pfade)

    await k.async_anlegen("gmail")
    await _fertig(k, "gmail")
    assert "Einkäufe & Bestellungen" in postfach.labels
    b = {o["pfad"]: o["vorschlag"] for o in k.bestand["gmail"]["ordner"]}
    assert set(b) == {"Rechnungen", "Kram"}
    await k.async_auswahl_setzen("gmail", [
        {"quelle": "Rechnungen", "ziel": b["Rechnungen"]["ziel"], "art": b["Rechnungen"]["art"]},
        {"quelle": "Kram", "ziel": None, "art": "je_datei"}])
    await k.async_vorschau("gmail")
    await _fertig(k, "gmail")
    vorschau = k.daten()["ziele"]["gmail"]["vorschau"]
    assert vorschau and vorschau["zahlen"]["duplikate"] == 1, k.d["ziele"]["gmail"]["fehler"]

    await k.async_aufloesen("gmail")
    await _fertig(k, "gmail")
    lauf = k.d["laeufe"][0]
    assert lauf["titel"] == "Aufgelöst" and lauf["status"] == "fertig", lauf
    assert "Rechnungen" not in postfach.labels and "Kram" not in postfach.labels
    assert postfach.mails[301]["korb"]
    assert "Persönlich" in postfach.mails[300]["labels"]
    assert postfach.mails[100]["labels"] >= {"INBOX"}
    assert lauf["zahlen"]["dateien"] == 14 and lauf["zahlen"]["aufgeloest"] == 2

    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "gmail")
    nachher = {m: (set(d["labels"]), d["korb"]) for m, d in postfach.mails.items()}
    assert nachher == vorher, {m: (vorher[m], nachher[m]) for m in vorher if vorher[m] != nachher[m]}
    assert KORB not in postfach.labels


async def test_gleichzeitig_nur_ein_ablauf_je_ziel() -> None:
    hass, _nas, eigen = _umgebung()
    k = await _neu(eigen, hass)
    await k.async_ueberlegen("drive")
    with pytest.raises(ServiceValidationError, match="läuft gerade"):
        await k.async_einlesen("drive")
    await _fertig(k, "drive")
    with pytest.raises(ServiceValidationError, match="nicht eingerichtet"):
        await k.async_ueberlegen("gmail")
