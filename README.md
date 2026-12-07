# peBs Ordnerstruktur

Home-Assistant-Integration, die für **Synology Drive** und **Gmail** eine neue, übersichtliche Ordner- bzw.
Labelstruktur überlegt, sie nach deinem OK anlegt und alte Ordner bzw. Labels darin auflöst. Duplikate werden dabei
aussortiert. Jeder Lauf steht in einer Liste und lässt sich rückgängig machen.

## So läuft es ab

Für Drive und Gmail gibt es je einen Knopf **„Struktur neu überlegen“**. Danach geht es in der Karte in drei Schritten
weiter:

1. **Neue Struktur**: Die Integration liest alle Ordner und Dateinamen (Gmail: alle Labels und eine Stichprobe der
   Mails) und schlägt eine Struktur vor, etwa `00 Eingang`, `01 Finanzen/Konten & Karten`, `02 Versicherungen` oder
   `04 Steuern/2024`. Du kannst Ordner abhaken, umbenennen und ergänzen. Mit **„OK – Struktur anlegen“** werden sie
   angelegt.
2. **Vorhandenes auflösen**: Alle bisherigen Ordner bzw. Labels erscheinen als Baum, jeweils mit einer Empfehlung.
   Du hakst an, was aufgelöst werden soll, und änderst bei Bedarf Ziel und Art:
   - **Inhalt übernehmen**: Der Inhalt kommt direkt ins Ziel, zum Beispiel `Versicherung` → `02 Versicherungen`.
     Was eindeutig in einen Unterordner des Ziels gehört, landet dort.
   - **Als Unterordner**: Der Ordner wandert mit seinem Namen mit, zum Beispiel `AXA` → `02 Versicherungen/AXA`.
   - **Einzeln einsortieren**: Jede Datei bzw. Mail und jeder Unterordner wird für sich eingeordnet. Was sich nicht
     zuordnen lässt, kommt geordnet nach `00 Eingang/<Ordnername>` (Gmail: `Sonstiges/<Label>`).
3. **Vorschau**: Die Integration liest die Auswahl frisch ein, prüft auf Duplikate und zeigt, was passiert:
   verschobene Dateien, aufgelöste Ordner, Duplikate, Umbenennungen und Hinweise. Erst nach deiner Bestätigung
   startet **„Jetzt auflösen“**.

Im Reiter **„Läufe“** steht jeder Lauf mit Ergebnis und Protokoll. Dort gibt es **„Rückgängig machen“** und für
Drive **„Duplikate endgültig löschen“**.

## Wie „überlegt“ wird

Die Integration überlegt ohne KI-Dienst und ohne Kosten, direkt in Home Assistant. Grundlage ist ein Ordnungsschema
für den Haushalt mit Stichwörtern und Absenderdomains: Finanzen, Versicherungen, Verträge & Abos, Steuern (nach
Jahren), Haus & Wohnen, Fahrzeuge, Gesundheit, Familie, Arbeit, Behörden & Dokumente, Einkäufe & Garantien,
Reisen & Freizeit, Fotos & Medien, Technik, Wissen & Vorlagen und Archiv. Für Gmail kommen Newsletter & Werbung und
Persönliches dazu.

Hauptordner für jeden Haushalt schlägt die Integration immer vor. Unterordner und weitere Bereiche kommen nur dazu,
wenn dein Bestand dafür spricht. Statt des eigenen Vorschlags lässt sich auch eine eigene Liste setzen, zum Beispiel
eine von Claude überarbeitete, über den Dienst `pebs_ordnerstruktur.vorschlag_setzen`.

## Sicherheit

- Nichts ändert sich ohne dein OK: Einlesen, Vorschlag und Vorschau lesen nur.
- **Drive:** Duplikate (gleicher Inhalt, per SHA-256 geprüft) wandern in den Ordner `_Duplikate/<Zeit>`. Gelöscht
  werden nur alte Ordner, die danach leer sind, bis auf Systemmüll wie `.DS_Store` oder `Thumbs.db`. Gleiche Namen mit
  anderem Inhalt bekommen „ (2)“ angehängt; nichts wird überschrieben.
- **Gmail:** Mails werden zwischen Labels umsortiert und bleiben in „Alle Nachrichten“. Doppelte Mails (gleiche
  Message-ID) kommen in den Papierkorb, den Gmail nach 30 Tagen leert. Leere alte Labels werden gelöscht.
- **Rückgängig:** Jeder Lauf hat ein Protokoll; „Rückgängig machen“ dreht ihn damit zurück. Das gilt auch für
  abgebrochene Läufe.
- **Hinweise:** Nennt eine andere Integration einen Drive-Ordner in ihren Einstellungen, ist er markiert. Ordner,
  deren Name nach einem Dienst klingt (Paperless, Docker, Immich …), sind ebenfalls markiert.
- Dienste und Karte sind nur für Administratoren.

> Gmail-Filter, die ein altes Label setzen, solltest du nach dem Auflösen auf das neue Label umstellen. Sonst legt
> Gmail das alte Label bei neuen Mails wieder an.

## Voraussetzungen

- **Synology Drive:** Integration **WebDAV** in Home Assistant, verbunden mit dem WebDAV-Server der NAS. Ihr Benutzer
  muss den Drive-Ordner lesen und schreiben dürfen. „Meine Dateien“ liegt unter `/home/Drive`, ein Teamordner unter
  seinem Namen.
- **Gmail:** Integration **IMAP** mit Gmail-Adresse und App-Passwort.
- Eigene Zugangsdaten speichert die Integration nicht.

## Installation

1. Im Marketplace (HACS) dieses Repository als benutzerdefiniertes Repository der Kategorie „Integration“ hinzufügen
   und **peBs Ordnerstruktur** installieren.
2. Home Assistant neu starten.
3. Unter *Einstellungen → Geräte & Dienste → Integration hinzufügen* **peBs Ordnerstruktur** wählen, dann die
   WebDAV-Verbindung, den Drive-Ordner und das IMAP-Postfach auswählen.
4. Die Karte auf ein Dashboard legen (sie wird automatisch geladen):

```yaml
type: custom:pebs-ordnerstruktur-karte
# ziel: drive        # optional: nur Drive oder nur Gmail zeigen
# titel: Ordnung     # optional
```

## Entitäten

| Entität | Bedeutung |
|---|---|
| `button.pebs_ordnerstruktur_drive_neu_ueberlegen` | Drive: Struktur neu überlegen |
| `button.pebs_ordnerstruktur_gmail_neu_ueberlegen` | Gmail: Struktur neu überlegen |
| `sensor.pebs_ordnerstruktur_drive` / `…_gmail` | Stand: neu, Vorschlag wartet auf OK, angelegt, Vorschau bereit, läuft, Fehler – mit Fortschritt und letztem Lauf |
| `sensor.pebs_ordnerstruktur_laeufe` | Anzahl der Läufe, letzter Lauf |

## Dienste

`ueberlegen`, `einlesen`, `vorschlag_setzen`, `anlegen`, `auswahl_setzen`, `vorschau`, `aufloesen`, `rueckgaengig`,
`duplikate_loeschen`, `abbrechen` und `daten` (liefert Vorschlag, Struktur, Auswahl, Vorschau, vorhandene Ordner und
Läufe). Die Felder beschreibt die Dienst-Ansicht in Home Assistant.
