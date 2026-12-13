"""Reine Logik: Einordnen, Vorschlag, Empfehlungen und Pläne (Drive und Gmail)."""

from __future__ import annotations

from beispiele import LABELS, PRUEFSUMMEN, STICHPROBE, baum

from pebs_ordnerstruktur import plan as plan_drive
from pebs_ordnerstruktur import plan_mail
from pebs_ordnerstruktur.mutf7 import dekodieren, kodieren, zitieren
from pebs_ordnerstruktur.ordnung import (
    DRIVE,
    datei_einordnen,
    einordnen,
    gleichbedeutend,
    mail_einordnen,
    norm,
    sauberer_pfad,
)
from pebs_ordnerstruktur.vorschlag import (
    dateien_einordnen,
    drive_bestand,
    drive_vorschlag,
    gmail_bestand,
    gmail_vorschlag,
)


# ---------------------------------------------------------------- Einordnen

def test_normalisieren() -> None:
    assert norm("Kontoauszug_Sparda-2023.PDF") == "kontoauszug sparda 2023 pdf"
    assert norm("TÜV Bericht") == "tuev bericht"
    assert norm("PayPal Übersicht") == "paypal uebersicht"


def test_dateien_einordnen() -> None:
    faelle = {
        "Kontoauszug_2023-01.pdf": ("finanzen", "konten"),
        "KFZ Versicherung.pdf": ("versicherungen", "kfz"),
        "TÜV Bericht 2024.pdf": ("fahrzeuge", "werkstatt"),
        "Rechnung Fernseher.pdf": ("einkaeufe", "belege"),
        "Heizungssteuerung Anleitung.pdf": ("haus", "energie"),
        "Steuerbescheid 2023.pdf": ("steuern", None),
        "IMG_0001.jpg": ("medien", "fotos"),
        "Zeugnis 2024.pdf": ("familie", "schule"),
        "Personalausweis Kopie.pdf": ("behoerden", "ausweise"),
        "Scan_0001.pdf": (None, None),
    }
    for name, (kat, unter) in faelle.items():
        e = datei_einordnen(name)
        assert (e.kat, e.unter) == (kat, unter), name
    assert datei_einordnen("Steuerbescheid 2023.pdf").jahr == 2023


def test_ausschluesse_und_fallen() -> None:
    assert einordnen("Datenbank Sicherung", DRIVE).kat != "finanzen"  # „bank“ in „Datenbank“
    assert einordnen("Powerbanks", DRIVE).kat != "finanzen"           # „bank“ in „Powerbank“
    # „Entgelte“ der Bank sind kein Gehalt, Kontobuchungen keine Reisebuchungen
    e = einordnen("Ihre Entgelte vom 2025 11 30", DRIVE)
    assert (e.kat, e.unter) == ("finanzen", "konten")
    assert einordnen("Entgeltinformation 2025", DRIVE).kat == "finanzen"
    e = einordnen("Entgeltabrechnung Januar", DRIVE)
    assert (e.kat, e.unter) == ("arbeit", "gehalt")
    e = einordnen("Export Alle Buchungen 2025", DRIVE)
    assert (e.kat, e.unter) == ("finanzen", "konten")
    assert einordnen("Kontoumsätze 2024", DRIVE).kat == "finanzen"
    assert einordnen("Hotelbuchung Rom", DRIVE).kat == "reisen"
    # Kochrezepte gehören nicht zu den Medikamenten – ein Rezept allein bleibt beim Arzt
    assert einordnen("Rezept Gurken Salat", DRIVE).kat != "gesundheit"  # ein Speisewort: lieber unklar als Arzt
    e = einordnen("Brot backen Rezept", DRIVE)
    assert (e.kat, e.unter) == ("wissen", "kochen")
    e = einordnen("Spareribs Marinade Rezept", DRIVE)
    assert (e.kat, e.unter) == ("wissen", "kochen")
    e = einordnen("Rezept Ibuprofen Hausarzt", DRIVE)
    assert e.kat == "gesundheit"
    assert einordnen("Rezept 2025 01", DRIVE).kat == "gesundheit"
    assert einordnen("Auflaufbremse Anhänger", DRIVE).kat != "wissen"
    assert einordnen("Hantelbank Aufbauanleitung", DRIVE).kat != "finanzen"
    assert einordnen("Heizungssteuerung", DRIVE).kat == "haus"         # „steuer“ in „…steuerung“
    assert einordnen("Kindergarten Anmeldung", DRIVE).kat == "familie"  # nicht „Garten“
    assert einordnen("Labor Werte", DRIVE).kat == "gesundheit"          # nicht „Abo“
    assert einordnen("Rezepte", DRIVE, ist_name=True).kat is None       # Kochen oder Arzt? unklar
    assert einordnen("Automatisierung", DRIVE).kat != "fahrzeuge"


