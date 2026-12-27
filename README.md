# peBs Ordnerstruktur

Home-Assistant-Integration, die für **Synology Drive** und **Gmail** eine neue, übersichtliche Ordner- bzw.
Labelstruktur überlegt, sie nach deinem OK anlegt und alte Ordner bzw. Labels darin auflöst. Duplikate werden dabei
aussortiert. Getrennt davon lassen sich einzelne Ordner bzw. Labels umbenennen oder verschieben. Jeder Lauf steht in
einer Liste und lässt sich rückgängig machen.

Für Drive gibt es **zwei Bereiche**: den eigenen Drive-Ordner („Meine Dateien“) und optional einen zweiten Ordner,
zum Beispiel einen gemeinsamen Ordner der Familie – jeder mit eigener Struktur, eigener Auswahl und eigenen Läufen.
Außerdem ist die Integration die **zentrale Stelle für Ablageorte**: Andere peBs-Integrationen fragen hier nach, wo
der Eingang und die Ordner zu ihrem Thema liegen.

## So läuft es ab

Für jeden Drive-Bereich und für Gmail gibt es je einen Knopf **„Struktur neu überlegen“**. Die Karte hat je Ziel einen
Reiter mit drei getrennten Punkten:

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
     zuordnen lässt, kommt geordnet nach `00 Eingang/_Unsortiert/<Ordnername>` (Gmail: `Sonstiges/<Label>`). Der
     Unterordner mit `_` vorne hat einen Grund: `00 Eingang` ist der Import-Ordner von peBs Assistent, und der lässt
     Ordner mit `_` vorne liegen – direkt im Eingang würde er alles Unklare als neue Dokumente importieren.
   - **So lassen – nichts ändern**: Der Ordner bleibt, wie und wo er ist – auch wenn sein Oberordner aufgelöst wird.
     Ein Unterordner, den du unter einem gewählten Oberordner anhakst, steht deshalb gleich auf „so lassen“.

   Als Ziel geht neben den Ordnern der neuen Struktur auch **„Anderer oder neuer Ordner …“**: Pfad eintippen, zum
   Beispiel `06 Technik/Programme` – fehlt der Ordner, wird er angelegt. Die **Vorschau** liest die Auswahl frisch
   ein, prüft auf Duplikate und zeigt, was passiert: verschobene Dateien, aufgelöste Ordner, Duplikate,
   Umbenennungen und Hinweise. Erst nach deiner Bestätigung startet **„Jetzt auflösen“**.
3. **Umbenennen oder verschieben**: unabhängig von der neuen Struktur einzelne oder mehrere Ordner bzw. Labels
   gezielt umbenennen oder an eine andere Stelle schieben. Anhaken, neuen Namen und/oder Ort eintragen (leer = bleibt
   am Ort, `/` = oberste Ebene); für mehrere angehakte Ordner lässt sich ein Ort auf einmal setzen. Fehlende
   Oberordner werden angelegt; gibt es das Ziel schon, wird zusammengeführt (Duplikate wie beim Auflösen). Auch hier
   kommt erst eine eigene Vorschau, dann **„Jetzt umbenennen/verschieben“**. Verschoben wird, nicht kopiert.

Im Reiter **„Läufe“** steht jeder Lauf mit Ergebnis und Protokoll. Dort gibt es **„Rückgängig machen“** und für
Drive **„Duplikate endgültig löschen“**.

### Einordnen durch Claude (im Chat)

Statt nach den Regeln kann Claude im Chat einordnen: Es liest Ordner und Dateinamen über die Dienste `daten` und
`dateien`, setzt mit `auswahl_setzen` je Ordner Art und Ziel und legt für einzelne Dateien ein **festes Ziel** fest
(Feld `dateien`, `{Dateipfad: Zielordner}`). Feste Ziele gelten vor der Regel – auch für Dateien in einem Ordner, der
sonst als Ganzes wandert. In der Karte steht dann „… mit festem Ziel“; „Feste Ziele verwerfen“ nimmt sie heraus.
Ausgeführt wird erst nach deiner geprüften Vorschau.

### In den anderen Bereich verschieben (ab 1.10.0)

