"""Zwei Drive-Bereiche (eigener Drive-Ordner und ein zweiter, z. B. gemeinsamer Ordner), die Ablageorte für andere
peBs-Integrationen, feste Ziele einzelner Dateien (Einordnen durch Claude) und das Nachziehen der Struktur."""

from __future__ import annotations

import pytest
from ha_attrappe import ServiceValidationError
from test_ablauf import _fertig, _inhalt, _neu, _umgebung

from pebs_ordnerstruktur import config_flow
from pebs_ordnerstruktur.const import CONF_DRIVE_GEMEINSAM, CONF_DRIVE_ORDNER, GEMEINSAM

ZWEITER = "/Familie"  # frei erfunden
FAMILIE = {
    "Alt/Versicherung/Hausrat Police.pdf": 300_000,
    "Alt/Versicherung/Kfz Beitragsrechnung.pdf": 200_000,
    "Alt/Bank/Kontoauszug_2022-03.pdf": 110_000,
    "Alt/Garten/Hochbeet Plan.pdf": 90_000,
    "Alt/Garten/Notiz.txt": 1_000,
    "Alt/Brief vom Amt.pdf": 40_000,
    "Alt/Scan_0042.pdf": 30_000,
    "Urlaub 2022/Hotel Buchung.pdf": 80_000,
}


def _zwei_bereiche():
    hass, nas, eigen = _umgebung()
    for rel, groesse in FAMILIE.items():
        nas.datei(f"{ZWEITER}/{rel}", _inhalt(rel, groesse))
    eigen.options[CONF_DRIVE_GEMEINSAM] = ZWEITER
    return hass, nas, eigen


def _familie(nas) -> dict[str, bytes]:
    praefix = ZWEITER + "/"
    return {p[len(praefix):]: d for p, d in nas.dateien.items() if p.startswith(praefix)}


async def _angelegt(k, ziel: str) -> None:
    await k.async_ueberlegen(ziel)
    await _fertig(k, ziel)
    assert k.d["ziele"][ziel]["fehler"] is None, k.d["ziele"][ziel]["fehler"]
    await k.async_anlegen(ziel)
    await _fertig(k, ziel)
    assert k.zustand(ziel)["phase"] == "angelegt"


async def test_zwei_bereiche_mit_eigener_struktur_und_ablageorten() -> None:
    hass, nas, eigen = _zwei_bereiche()
    k = await _neu(eigen, hass)
    assert k.ziele == ["drive", GEMEINSAM]
    assert k.name("drive") == "Meine Dateien" and k.name(GEMEINSAM) == "Familie"
    assert k.daten()["ziele"][GEMEINSAM]["wurzel"] == ZWEITER

    # Noch nichts angelegt: Bereiche ohne Struktur, keine Themen
    orte = k.ablageorte()
    assert [b["ziel"] for b in orte["bereiche"]] == ["drive", GEMEINSAM]
    assert not any(b["struktur"] for b in orte["bereiche"]) and orte["themen"] == {}

    vorher_meine = dict(nas.rel_dateien())
    await k.async_ueberlegen(GEMEINSAM)
    await _fertig(k, GEMEINSAM)
    assert k.zustand(GEMEINSAM)["phase"] == "vorschlag"
    assert k.zustand("drive")["phase"] == "neu"  # der andere Bereich bleibt, wie er ist
    assert nas.rel_dateien() == vorher_meine

    # Eingelesen, aber noch ohne Struktur: vorhandene Ordner nach ihrer Empfehlung (geschätzt)
    orte = k.ablageorte(["versicherungen", "finanzen/konten", "haus"])
    assert not any(b["struktur"] for b in orte["bereiche"])
    vers = orte["themen"]["versicherungen"]
    assert [o["pfad"] for o in vers] == [f"{ZWEITER}/Alt/Versicherung"] and vers[0]["geschaetzt"]
    konten = orte["themen"]["finanzen/konten"]
    assert [o["rel"] for o in konten] == ["Alt/Bank"] and konten[0]["ersatz"] and konten[0]["geschaetzt"]
    assert [o["rel"] for o in orte["themen"]["haus"]] == ["Alt/Garten"]
    assert "Alt" not in {o["rel"] for t in orte["themen"].values() for o in t}  # unklar: nicht geschätzt
    await k.async_anlegen(GEMEINSAM)
    await _fertig(k, GEMEINSAM)
    assert any(p == f"{ZWEITER}/02 Versicherungen" for p in nas.ordner)
    assert "02 Versicherungen" not in nas.rel_ordner()  # nicht in „Meine Dateien“
    await _angelegt(k, "drive")

    orte = k.ablageorte(["versicherungen", "finanzen/konten", "eingang"], mit_ordnern=True)
    bereiche = {b["ziel"]: b for b in orte["bereiche"]}
    assert bereiche["drive"]["eingang"] == "/home/Drive/00 Eingang" and not bereiche["drive"]["gemeinsam"]
    assert bereiche[GEMEINSAM]["eingang"] == f"{ZWEITER}/00 Eingang" and bereiche[GEMEINSAM]["gemeinsam"]
    assert bereiche[GEMEINSAM]["unsortiert"] == f"{ZWEITER}/00 Eingang/_Unsortiert"
    vers = {o["ziel"]: o for o in orte["themen"]["versicherungen"]}
    assert vers["drive"]["pfad"] == "/home/Drive/02 Versicherungen"
    assert vers[GEMEINSAM]["pfad"] == f"{ZWEITER}/02 Versicherungen" and vers[GEMEINSAM]["vorhanden"] is True
    assert len(orte["themen"]["versicherungen"]) == 2  # mit Struktur nur deren Ordner, nichts mehr geschätzt
    assert not any(o.get("geschaetzt") for t in orte["themen"].values() for o in t)
    konten = {o["ziel"]: o for o in orte["themen"]["finanzen/konten"]}
    assert konten["drive"]["rel"] == "01 Finanzen/Konten & Karten" and "ersatz" not in konten["drive"]
    assert konten[GEMEINSAM].get("ersatz") and konten[GEMEINSAM]["rel"] == "01 Finanzen"  # kein Unterordner dort
    assert all(o["pfad"].startswith(("/home/Drive/", ZWEITER + "/")) for o in orte["ordner"])
    assert any(o["thema"] == "finanzen/konten" and o["name"] == "Finanzen › Konten & Karten" for o in orte["ordner"])
    assert k.ablageorte(ziel=GEMEINSAM)["bereiche"][0]["ziel"] == GEMEINSAM

    # Neustart: beide Bereiche behalten ihre Struktur
    k2 = await _neu(eigen, hass)
    assert (k2.d["ziele"][GEMEINSAM]["struktur"] or {}).get("ordner")
    assert k2.ablageorte(["versicherungen"])["themen"]["versicherungen"]


