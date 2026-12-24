"""Konstanten von peBs Ordnerstruktur."""

from __future__ import annotations

DOMAIN = "pebs_ordnerstruktur"
NAME = "peBs Ordnerstruktur"
VERSION = "1.15.1"
REPO = "https://github.com/bryce2071/pebs-ha-verzeichnisstrukturanalyse"

# Karte (wird von der Integration ausgeliefert und auf allen Dashboards geladen)
STATIC_URL = "/pebs_ordnerstruktur_dateien"
KARTE_DATEI = "pebs-ordnerstruktur-karte.js"
KARTE_URL = f"{STATIC_URL}/{KARTE_DATEI}?v={VERSION}"
WS_DATEN = f"{DOMAIN}/daten"
WS_ABO = f"{DOMAIN}/abonnieren"
WS_LAUF = f"{DOMAIN}/lauf"
WS_VORSCHAU = f"{DOMAIN}/vorschau"

SIGNAL_NEU = f"{DOMAIN}_neu"
SPEICHER_VERSION = 1

# Einstellungen
CONF_WEBDAV = "webdav_eintrag"
CONF_DRIVE_ORDNER = "drive_ordner"
CONF_DRIVE_GEMEINSAM = "drive_gemeinsam"  # zweiter Drive-Bereich (z. B. ein gemeinsamer Ordner), leer = aus
CONF_IMAP = "imap_eintrag"
CONF_NUMMERN = "nummern"
CONF_NUMMERN_GMAIL = "nummern_gmail"
CONF_STICHPROBE = "stichprobe"

KEIN = "keiner"
STANDARD = {
    CONF_WEBDAV: "",
    CONF_DRIVE_ORDNER: "/home/Drive",
    CONF_DRIVE_GEMEINSAM: "",
    CONF_IMAP: "",
    CONF_NUMMERN: True,
    CONF_NUMMERN_GMAIL: False,
    CONF_STICHPROBE: 3000,
}

WEBDAV_DOMAIN = "webdav"
IMAP_DOMAIN = "imap"

# Ziele: zwei Drive-Bereiche (der eigene Drive-Ordner und ein zweiter, z. B. gemeinsamer Ordner) und Gmail
DRIVE = "drive"
GEMEINSAM = "gemeinsam"
GMAIL = "gmail"
DRIVE_ZIELE = (DRIVE, GEMEINSAM)
ALLE_ZIELE = (DRIVE, GEMEINSAM, GMAIL)
ZIEL_NAMEN = {DRIVE: "Synology Drive", GEMEINSAM: "Zweiter Drive-Ordner", GMAIL: "Gmail"}
MEINE_DATEIEN = "/home/Drive"  # „Meine Dateien“ von Synology Drive auf dem WebDAV-Server


def ist_drive(ziel: str) -> bool:
    """Drive-Bereich (Ordner und Dateien über WebDAV) – sonst Gmail."""
    return ziel in DRIVE_ZIELE


def art_von(ziel: str) -> str:
    """Art des Ziels für die reine Logik (ordnung, vorschlag, plan): „drive“ oder „gmail“."""
    return DRIVE if ist_drive(ziel) else GMAIL

# Dienste
DIENST_UEBERLEGEN = "ueberlegen"
DIENST_EINLESEN = "einlesen"
DIENST_VORSCHLAG = "vorschlag_setzen"
DIENST_ANLEGEN = "anlegen"
DIENST_AUSWAHL = "auswahl_setzen"
DIENST_VORSCHAU = "vorschau"
DIENST_AUFLOESEN = "aufloesen"
DIENST_UMBAU = "umbau_setzen"
DIENST_UMBAUEN = "umbauen"
DIENST_RUECKGAENGIG = "rueckgaengig"
DIENST_DUPLIKATE_LOESCHEN = "duplikate_loeschen"
DIENST_ABBRECHEN = "abbrechen"
DIENST_DATEN = "daten"
DIENST_ABLAGEORTE = "ablageorte"  # für andere peBs-Integrationen: Bereiche, Eingang, Ordner je Thema
DIENST_DATEIEN = "dateien"  # Dateien in vorhandenen Ordnern (für das Einordnen durch Claude im Chat)

# Läufe
LAEUFE_MAX = 100
PROTOKOLLE_MAX = 40
VORSCHAU_GUELTIG_MIN = 60
LABEL_STICHPROBE = 100
MAX_LABELS = 400
DATEIEN_MAX = 2000  # höchstens so viele Dateien liefert der Dienst „dateien“ auf einmal
WECHSEL_MAX = 3000  # höchstens so viele Einträge für „In den anderen Bereich verschieben“
DIENST_WECHSEL_SETZEN = "wechsel_setzen"
DIENST_WECHSELN = "wechseln"
DIENST_LEERE = "leere_entfernen"
DIENST_DATEIEN_LOESCHEN = "dateien_loeschen"  # einzelne Dateien löschen – nur nach ausdrücklicher Zustimmung
DATEIEN_LOESCHEN_MAX = 200  # höchstens so viele Dateien auf einmal
# peBs Assistent: nach jedem Lauf die neuen Wege melden, damit seine Dokumente auf den neuen Ort zeigen
ASSISTENT_DOMAIN = "pebs_assistent"
ASSISTENT_PFADE = "pfade_umziehen"