def test_mails_einordnen() -> None:
    assert mail_einordnen("Amazon.de <x@amazon.de>", "Ihre Bestellung").kat == "einkaeufe"
    assert mail_einordnen("Shop <news@shop.de>", "Nur heute 20 % Rabatt", abmeldelink=True).kat == "newsletter"
    # Abmeldelink, aber Beleg im Betreff → kein Newsletter
    assert mail_einordnen("Telekom <rechnung@telekom.de>", "Ihre Rechnung", abmeldelink=True).kat == "vertraege"
    assert mail_einordnen("Max <m@gmx.de>", "Grillen?").kat == "persoenlich"
    assert mail_einordnen("Firma <a@unbekannt-xyz.de>", "Projekt").kat is None
    assert mail_einordnen("DAK <service@dak.de>", "Ihr Bonusheft").unter == "kasse"


def test_namen_vergleichen_und_saeubern() -> None:
    assert gleichbedeutend("Versicherung", {"versicherungen", "versicherung"})
    assert not gleichbedeutend("AXA", {"versicherungen", "versicherung"})
    assert gleichbedeutend("Steuer 2023", {"2023", "steuern", "steuer"})
    assert sauberer_pfad('A:B/"C"*?/  D. ') == "A B/C/D"


def test_mutf7() -> None:
    for t in ("Verträge & Abos", "Behörden", "A&B", "日本"):
        assert dekodieren(kodieren(t)) == t
    assert kodieren("Verträge") == "Vertr&AOQ-ge"
    assert zitieren('a"b') == '"a\\"b"'


# ---------------------------------------------------------------- Vorschlag und Empfehlungen (Drive)

def _drive() -> tuple:
    w = baum()
    ein = dateien_einordnen(w)
    return w, ein


def test_drive_vorschlag() -> None:
    w, ein = _drive()
    v = drive_vorschlag(w, ein, nummern=True)
    pfade = [e["pfad"] for e in v]
    assert pfade[0] == "00 Eingang"
    for p in ("01 Finanzen", "01 Finanzen/Konten & Karten", "02 Versicherungen", "04 Steuern/2023",
              "05 Haus & Wohnen/Heizung, PV & Energie", "08 Familie/Schule & Kita", "13 Fotos & Medien",
              "98 Archiv"):
        assert p in pfade, p
    assert "14 Technik & IT" not in pfade  # ohne Hinweise kein Ordner
    assert all(e["wahl"] for e in v)
    ohne = [e["pfad"] for e in drive_vorschlag(w, ein, nummern=False)]
    assert "Finanzen" in ohne and "Eingang" in ohne


def test_drive_empfehlungen() -> None:
    w, ein = _drive()
    v = drive_vorschlag(w, ein)
    b = {x["pfad"]: x for x in drive_bestand(w, ein, v, {"Gesundheit/Befunde": ["peBs Krankenkasse"]})}
    assert b["Dokumente"]["vorschlag"]["art"] == "je_datei"
    assert (b["Dokumente/Bank"]["vorschlag"]["ziel"], b["Dokumente/Bank"]["vorschlag"]["art"]) == ("01 Finanzen",
                                                                                                   "zusammen")
    assert (b["AXA"]["vorschlag"]["ziel"], b["AXA"]["vorschlag"]["art"]) == ("02 Versicherungen", "unterordner")
    assert b["Dokumente/Steuer 2023"]["vorschlag"]["ziel"] == "04 Steuern/2023"
    assert b["Haus"]["vorschlag"]["ziel"] == "05 Haus & Wohnen"  # heißt wie die Kategorie → Hauptordner
    assert b["Kinder/Schule"]["vorschlag"]["ziel"] == "08 Familie/Schule & Kita"
    assert b["Rezepte"]["vorschlag"]["sicherheit"] == "unklar"
    assert b["Gesundheit"]["genutzt_von"] == ["peBs Krankenkasse"]
    assert b["."]["vorschlag"]["art"] == "je_datei"


# ---------------------------------------------------------------- Plan (Drive)

def _plan(auswahl_quellen: list[str], pruefsummen: dict | None = None, dateien: dict | None = None) -> dict:
    w = baum(dateien)
    ein = dateien_einordnen(w)
    struktur = drive_vorschlag(w, ein)
    for e in struktur:
        w.ordner_anlegen(e["pfad"])
    b = {x["pfad"]: x["vorschlag"] for x in drive_bestand(w, ein, struktur)}
    auswahl = [{"quelle": q, "ziel": b[q]["ziel"], "art": b[q]["art"]} for q in auswahl_quellen]
    return plan_drive.planen(w, struktur, ein, auswahl, pruefsummen or {}, "2026-12-07 1305")


def _schritte(plan: dict) -> list[tuple]:
    return [(op["op"], op.get("pfad") or op.get("von"), op.get("nach")) for op in plan["ops"]]