async def test_feste_ziele_einzelner_dateien_und_rueckgaengig() -> None:
    hass, nas, eigen = _zwei_bereiche()
    k = await _neu(eigen, hass)
    await _angelegt(k, GEMEINSAM)
    vorher = dict(_familie(nas))
    meine = dict(nas.rel_dateien())

    # Dateiliste (für Claude): Ziel nach den Regeln, unklar = leer
    liste = k.dateien_liste(GEMEINSAM, ["Alt"])
    regel = {d["pfad"]: d["regel"] for d in liste["dateien"]}
    assert regel["Alt/Versicherung/Hausrat Police.pdf"] == "02 Versicherungen"
    assert regel["Alt/Scan_0042.pdf"] is None
    assert liste["gesamt"] == 7 and not liste["gekuerzt"] and liste["fehlend"] == []
    nur = k.dateien_liste(GEMEINSAM, ["Alt", "Gibt es nicht"], nur_unklar=True)
    assert "Alt/Scan_0042.pdf" in {d["pfad"] for d in nur["dateien"]} and nur["fehlend"] == ["Gibt es nicht"]
    assert len(k.dateien_liste(GEMEINSAM, ["Alt"], max_dateien=2)["dateien"]) == 2

    # Feste Ziele: der Scan ins Amt, eine Datei aus dem Garten-Ordner (der sonst als Ganzes wandert) woandershin
    with pytest.raises(ServiceValidationError):  # Datei außerhalb der Quelle
        await k.async_auswahl_setzen(GEMEINSAM, [{"quelle": "Alt", "art": "je_datei",
                                                   "dateien": {"Urlaub 2022/Hotel Buchung.pdf": "12 Reisen"}}])
    feste = {"Alt/Scan_0042.pdf": "10 Behörden & Dokumente", "Alt/Garten/Notiz.txt": "15 Wissen & Vorlagen/Notizen"}
    antwort = await k.async_auswahl_setzen(GEMEINSAM, [
        {"quelle": "Alt", "art": "je_datei", "dateien": feste},
        {"quelle": "Alt/Garten", "art": "unterordner", "ziel": "05 Haus & Wohnen"}])
    assert antwort["dateien"] == 2
    assert k.dateien_liste(GEMEINSAM, ["Alt"])["dateien"][0]["fest"] in (None, *feste.values())
    # Die Karte schickt die Auswahl ohne „dateien“ – die festen Ziele bleiben
    await k.async_auswahl_setzen(GEMEINSAM, [{"quelle": "Alt", "art": "je_datei", "ziel": None},
                                             {"quelle": "Alt/Garten", "art": "unterordner", "ziel": "05 Haus & Wohnen"}])
    assert next(a for a in k.d["ziele"][GEMEINSAM]["auswahl"] if a["quelle"] == "Alt")["dateien"] == feste

    await k.async_vorschau(GEMEINSAM)
    await _fertig(k, GEMEINSAM)
    assert k.daten()["ziele"][GEMEINSAM]["vorschau"], k.d["ziele"][GEMEINSAM]["fehler"]
    assert _familie(nas) == vorher  # die Vorschau ändert nichts
    await k.async_aufloesen(GEMEINSAM)
    await _fertig(k, GEMEINSAM)
    lauf = k.d["laeufe"][0]
    assert lauf["ziel"] == GEMEINSAM and lauf["status"] == "fertig", lauf
    jetzt = _familie(nas)
    assert "10 Behörden & Dokumente/Scan_0042.pdf" in jetzt  # festes Ziel statt „_Unsortiert“
    assert "15 Wissen & Vorlagen/Notizen/Notiz.txt" in jetzt  # aus dem Ordner geholt, der als Ganzes wandert
    assert "05 Haus & Wohnen/Garten/Hochbeet Plan.pdf" in jetzt
    assert "02 Versicherungen/Haus & Hausrat/Hausrat Police.pdf" in jetzt or any(
        p.startswith("02 Versicherungen/") and p.endswith("Hausrat Police.pdf") for p in jetzt)
    assert not any(p.startswith("Alt/") for p in jetzt) and len(jetzt) == len(vorher)
    assert nas.rel_dateien() == meine  # „Meine Dateien“ unberührt

    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, GEMEINSAM)
    assert _familie(nas) == vorher