Sind zwei Drive-Bereiche eingerichtet, kann Claude im Chat Dateien und Ordner eintragen, die in den anderen Bereich
wandern sollen – z. B. Haushaltsdokumente aus „Meine Dateien“ in den gemeinsamen Ordner: `wechsel_setzen` mit
`eintraege` (`{quelle, ziel}`: Datei oder Ordner hier, Zielordner im anderen Bereich, auch neu). Ordner der angelegten
Struktur selbst bleiben stehen, ihr Inhalt darf wandern. `vorschau` mit `modus: wechsel` zeigt, was passiert: Ordner
wandern als Ganzes, wenn es sie im Ziel noch nicht gibt, sonst Datei für Datei; gleicher Name mit anderem Inhalt
bekommt „(2)“; schon im anderen Bereich vorhandene Dateien (gleiche Prüfsumme) kommen in den Ordner `_Duplikate` des
Bereichs, aus dem verschoben wird; leer gewordene Ordner werden entfernt. `wechseln` führt die Vorschau aus – der Lauf
steht in den Läufen und lässt sich rückgängig machen. In der Karte zeigt das Kästchen „In den anderen Bereich“ unter
„Vorhandenes auflösen“ die Einträge, die Vorschau und den Knopf zum Ausführen.

### Leere Ordner entfernen (ab 1.11.0)

`vorschau` mit `modus: leer` sucht in einem Drive-Bereich alle Ordner ohne eine einzige Datei – auch nicht in
Unterordnern (Systemmüll wie `.DS_Store` oder `@eaDir` zählt nicht). Nie dabei: die Wurzel, Duplikate- und
Systemordner, der Eingang der Struktur und der Import-Ordner von peBs Assistent. `leere_entfernen` löscht sie nach
deiner Prüfung – nur, was dann noch ganz leer ist. Leere Ordner der angelegten Struktur werden dabei aus der Struktur
ausgetragen (und im Vorschlag abgewählt), sodass `ablageorte` sie den anderen Integrationen nicht mehr nennt. Der Lauf
lässt sich rückgängig machen: die Ordner entstehen neu und werden wieder eingetragen. In der Karte: Kästchen „Leere
Ordner“ unter „Vorhandenes auflösen“. Ab 1.12.0 beschränkt `ordner` (Liste, relativ zum Bereich) die Suche auf
diese Ordner samt Unterordnern – etwa nur die Ordner, die ein Umzug geleert hat.

### Einzelne Dateien löschen (ab 1.13.0)

`dateien_loeschen` (`ziel`, `dateien` = Liste von Pfaden relativ zum Bereich, höchstens 200) löscht genau diese
Dateien – nie Ordner, nie etwas in System- oder Duplikate-Ordnern und nur, was beim letzten Einlesen als Datei da war.
Gedacht für den Chat mit Claude, nur nach ausdrücklicher Zustimmung, etwa für ungeschützte Passwort-Listen. Vor jedem
Löschen sieht die Integration nach, ob unter dem Pfad wirklich eine Datei liegt. Gelöschtes landet im Papierkorb der
NAS, wenn er für den Ordner eingeschaltet ist; „Rückgängig“ gibt es dafür nicht. Der Lauf steht mit Protokoll in den
Läufen.

### peBs Assistent bleibt aktuell (ab 1.11.0)

Nach jedem Lauf, der Dateien verschiebt (Auflösen, Umbenennen/Verschieben, in den anderen Bereich, Rückgängig), ruft
die Integration – wenn vorhanden – `pebs_assistent.pfade_umziehen` mit den Wegen `{von, nach}` (vollständige Pfade auf
dem WebDAV-Server) auf. Duplikate zeigen auf die Datei, die behalten wurde. Das Ergebnis steht im Lauf (`assistent`).

## Wie „überlegt“ wird

Die Integration überlegt ohne KI-Dienst und ohne Kosten, direkt in Home Assistant. Grundlage ist ein Ordnungsschema
für den Haushalt mit Stichwörtern und Absenderdomains: Finanzen, Versicherungen, Verträge & Abos, Steuern (nach
Jahren), Haus & Wohnen, Fahrzeuge, Gesundheit, Familie, Arbeit, Behörden & Dokumente, Einkäufe & Garantien,
Reisen & Freizeit, Fotos & Medien, Technik, Wissen & Vorlagen und Archiv. Für Gmail kommen Newsletter & Werbung und
Persönliches dazu.