def test_plan_drive() -> None:
    p = _plan([".", "Dokumente", "Scans", "Fotos", "Haus", "Kinder", "AXA", "Rezepte"], PRUEFSUMMEN)
    s = _schritte(p)
    assert ("verschieben", "AXA", "02 Versicherungen/AXA") in s  # ganzer Ordner in einem Schritt
    assert ("verschieben", "Dokumente/Bank/Kontoauszug_2023-01.pdf",
            "01 Finanzen/Konten & Karten/Kontoauszug_2023-01.pdf") in s
    assert ("verschieben", "Haus/Angebot Wärmepumpe.pdf",
            "05 Haus & Wohnen/Heizung, PV & Energie/Angebot Wärmepumpe.pdf") in s
    assert ("verschieben", "Kinder/Schule/Zeugnis 2024.pdf", "08 Familie/Schule & Kita/Zeugnis 2024.pdf") in s
    # Unklares nach „00 Eingang/_Unsortiert“ – direkt im Eingang würde peBs Assistent es als neue Dokumente importieren
    assert ("verschieben", "Scans/Scan_2024_01_15.pdf", "00 Eingang/_Unsortiert/Scans/Scan_2024_01_15.pdf") in s
    assert ("verschieben", "Unbenannt.pdf", "00 Eingang/_Unsortiert/Unbenannt.pdf") in s
    assert not [x for x in s if x[0] == "verschieben" and x[2] and x[2].startswith("00 Eingang/")
                and not x[2].startswith("00 Eingang/_Unsortiert/")]
    assert ("duplikat", "Scans/Kontoauszug_2023-01 (1).pdf",
            "_Duplikate/2026-12-07 1305/Scans/Kontoauszug_2023-01 (1).pdf") in s
    assert p["duplikate"][0]["behalten"] == "01 Finanzen/Konten & Karten/Kontoauszug_2023-01.pdf"
    # aufgelöste Ordner werden danach aufgeräumt – innere vor äußeren
    aufr = [x[1] for x in s if x[0] == "aufraeumen"]
    assert aufr.index("Kinder/Schule") < aufr.index("Kinder")
    assert p["zahlen"]["duplikate"] == 1 and p["zahlen"]["umbenannt"] == 0
    # jede Datei wird genau einmal bewegt
    bewegt = [x[1] for x in s if x[0] in ("verschieben", "duplikat")]
    assert len(bewegt) == len(set(bewegt))


def test_plan_namenskonflikt_und_verschachtelt() -> None:
    dateien = {"Alt/Rechnung.pdf": 10, "Alt/Unter/Rechnung.pdf": 20, "Neu/Rechnung.pdf": 30,
               "Versicherung/Police.pdf": 40}
    w = baum(dateien)
    ein = dateien_einordnen(w)
    struktur = [{"pfad": "00 Eingang", "kat": "eingang"}, {"pfad": "02 Versicherungen", "kat": "versicherungen"},
                {"pfad": "Ziel", "kat": None}]
    for e in struktur:
        w.ordner_anlegen(e["pfad"])
    w.datei_setzen("Ziel/rechnung.PDF", 99)  # gleicher Name, andere Groß-/Kleinschreibung, anderer Inhalt
    auswahl = [{"quelle": "Alt", "ziel": "Ziel", "art": "zusammen"},
               {"quelle": "Alt/Unter", "ziel": "Ziel", "art": "zusammen"},
               {"quelle": "Neu", "ziel": "Ziel", "art": "zusammen"}]
    p = plan_drive.planen(w, struktur, ein, auswahl, {}, "x")
    nach = sorted(op["nach"] for op in p["ops"] if op["op"] == "verschieben")
    assert nach == ["Ziel/Rechnung (2).pdf", "Ziel/Rechnung (3).pdf", "Ziel/Rechnung (4).pdf"]
    assert p["zahlen"]["umbenannt"] == 3
    # das tiefere „Alt/Unter“ kommt zuerst dran
    assert p["quellen"][0]["quelle"] == "Alt/Unter"


def test_duplikate_behalten_den_schoeneren_namen() -> None:
    from pebs_ordnerstruktur.baum import Datei

    q = {"A/Foto (1).jpg": Datei("Foto (1).jpg", 5, "2024"), "B/Foto.jpg": Datei("Foto.jpg", 5, "2024")}
    d = plan_drive.duplikate_bestimmen(q, {}, {"A/Foto (1).jpg": "x", "B/Foto.jpg": "x"})
    assert d == {"A/Foto (1).jpg": "B/Foto.jpg"}
    z = {"01 X/Foto.jpg": Datei("Foto.jpg", 5, "2025")}
    d = plan_drive.duplikate_bestimmen(q, z, {"A/Foto (1).jpg": "x", "B/Foto.jpg": "x", "01 X/Foto.jpg": "x"})
    assert d == {"A/Foto (1).jpg": "01 X/Foto.jpg", "B/Foto.jpg": "01 X/Foto.jpg"}  # schon Einsortiertes bleibt


