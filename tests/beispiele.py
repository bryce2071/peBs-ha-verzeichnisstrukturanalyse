"""Frei erfundener, typisch gewachsener Bestand – keine echten Namen oder Dokumente."""

from __future__ import annotations

DRIVE = {
    "Dokumente/Bank/Kontoauszug_2023-01.pdf": 120_000,
    "Dokumente/Bank/Kontoauszug_2023-02.pdf": 121_000,
    "Dokumente/Bank/Kreditkarte Abrechnung März.pdf": 80_000,
    "Dokumente/Versicherung/Haftpflicht Police.pdf": 300_000,
    "Dokumente/Versicherung/Hausrat 2024.pdf": 310_000,
    "Dokumente/Versicherung/KFZ Versicherung.pdf": 290_000,
    "Dokumente/Auto/Leasingvertrag.pdf": 500_000,
    "Dokumente/Auto/TÜV Bericht 2024.pdf": 90_000,
    "Dokumente/Auto/Rechnung Werkstatt.pdf": 70_000,
    "Dokumente/Steuer 2023/Steuerbescheid 2023.pdf": 200_000,
    "Dokumente/Steuer 2023/Spendenquittung.pdf": 40_000,
    "Dokumente/Steuer 2023/Lohnsteuerbescheinigung 2023.pdf": 60_000,
    "Dokumente/Scan_0001.pdf": 33_000,
    "Dokumente/Rechnung Fernseher.pdf": 45_000,
    "Dokumente/Bedienungsanleitung Waschmaschine.pdf": 2_000_000,
    "Scans/Scan_2024_01_15.pdf": 51_000,
    "Scans/Scan_2024_02_03.pdf": 52_000,
    "Scans/Arztbrief Orthopädie.pdf": 61_000,
    "Scans/Kontoauszug_2023-01 (1).pdf": 120_000,
    "Fotos/IMG_0001.jpg": 3_000_000,
    "Fotos/IMG_0002.jpg": 3_100_000,
    "Fotos/Urlaub/IMG_0100.HEIC": 2_500_000,
    "Haus/Grundbuchauszug.pdf": 150_000,
    "Haus/Bauplan EG.pdf": 4_000_000,
    "Haus/Angebot Wärmepumpe.pdf": 250_000,
    "Haus/PV Anlage Datenblatt.pdf": 900_000,
    "Haus/Heizungssteuerung Anleitung.pdf": 700_000,
    "Kinder/Schule/Zeugnis 2024.pdf": 90_000,
    "Kinder/Schule/Elternbrief Klassenfahrt.pdf": 30_000,
    "Kinder/Kita Anmeldung.pdf": 25_000,
    "Neuer Ordner/Dokument1.docx": 12_000,
    "AXA/Beitragsrechnung 2025.pdf": 88_000,
    "Gesundheit/Befund MRT.pdf": 400_000,
    "Gesundheit/Leistungsauskunft 2024.pdf": 140_000,
    "Arbeit/Gehaltsabrechnung 2024-01.pdf": 50_000,
    "Arbeit/Arbeitsvertrag.pdf": 300_000,
    "Rezepte/Lasagne.pdf": 20_000,
    "Rezepte/Pizzateig.docx": 15_000,
    "Urlaub 2023/Buchungsbestätigung Hotel.pdf": 100_000,
    "Urlaub 2023/Boardingpass.pdf": 60_000,
    "Archiv/Alter Kram.pdf": 10_000,
    "Telekom Rechnung 2024-05.pdf": 70_000,
    "Personalausweis Kopie.pdf": 800_000,
    "Unbenannt.pdf": 5_000,
}

# gleiche Größe und gleicher Inhalt = Duplikat
PRUEFSUMMEN = {
    "Dokumente/Bank/Kontoauszug_2023-01.pdf": "aaa",
    "Scans/Kontoauszug_2023-01 (1).pdf": "aaa",
}


def baum(dateien: dict[str, int] | None = None):  # noqa: ANN201
    from pebs_ordnerstruktur.baum import neue_wurzel

    w = neue_wurzel()
    for pfad, groesse in (dateien or DRIVE).items():
        w.datei_setzen(pfad, groesse, "2024-01-01T00:00:00+00:00")
    return w


LABELS = [
    {"name": "Rechnungen", "anzahl": 40},
    {"name": "Rechnungen/Amazon", "anzahl": 25},
    {"name": "Versicherung", "anzahl": 12},
    {"name": "Kram", "anzahl": 30},
    {"name": "Schule", "anzahl": 9},
]

STICHPROBE = (
    [{"von": "Amazon.de <bestellbestaetigung@amazon.de>", "betreff": "Ihre Bestellung bei Amazon.de", "abmelde": False}] * 15
    + [{"von": "PayPal <service@paypal.de>", "betreff": "Sie haben eine Zahlung gesendet", "abmelde": False}] * 12
    + [{"von": "Newsletter <news@shop-beispiel.de>", "betreff": "Nur heute: 20 % Rabatt", "abmelde": True}] * 20
    + [{"von": "DAK-Gesundheit <service@dak.de>", "betreff": "Ihr Bonusheft", "abmelde": False}] * 11
    + [{"von": "Max Muster <max.muster@gmx.de>", "betreff": "Grillen am Samstag?", "abmelde": False}] * 10
    + [{"von": "Elster <noreply@elster.de>", "betreff": "Bescheid ist da", "abmelde": False}] * 3
)