Hauptordner für jeden Haushalt schlägt die Integration immer vor. Unterordner und weitere Bereiche kommen nur dazu,
wenn dein Bestand dafür spricht. Statt des eigenen Vorschlags lässt sich auch eine eigene Liste setzen, zum Beispiel
eine von Claude überarbeitete, über den Dienst `pebs_ordnerstruktur.vorschlag_setzen`.

## Ablageorte für andere Integrationen

Der Dienst `pebs_ordnerstruktur.ablageorte` (Antwort, ändert nichts) liefert:

- `bereiche`: je Drive-Bereich `ziel` (`drive` oder `gemeinsam`), `name`, `wurzel` (Pfad auf dem WebDAV-Server),
  `gemeinsam`, `struktur` (schon angelegt?), `eingang` („00 Eingang“) und `unsortiert` („00 Eingang/_Unsortiert“).
- `themen`: je gefragtem Thema die Ordner der angelegten Struktur in allen Bereichen als vollständige WebDAV-Pfade.
  Ein Thema ist eine Kategorie (`versicherungen`, `finanzen`, `steuern`, `haus`, `gesundheit` …) oder eine
  Unterkategorie (`finanzen/konten`, `vertraege/energie`, `haus/nebenkosten`, `gesundheit/kasse`, `behoerden/recht`
  …, Schlüssel wie in `ordnung.py`). Gibt es den Unterordner in einem Bereich nicht, steht dort der Hauptordner mit
  `ersatz: true`. `vorhanden` beruht auf dem letzten Einlesen.
  Hat ein Bereich noch keine angelegte Struktur, ist aber schon eingelesen (z. B. nach „Neu überlegen“), stehen dort
  die vorhandenen Ordner, die die Integration einem Thema sicher oder wahrscheinlich zuordnet, mit `geschaetzt: true`
  (ab 1.9.0) – so lesen die anderen Integrationen einen Bereich schon vor dem Aufräumen mit. Ordner mit unklarem Inhalt
  fehlen dann; sobald die Struktur angelegt ist, zählen nur noch deren Ordner.
- mit `ordner: true` zusätzlich alle Ordner der angelegten Strukturen mit Thema und Namen (z. B. fürs Einsortieren).

Benennt oder verschiebt „Umbenennen oder verschieben“ einen Ordner der Struktur, führt die Integration ihn danach
unter dem neuen Pfad (und nach „Rückgängig“ wieder unter dem alten) – die Ablageorte stimmen so weiter.

## Sicherheit

- Nichts ändert sich ohne dein OK: Einlesen, Vorschlag und Vorschau lesen nur.
- **Drive:** Duplikate (gleicher Inhalt, per SHA-256 geprüft) wandern in den Ordner `_Duplikate/<Zeit>`. Gelöscht
  werden nur alte Ordner, die danach leer sind, bis auf Systemmüll wie `.DS_Store` oder `Thumbs.db`. Gleiche Namen mit
  anderem Inhalt bekommen „ (2)“ angehängt; nichts wird überschrieben.
- **Gmail:** Mails werden zwischen Labels umsortiert und bleiben in „Alle Nachrichten“. Doppelte Mails (gleiche
  Message-ID) kommen in den Papierkorb, den Gmail nach 30 Tagen leert. Leere alte Labels werden gelöscht. Ein
  Label umbenennen oder verschieben nutzt das Umbenennen von Gmail – Unterlabels gehen mit.
- **Rückgängig:** Jeder Lauf hat ein Protokoll; „Rückgängig machen“ dreht ihn damit zurück. Das gilt auch für
  abgebrochene Läufe.
- **Hinweise:** Nennt eine andere Integration einen Drive-Ordner in ihren Einstellungen, ist er markiert. Ordner,
  deren Name nach einem Dienst klingt (Paperless, Docker, Immich …), sind ebenfalls markiert.