async def test_ordner_der_struktur_umbenennen_zieht_ablageorte_mit() -> None:
    hass, nas, eigen = _zwei_bereiche()
    k = await _neu(eigen, hass)
    await _angelegt(k, GEMEINSAM)
    alt = "02 Versicherungen"
    neu = "02 Versicherung & Vorsorge"
    await k.async_umbau_setzen(GEMEINSAM, [{"quelle": alt, "ziel": neu}])
    await k.async_vorschau(GEMEINSAM, "umbau")
    await _fertig(k, GEMEINSAM)
    await k.async_umbauen(GEMEINSAM)
    await _fertig(k, GEMEINSAM)
    lauf = k.d["laeufe"][0]
    assert lauf["status"] == "fertig" and f"{ZWEITER}/{neu}" in nas.ordner
    pfade = [o["pfad"] for o in k.ablageorte(["versicherungen"])["themen"]["versicherungen"]]
    assert pfade == [f"{ZWEITER}/{neu}"]
    unter = [e["pfad"] for e in k.d["ziele"][GEMEINSAM]["struktur"]["ordner"] if e.get("kat") == "versicherungen"]
    assert unter and all(p.startswith(neu) for p in unter)

    await k.async_rueckgaengig(lauf["id"])
    await _fertig(k, GEMEINSAM)
    pfade = [o["pfad"] for o in k.ablageorte(["versicherungen"])["themen"]["versicherungen"]]
    assert pfade == [f"{ZWEITER}/{alt}"] and f"{ZWEITER}/{alt}" in nas.ordner


def test_einstellungen_zweiter_ordner_bereinigen() -> None:
    werte = config_flow._bereinigen({CONF_DRIVE_ORDNER: "home/Drive/", CONF_DRIVE_GEMEINSAM: " Familie/ "})
    assert werte[CONF_DRIVE_ORDNER] == "/home/Drive" and werte[CONF_DRIVE_GEMEINSAM] == "/Familie"
    assert config_flow._bereinigen({CONF_DRIVE_GEMEINSAM: ""})[CONF_DRIVE_GEMEINSAM] == ""


async def test_einstellungen_zweiter_ordner_pruefen() -> None:
    hass, nas, eigen = _zwei_bereiche()
    basis = {**config_flow._bereinigen({}), "webdav_eintrag": "w1", "imap_eintrag": "keiner"}
    assert await config_flow.pruefen(hass, {**basis, CONF_DRIVE_GEMEINSAM: ZWEITER}) == {}
    assert await config_flow.pruefen(hass, {**basis, CONF_DRIVE_GEMEINSAM: "/Gibt es nicht"}) == {
        CONF_DRIVE_GEMEINSAM: "gemeinsam_fehlt"}
    assert await config_flow.pruefen(hass, {**basis, CONF_DRIVE_GEMEINSAM: "/home/Drive/Familie"}) == {
        CONF_DRIVE_GEMEINSAM: "bereiche_ueberschneiden"}