def test_umkehren_drive() -> None:
    protokoll = [
        {"op": "ordner", "pfad": "00 Eingang/X", "ok": True, "neu": True},
        {"op": "verschieben", "von": "X/a.pdf", "nach": "00 Eingang/X/a.pdf", "ok": True},
        {"op": "verschieben", "von": "X/b.pdf", "nach": "00 Eingang/X/b.pdf", "ok": False, "fehler": "weg"},
        {"op": "aufraeumen", "pfad": "X", "ok": True, "geloescht": True},
    ]
    assert plan_drive.umkehren(protokoll) == [
        {"op": "ordner", "pfad": "X"},
        {"op": "zurueck", "von": "00 Eingang/X/a.pdf", "nach": "X/a.pdf", "ordner": False},
        {"op": "aufraeumen", "pfad": "00 Eingang/X"},
    ]


# ---------------------------------------------------------------- Gmail

def test_gmail_vorschlag_und_empfehlungen() -> None:
    v = gmail_vorschlag(LABELS, STICHPROBE)
    pfade = [e["pfad"] for e in v]
    assert pfade[0] == "Sonstiges"
    for p in ("Finanzen", "Einkäufe & Bestellungen", "Newsletter & Werbung", "Persönlich", "Gesundheit",
              "Versicherungen", "Familie & Schule/Schule & Kita"):
        assert p in pfade, p
    assert "Steuern" not in pfade  # nur 3 Mails
    proben = {"Rechnungen": [STICHPROBE[0]] * 6, "Rechnungen/Amazon": [STICHPROBE[0]] * 4}
    b = {x["pfad"]: x["vorschlag"] for x in gmail_bestand(LABELS, proben, v)}
    assert (b["Rechnungen"]["ziel"], b["Rechnungen"]["art"]) == ("Einkäufe & Bestellungen", "zusammen")
    assert b["Rechnungen/Amazon"]["art"] == "unterordner"
    assert b["Kram"]["art"] == "je_datei"


def test_gmail_plan_und_umkehren() -> None:
    v = gmail_vorschlag(LABELS, STICHPROBE)
    mails = {
        "Kram": [{"msgid": 3, "mid": "<c@x>", "von": "Max <m@gmx.de>", "betreff": "Hallo", "groesse": 500},
                 {"msgid": 4, "mid": "<a@x>", "von": "Amazon <a@amazon.de>", "betreff": "Rechnung", "groesse": 1010,
                  "datum": "2024-01-02"},
                 {"msgid": 5, "mid": "<d@x>", "von": "X <x@firma-xyz.de>", "betreff": "Projekt", "groesse": 700}],
    }
    ziel_mails = {"Einkäufe & Bestellungen": [{"msgid": 1, "mid": "<A@X>", "groesse": 1000, "datum": "2024-01-01"}]}
    labels = {lab["name"] for lab in LABELS} | {e["pfad"] for e in v}
    p = plan_mail.planen([{"quelle": "Kram", "ziel": None, "art": "je_datei"}], mails, ziel_mails, labels, v)
    ops = [(o["op"], o.get("label") or o.get("von"), o.get("nach"), o.get("msgids")) for o in p["ops"]]
    assert ("label", "Sonstiges/Kram", None, None) in ops
    assert ("papierkorb", "Kram", None, [4]) in ops  # gleiche Message-ID wie die schon einsortierte Mail 1
    assert ("verschieben", "Kram", "Persönlich", [3]) in ops
    assert ("verschieben", "Kram", "Sonstiges/Kram", [5]) in ops
    assert ops[-1] == ("label_loeschen", "Kram", None, None)
    zurueck = plan_mail.umkehren([{**o, "ok": True, "neu": True, "geloescht": True} for o in p["ops"]])
    assert zurueck[0] == {"op": "label", "label": "Kram"}
    assert {"op": "zurueck_aus_papierkorb", "nach": "Kram", "msgids": [4]} in zurueck
    assert zurueck[-1] == {"op": "label_loeschen", "label": "Sonstiges/Kram"}


def test_unklares_pfad() -> None:
    from pebs_ordnerstruktur.vorschlag import unklares_pfad

    struktur = [{"pfad": "00 Eingang", "kat": "eingang", "wahl": True},
                {"pfad": "01 Finanzen", "kat": "finanzen", "wahl": True}]
    assert unklares_pfad(struktur, "drive") == "00 Eingang/_Unsortiert"
    assert unklares_pfad([{"pfad": "Sonstiges", "kat": "eingang", "wahl": True}], "gmail") == "Sonstiges"
    assert unklares_pfad([], "drive") is None