- Dienste und Karte sind nur für Administratoren.

> Gmail-Filter, die ein altes Label setzen, solltest du nach dem Auflösen auf das neue Label umstellen. Sonst legt
> Gmail das alte Label bei neuen Mails wieder an.

## Voraussetzungen

- **Synology Drive:** Integration **WebDAV** in Home Assistant, verbunden mit dem WebDAV-Server der NAS. Ihr Benutzer
  muss die Drive-Ordner lesen und schreiben dürfen. „Meine Dateien“ liegt unter `/home/Drive`, ein Teamordner oder
  gemeinsamer Ordner unter seinem Namen (z. B. `/Familie`) – den trägst du als zweiten Drive-Ordner ein.
- **Gmail:** Integration **IMAP** mit Gmail-Adresse und App-Passwort.
- Eigene Zugangsdaten speichert die Integration nicht.

## Installation

1. Im Marketplace (HACS) dieses Repository als benutzerdefiniertes Repository der Kategorie „Integration“ hinzufügen
   und **peBs Ordnerstruktur** installieren.
2. Home Assistant neu starten.
3. Unter *Einstellungen → Geräte & Dienste → Integration hinzufügen* **peBs Ordnerstruktur** wählen, dann die
   WebDAV-Verbindung, den Drive-Ordner, optional einen zweiten Drive-Ordner und das IMAP-Postfach auswählen.
4. Die Karte auf ein Dashboard legen (sie wird automatisch geladen):

```yaml
type: custom:pebs-ordnerstruktur-karte
# ziel: drive        # optional: nur ein Ziel zeigen (drive, gemeinsam oder gmail)
# titel: Ordnung     # optional
```

## Entitäten

| Entität | Bedeutung |
|---|---|
| `button.pebs_ordnerstruktur_drive_neu_ueberlegen` | Eigener Drive-Ordner: Struktur neu überlegen |
| `button.pebs_ordnerstruktur_gemeinsam_neu_ueberlegen` | Zweiter Drive-Ordner: Struktur neu überlegen (wenn eingetragen) |
| `button.pebs_ordnerstruktur_gmail_neu_ueberlegen` | Gmail: Struktur neu überlegen |
| `sensor.pebs_ordnerstruktur_drive` / `…_gemeinsam` / `…_gmail` | Stand: neu, Vorschlag wartet auf OK, angelegt, Vorschau bereit, läuft, Fehler – mit Fortschritt und letztem Lauf |
| `sensor.pebs_ordnerstruktur_laeufe` | Anzahl der Läufe, letzter Lauf |

## Dienste

`ueberlegen`, `einlesen`, `vorschlag_setzen`, `anlegen`, `auswahl_setzen` (Art `zusammen`, `unterordner`,
`je_datei` oder `bleibt`, für Drive optional `dateien` mit festen Zielen einzelner Dateien), `umbau_setzen` (Aufträge
`{quelle, ziel}` für „Umbenennen oder verschieben“), `wechsel_setzen` (Einträge `{quelle, ziel}` für „In den anderen
Bereich verschieben“), `vorschau` (mit `modus: aufloesen`, `umbau`, `wechsel` oder `leer`), `aufloesen`, `umbauen`,
`wechseln`, `leere_entfernen`, `dateien_loeschen`, `rueckgaengig`, `duplikate_loeschen`, `abbrechen`, `daten` (liefert Vorschlag, Struktur, Auswahl,
Aufträge, Vorschau, vorhandene Ordner und Läufe), `dateien` (Dateien vorhandener Ordner mit Ziel nach den Regeln) und
`ablageorte` (siehe oben). `ziel` ist `drive`, `gemeinsam` oder `gmail`. Die Felder beschreibt die Dienst-Ansicht in
Home Assistant.

## Lizenz

MIT – siehe [LICENSE](LICENSE).

## Haftungsausschluss

Privates Hobbyprojekt – kostenlos und ohne Gewähr. Die Nutzung erfolgt auf eigene Gefahr; prüfe Ergebnisse und
Einstellungen selbst, bevor du dich darauf verlässt.

*Private hobby project, provided free of charge and without any warranty – use at your own risk.*
