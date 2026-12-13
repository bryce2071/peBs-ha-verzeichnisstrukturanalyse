"""Leere Ordner entfernen (Vorschau, Lauf, Struktur austragen, Rückgängig) und die Meldung an peBs Assistent nach
einem Lauf. Alles mit erfundenen Namen."""

from __future__ import annotations

from typing import Any

import pytest
from beispiele import baum
from ha_attrappe import ConfigEntry, ServiceValidationError
from test_ablauf import _fertig, _neu
from test_bereiche import ZWEITER, _angelegt, _zwei_bereiche

from pebs_ordnerstruktur import plan as plan_drive
from pebs_ordnerstruktur.const import GEMEINSAM


def test_leere_ordner_finden() -> None:
    wurzel = baum({"Voll/Brief.pdf": 1_000, "Halb/Unter/Notiz.txt": 10, "Nur Muell/.DS_Store": 6_148,
                   "Mit Papierkorb/#recycle/Alt.pdf": 5})
    for leer in ("Leer/Tiefer/Noch tiefer", "Halb/Leer", "00 Eingang/_Unsortiert", "_Duplikate/alt", "#recycle/x"):
        wurzel.ordner_anlegen(leer)
    leere = plan_drive.leere_ordner(wurzel, {"00 Eingang"})
    assert leere[0] == "Leer/Tiefer/Noch tiefer"  # tiefste zuerst
    assert set(leere) == {"Leer", "Leer/Tiefer", "Leer/Tiefer/Noch tiefer", "Halb/Leer", "00 Eingang/_Unsortiert",
                          "Nur Muell"}
    assert "00 Eingang" not in leere  # der Eingang bleibt, sein leerer Unterordner nicht
    assert not any(p.startswith(("_Duplikate", "#recycle")) for p in leere)


class _Dienste:
    """Nachbau von hass.services für den Dienst des Assistenten."""

    def __init__(self) -> None:
        self.aufrufe: list[dict[str, Any]] = []

    def has_service(self, domain: str, dienst: str) -> bool:
        return (domain, dienst) == ("pebs_assistent", "pfade_umziehen")

    async def async_call(self, domain: str, dienst: str, daten: dict[str, Any], blocking: bool = False,
                         return_response: bool = False) -> dict[str, Any]:
        self.aufrufe.append(daten)
        return {"ok": True, "geaendert": 1}


