"""Konstanten von peBs Ordnerstruktur."""

from __future__ import annotations

DOMAIN = "pebs_ordnerstruktur"
NAME = "peBs Ordnerstruktur"
VERSION = "1.1.0"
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
CONF_IMAP = "imap_eintrag"
CONF_NUMMERN = "nummern"
CONF_NUMMERN_GMAIL = "nummern_gmail"
CONF_STICHPROBE = "stichprobe"

KEIN = "keiner"
STANDARD = {
    CONF_WEBDAV: "",
    CONF_DRIVE_ORDNER: "/home/Drive",
    CONF_IMAP: "",
    CONF_NUMMERN: True,
    CONF_NUMMERN_GMAIL: False,
    CONF_STICHPROBE: 3000,
}

WEBDAV_DOMAIN = "webdav"
IMAP_DOMAIN = "imap"

# Ziele
DRIVE = "drive"
GMAIL = "gmail"
ZIEL_NAMEN = {DRIVE: "Synology Drive", GMAIL: "Gmail"}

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

# Läufe
LAEUFE_MAX = 100
PROTOKOLLE_MAX = 40
VORSCHAU_GUELTIG_MIN = 60
LABEL_STICHPROBE = 100
MAX_LABELS = 400