async def test_leere_ordner_entfernen_und_rueckgaengig() -> None:
    hass, nas, eigen = _zwei_bereiche()
    hass.services = _Dienste()
    assistent = ConfigEntry(domain="pebs_assistent", options={"import_ordner": "/home/Drive/Mein Eingang"})
    hass.config_entries.liste.append(assistent)
    k = await _neu(eigen, hass)
    await _angelegt(k, "drive")
    struktur_vorher = [o["pfad"] for o in k.d["ziele"]["drive"]["struktur"]["ordner"]]
    leer_struktur = [p for p in struktur_vorher if not any(x.startswith("/home/Drive/" + p + "/")
                                                         for x in nas.dateien)]
    assert leer_struktur, "Testdaten: es braucht leere Strukturordner"
    nas.ordner_anlegen("/home/Drive/Alt/Leer/Tiefer")
    nas.ordner_anlegen("/home/Drive/Mein Eingang")  # Import-Ordner des Assistenten: bleibt, auch leer
    dateien_vorher = dict(nas.rel_dateien())

    with pytest.raises(ServiceValidationError):
        await k.async_leere_entfernen("drive")  # ohne Vorschau nicht
    with pytest.raises(ServiceValidationError):
        await k.async_vorschau("gmail", "leer")
    await k.async_vorschau("drive", "leer", ["Alt"])  # nur in einem Ordner suchen
    await _fertig(k, "drive")
    v = k.d["ziele"]["drive"]["vorschau"]
    assert v["leere"] == ["Alt", "Alt/Leer", "Alt/Leer/Tiefer"] and v["nur"] == ["Alt"]  # der Ordner selbst zählt mit
    await k.async_vorschau("drive", "leer")
    await _fertig(k, "drive")
    v = k.d["ziele"]["drive"]["vorschau"]
    assert v["modus"] == "leer" and "Alt/Leer/Tiefer" in v["leere"] and "Mein Eingang" not in v["leere"]
    assert v["zahlen"]["struktur"] == len([p for p in leer_struktur if p in v["leere"]]) > 0
    eingang = [o["pfad"] for o in k.d["ziele"]["drive"]["struktur"]["ordner"] if o["kat"] == "eingang"]
    assert eingang and not set(eingang) & set(v["leere"])
    assert nas.rel_dateien() == dateien_vorher

    await k.async_leere_entfernen("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert (lauf["art"], lauf["status"], lauf["rueckgaengig"]) == ("leer", "fertig", "moeglich")
    assert lauf["zahlen"]["aufgeloest"] == len(v["leere"])
    assert "/home/Drive/Alt/Leer" not in nas.ordner and "/home/Drive/Mein Eingang" in nas.ordner
    assert nas.rel_dateien() == dateien_vorher  # keine einzige Datei weg
    rest = [o["pfad"] for o in k.d["ziele"]["drive"]["struktur"]["ordner"]]
    assert not set(rest) & set(v["leere"]) and set(eingang) <= set(rest)
    assert {o["pfad"] for o in lauf["struktur_entfernt"]} == set(struktur_vorher) - set(rest)
    genannt = {o["rel"] for o in k.ablageorte(mit_ordnern=True)["ordner"] if o["ziel"] == "drive"}
    assert genannt and not genannt & set(v["leere"])  # andere Integrationen sehen dort nicht mehr nach
    assert hass.services.aufrufe == []  # nichts verschoben – nichts zu melden

    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "drive")
    assert k.d["laeufe"][0]["status"] == "fertig"
    assert "/home/Drive/Alt/Leer/Tiefer" in nas.ordner
    assert [o["pfad"] for o in k.d["ziele"]["drive"]["struktur"]["ordner"]] == sorted(struktur_vorher,
                                                                                      key=str.casefold)


async def test_assistent_bekommt_die_neuen_wege() -> None:
    hass, nas, eigen = _zwei_bereiche()
    hass.services = _Dienste()
    police = nas.dateien[f"{ZWEITER}/Alt/Versicherung/Hausrat Police.pdf"]
    nas.datei("/home/Drive/Scans/Kopie Police.pdf", police)  # liegt drüben schon → Duplikat
    k = await _neu(eigen, hass)
    await _angelegt(k, GEMEINSAM)
    await k.async_wechsel_setzen("drive", [{"quelle": "Kinder", "ziel": "08 Familie"},
                                           {"quelle": "Scans/Kopie Police.pdf", "ziel": "02 Versicherungen"}])
    await k.async_vorschau("drive", "wechsel")
    await _fertig(k, "drive")
    await k.async_wechseln("drive")
    await _fertig(k, "drive")
    lauf = k.d["laeufe"][0]
    assert lauf["assistent"] == {"wege": 2, "geaendert": 1}
    wege = hass.services.aufrufe[-1]["wege"]
    assert {"von": "/home/Drive/Kinder", "nach": f"{ZWEITER}/08 Familie/Kinder"} in wege
    dup = [w for w in wege if w["von"] == "/home/Drive/Scans/Kopie Police.pdf"]
    assert dup and dup[0]["nach"].startswith(ZWEITER + "/") and dup[0]["nach"].endswith("Hausrat Police.pdf")

    # Rückgängig meldet den Weg zurück
    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, "drive")
    zurueck = hass.services.aufrufe[-1]["wege"]
    assert {"von": f"{ZWEITER}/08 Familie/Kinder", "nach": "/home/Drive/Kinder"} in zurueck
