# Hinweise für Claude

## Versionsnummern und Releases

- Jede Änderung an `custom_components/` bekommt eine neue Versionsnummer `x.y.z`: Fehlerbehebung → z, neue Funktion → y, große Umstellung → x.
- Die Nummer steht an diesen Stellen und muss überall gleich sein (der Test `tests/test_paket.py` prüft das):
  - `custom_components/pebs_ordnerstruktur/manifest.json` („version“)
  - `custom_components/pebs_ordnerstruktur/const.py` (`VERSION`)
  - `custom_components/pebs_ordnerstruktur/frontend/pebs-ordnerstruktur-karte.js` (`VERSION`)
- Nach dem Push auf `main` legt die Action „Release“ (`.github/workflows/release.yml`) Tag und GitHub-Release mit dieser Nummer an (ohne „v“, z. B. `1.0.0`). Die Commit-Texte seit dem letzten Release werden zu den Release-Notes, die Home Assistant im Update-Dialog zeigt – deshalb als Betreff „x.y.z: Was ist neu“ und darunter kurz auf Deutsch, was sich ändert.
- Ohne neue Nummer gibt es kein Release, und der Marketplace in Home Assistant bietet kein Update an; die Action schlägt dann fehl. Tags und Releases nicht von Hand anlegen oder verschieben.
- In Home Assistant installieren: warten, bis GitHub das Release in der Liste zeigt (`gh api repos/bryce2071/pebs-ha-verzeichnisstrukturanalyse/releases --jq '.[0].tag_name'`), dann im Marketplace `update_information` und `download` für dieses Repo, danach Home Assistant neu starten.

## Erklärungen in der Karte

- Jede neue oder geänderte Funktion auch in den zugeklappten Erklärungen der Karte beschreiben – „Wichtig zu wissen“ je Bereich (`_hilfeAllgemein(ziel)`), „So funktioniert's“ in den Punkten 1–3 (Schlüssel `p1:<ziel>` …) und bei den Läufen (`_hilfeLaeufe`) –, damit man sie später nachlesen kann.
- Auf jeder beteiligten Seite: Nutzt eine Funktion eine andere peBs-Integration (z. B. Import-Ordner und Pfade des peBs Assistenten), auch dort in deren Karte erklären.
- Baustein `_hilfe(key, titel, punkte, nachsatz)` über `_klappe("h:<key>", "hilfe", …)`; Aufgeklapptes bleibt beim Neuzeichnen offen. Eingebaut am 7.12.2026 (1.2.0).

## Datenschutz

- Das Repo ist öffentlich: keine echten Ordner-, Datei- oder Labelnamen, Mailadressen, Pfade der NAS oder Zugangsdaten in Code, Tests, Kommentaren oder Commits. Beispiele in `tests/beispiele.py` sind frei erfunden.
- Echte Bestände nur in Home Assistant ansehen (Karte, Dienst `pebs_ordnerstruktur.daten`); in den Chat nur Zählwerte übernehmen, keine Namen.
- Die Integration speichert keine Zugangsdaten: WebDAV und IMAP kommen aus den Einträgen der Integrationen WebDAV und IMAP.
- Nichts ändern ohne OK des Nutzers: „überlegen“, „einlesen“, „auswahl_setzen“, „umbau_setzen“, „wechsel_setzen“ und „vorschau“ lesen bzw. merken nur; „anlegen“, „aufloesen“, „umbauen“, „wechseln“, „leere_entfernen“, „dateien_loeschen“, „rueckgaengig“ und „duplikate_loeschen“ nur nach seiner ausdrücklichen Zustimmung auslösen.

## Aufbau

- Reine Logik ohne Home Assistant (testbar mit `python -m pytest tests`): `ordnung.py` (Kategorien mit Stichwörtern und Domains, Einordnen von Namen, Dateien und Mails, Namensvergleich), `baum.py` (Ordnerbaum), `vorschlag.py` (Vorschlag und Empfehlungen für vorhandene Ordner/Labels), `plan.py` (Drive-Plan auf nachgebildetem Dateisystem: Auflösen mit „so lassen“ und eigenen Zielen, Umbenennen/Verschieben, Duplikate, Namenskonflikte, Umkehren), `plan_mail.py` (Gmail-Plan: Auflösen, Umbenennen/Verschieben per RENAME, Duplikate über Message-ID, Umkehren), `mutf7.py` (IMAP-Namen).
- Ziele ab 1.8.0: zwei Drive-Bereiche – `drive` (Option `drive_ordner`, meist „Meine Dateien“) und `gemeinsam`
  (Option `drive_gemeinsam`, leer = aus) – und `gmail`. `const.ist_drive(ziel)`/`art_von(ziel)`: die reine Logik
  (`ordnung`, `vorschlag`, `plan`) bekommt nur die Art („drive“/„gmail“), der Koordinator den Bereich (`wurzel(ziel)`,
  `name(ziel)`, `_webdav(ziel)`, `_baum[ziel]`, Stores `bestand_<ziel>`). Verschoben wird nur innerhalb eines Bereichs.
- Ablageorte (`ablageorte` im Koordinator, Dienst `ablageorte`): die eine Stelle, an der andere peBs-Integrationen
  nachsehen – Bereiche mit Eingang und Ordner der angelegten Struktur je Thema (`kat` bzw. `kat/unter`, Schlüssel aus
  `ordnung.py`), vollständige WebDAV-Pfade. Nutzer: peBs Assistent (Einsortieren), Kontoauszüge, Versicherungen,
  Krankenkassenleistungen, Strom & Wasser (Drive-Ordner) – ändern sich Dienst, Felder, Antwort oder Kategorie-Schlüssel,
  dort mitziehen. Bereiche ohne angelegte Struktur liefern ab 1.9.0 geschätzte Ordner (Empfehlung sicher/wahrscheinlich
  aus `bestand[ziel]["ordner"]`, Feld `geschaetzt`, ohne Ordner in Ordnern der Liste). Nach einem Umbau (`umbau`) führt `_struktur_nachziehen` mitgewanderte Struktur-Ordner unter dem neuen
  Pfad (`lauf["struktur_umzug"]`, `_struktur_zurueck` beim Rückgängigmachen).
- Feste Ziele einzelner Dateien (Einordnen durch Claude im Chat): Auswahl-Eintrag `dateien` ({Dateipfad: Zielordner},
  geprüft in `_dateien_pruefen`; fehlt das Feld, bleiben die bisherigen – die Karte schickt es nicht mit). Der Planer
  (`Planer.feste_dateien`, `_festes_ziel`, `_feste_dateien_raus`) nimmt sie vor der Regel, auch in Ordnern, die als
  Ganzes wandern; `eigene_ziele` prüft dort auf Duplikate. Dateiliste dazu: Dienst `dateien` (`dateien_liste`, aus
  `_baum` – nach einem Neustart erst `einlesen`).
- In den anderen Bereich verschieben ab 1.10.0: Einträge `zd["wechsel"]` ({quelle, ziel}, `async_wechsel_setzen`,
  Strukturordner selbst nicht), Modus „wechsel“ in `vorschau`, Ausführen `wechseln`, Lauf-Art „wechsel“ mit `nach`.
  Plan in `plan_wechsel.py` (beide Bäume, Prüfsummen beider Bereiche); Schritte mit Pfaden relativ zur Wurzel des
  WebDAV-Servers, ausgeführt und zurückgedreht (`plan.umkehren`) mit `_webdav_server()` (Zugang ohne Bereichswurzel).
  Duplikate wandern in den Duplikate-Ordner des Quell-Bereichs; `lauf["quarantaene"]` bleibt relativ zu dessen
  Wurzel, damit `duplikate_loeschen` unverändert gilt. Nach dem Lauf werden beide Bereiche neu eingelesen.
  Erfahrung an der echten NAS (Dez 2026): MOVE eines Ordners zwischen zwei Freigaben antwortet manchmal mit 404
  („Quelle fehlt“), obwohl die NAS ihn ganz oder bis auf einzelne Dateien verschoben hat – dann beide Bereiche neu
  einlesen und Reste als einzelne Dateien nachholen, nicht den ganzen Ordner noch einmal.
- Leere Ordner ab 1.11.0: `plan.leere_ordner` (rein, tiefste zuerst; Schutz: Eingang der Struktur und Import-Ordner
  von peBs Assistent aus dessen Optionen, `_eingang_schutz`), Modus „leer“ in `vorschau`, Ausführen
  `leere_entfernen` (Lauf-Art „leer“ nur mit `aufraeumen`-Schritten); ab 1.12.0 `vorschau` mit `ordner` = nur dort
  suchen (`plan["nur"]`). `_struktur_bereinigen` trägt gelöschte
  Strukturordner aus (`lauf["struktur_entfernt"]`, `vorschlag_abgewaehlt`), `_struktur_wieder` beim Rückgängigmachen.
- Versteckte Einträge: `webdav.scannen` überspringt Ordner mit „#“, „@“, „.“ vorne (z. B. „#recycle“) und Dateien mit
  „.“ vorne. Sie wandern bei Wechsel und Umbau nicht mit, zählen in keiner Liste, und `leer_loeschen` lässt Ordner mit
  solchen Resten stehen („nicht leer (… z. B. „#recycle“)“) – Auflisten oder Löschen gibt es dafür nicht; dem Nutzer
  sagen, dass dort noch Verstecktes liegt.
- Einzelne Dateien löschen ab 1.13.0: Dienst `dateien_loeschen` (`ziel`, `dateien`; `DATEIEN_LOESCHEN_MAX`) nimmt nur
  Dateien aus `_baum` (vorher `einlesen`), nie Ordner oder etwas in System-/Duplikate-Ordnern; `webdav.datei_loeschen`
  prüft per PROPFIND, dass es eine Datei ist. Lauf-Art „dateien_loeschen“ mit `loeschen`-Schritten, ohne Rückgängig;
  gelöschte Dateien verschwinden auch aus `_baum`/`bestand`.
- Meldung an peBs Assistent ab 1.11.0: `_assistent_melden` nach Auflösen, Umbau, Wechsel und Rückgängig (nur Drive)
  ruft `pebs_assistent.pfade_umziehen` mit `_wege` (vollständige Pfade; Duplikate → behaltene Datei, wo sie jetzt
  liegt). Ändert der Assistent Dienst oder Felder, hier mitziehen. Geplante Umbenennungen tragen `umbenannt: True` im
  Schritt, damit die Zahlen des Laufs stimmen.
- Unklares in Drive kommt nach `00 Eingang/_Unsortiert/<Ordner>` (`ordnung.UNSORTIERT`, `vorschlag.unklares_pfad`): „00 Eingang“ ist der Import-Ordner von peBs Assistent, und der lässt Ordner mit „_“ vorne liegen. Ändert sich eins davon, im anderen Repo mitziehen.
- Anbindung: `webdav.py` (PROPFIND, MKCOL, MOVE ohne Überschreiben, Löschen nur leerer Ordner und einzelner Dateien, Prüfsummen), `gmail.py` (imaplib im Executor; Labels, MOVE, Papierkorb).
- Home-Assistant-Teil: `koordinator.py` (Abläufe im Hintergrund, Läufe mit Protokoll in eigenen Stores, Rückgängig), `__init__.py` (Dienste, Websocket `pebs_ordnerstruktur/daten`, `/abonnieren`, `/lauf`), `config_flow.py`, `button.py`, `sensor.py`, `diagnostics.py`, Karte in `frontend/`.
- Tests: `tests/ha_attrappe.py` (Home-Assistant-Schnittstellen), `tests/nas.py` (WebDAV im Speicher), `tests/postfach.py` (Gmail im Speicher); `tests/test_ablauf.py` und `tests/test_umbau.py` spielen ganze Läufe samt Rückgängig durch.
- Neue Stichwörter in `ordnung.py` immer normalisiert (ä→ae …) und mit Blick auf Fallen („bank“ in „Datenbank“, „steuer“ in „Heizungssteuerung“) – dafür gibt es `nicht`; Testfall in `tests/test_logik.py` ergänzen.
- In `translations/*.json` keine geschweiften Klammern in Beschreibungen – Home Assistant liest `{…}` als Platzhalter (seit 1.0.1; `tests/test_paket.py` prüft das).

## Wo die Karte liegt

- Seit 24.12.2026 im Dashboard „Sonstiges“, Tab „Ordnerstruktur“ (`/dashboard-sonstiges/ordnerstruktur`); vorher im
  Dashboard „Persönlicher Assistent“ (`/pebs-assistent/ordnerstruktur`), dort gibt es den Tab nicht mehr.
- „Sonstiges“ ist anders als der Assistent nicht auf Admins beschränkt: Der Tab ist für alle zu sehen, die
  Websocket-Befehle bleiben aber Admins vorbehalten (`require_admin` in `__init__.py`).

## Position halten (gemeinsamer Baustein)

- `PebsPosition` steht vor den übrigen gemeinsamen Bausteinen und ist in allen peBs-Karten gleich (zuletzt aus peBs
  Kostenaufstellung 1.6.0) – Änderungen in allen Karten mitziehen. Eingebunden mit `PebsPosition.anbinden(this.shadowRoot)`
  direkt nach `attachShadow`: Was angetippt wurde, bleibt beim Neuzeichnen an seiner Stelle (verschwindet es, rückt das
  Nächste nach); ohne Tippen bleibt stehen, was oben im Bild ist. Eigenes Rollen, Mausrad, Tasten und eine Größenänderung
  des Bildes (Handy-Tastatur) beenden den Halt.
- Von selbst rollt die Karte nur über `PebsPosition.zeigen(el)`: nur so weit, dass der Anfang zu sehen ist
  (`{ ganz: true }`: das ganze Element, wenn es passt) – kein `scrollIntoView` mit `block: "start"`/`"center"`, nie von
  selbst ganz nach oben. `{ oben: true }` nur für Sprünge aus einer anderen Karte (Link mit Parameter).
- `PebsPosition` ab 1.15.1: fängt `wurzel.innerHTML = …` ab und hält die Höhe der Karte, bis die neue `ha-card` ihren
  Inhalt zeigt (Lit zeichnet erst im nächsten Microtask – vorher rollte die Seite beim Tippen ganz nach oben); beim
  Tippen gelten zuerst Elemente mit `data-…`/`id`, dann erst Klassen. Gleich in allen peBs-Karten (seit 24.12.2026).

## ✕ zum Leeren (ab 1.4.0, gemeinsamer Baustein)

- Wunsch des Nutzers (8.12.2026): in jedem Eingabe- und Suchfeld ein ✕ zum Löschen des Eingetippten. `PebsLeeren` in
  `custom_components/pebs_ordnerstruktur/frontend/pebs-ordnerstruktur-karte.js` steht vor „Markieren und kopieren“ und ist in allen peBs-Karten mit Eingabefeldern gleich (am 8.12.2026 in
  14 Repos eingebaut) – Änderungen in allen Karten mitziehen; für neue Karten unverändert aus einer bestehenden nehmen.
  Eingebunden mit `PebsLeeren.anbinden(this.shadowRoot)` direkt nach `new PebsMarkieren(…)`. Neue Felder brauchen nichts: Der Baustein kennzeichnet sie selbst (MutationObserver, Attribut `data-pebs-x`).
- Verhalten: Steht etwas im Feld, zeigt es rechts ein ✕ – in Suchfeldern immer (`type="search"` oder „such“, „search“,
  „filter“ in Name, Klasse, Platzhalter bzw. `data-*` → `data-pebs-x="suche"`), in anderen Feldern nur mit Fokus, am
  Rechner auch beim Darüberfahren. Schmale Felder (unter 110 px, `data-pebs-x-eng`) bekommen ein kleineres ✕,
  mehrzeilige eins oben rechts (links vom Rollbalken). Tipp aufs ✕: Feld leer, `input` sofort, `change` beim Verlassen
  des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt war; ein nicht ausgewähltes Suchfeld bekommt dabei
  keinen Fokus (am Handy geht keine Tastatur auf). Strg+Z gleich danach holt den Text zurück.
- Technik: Das ✕ ist ein Hintergrundbild im Feld (kein zusätzliches Element, das Layout bleibt); der Tipp in seinen
  Bereich wird in der Capture-Phase der Wurzel abgefangen (`pointerdown`, `mousedown`, `click`). Felder ohne Platzhalter
  bekommen `placeholder=" "`, damit `:placeholder-shown` „leer“ erkennt.
- Seit 28.12.2026 (Version 1.17.1): Kommt kein `pointerdown` an, prüft `mousedown` den Tipp – am Handy schluckt der
  Griff zum Vergrößern niedriger Textfelder (unten rechts, für Finger rund 30 px groß) sonst die Berührung, nur
  `mousedown` und `click` kommen an. Das betraf vor allem niedrige Textfelder (etwa 2 Zeilen ohne `min-height`).
- Ohne ✕ bleiben Datum und Uhrzeit, Haken, Schieber und Dateiauswahl, schreibgeschützte Felder und Felder mit
  `data-pebs-x="aus"` – für Felder mit eigenem Knopf zum Leeren (hier keins).
- Erklärt zugeklappt unter „Wichtig zu wissen“ (Punkt „✕ zum Leeren“).

## Weitere zeigen: Ansicht bleibt stehen (ab 1.15.3)

- Jeder Knopf, der Zeilen nachlädt („Weitere zeigen“, „Alle … zeigen“), bekommt das Attribut `data-pebs-weiter` (bei
  Umschaltern nur zugeklappt). `PebsPosition` hält dann fest, was über dem Knopf steht; die neuen Zeilen wachsen nach unten.

## Dubletten (Regel für alle peBs-Integrationen, festgelegt am 27.12.2026)

- Wunsch des Nutzers: Vor jedem automatischen Anlegen oder Übernehmen prüfen, ob es das schon gibt.
  - Sicher doppelt: das neue Exemplar von selbst weg, das ältere bleibt mit allem, was daran hängt. Nur eine Meldung
    „… war eine Dublette“ – keine Aufgabe, zählt nirgends mit –, mit „Zurückholen“, wo es geht.
  - Unsicher: eine Frage „Ist das doppelt?“ mit Ja und Nein und beiden Dokumenten bzw. Einträgen direkt darunter
    (nebeneinander, am Handy untereinander). Nur dann eine Aufgabe.
  - Anderes Datum, anderer Betrag, andere Nummer oder eine andere Person im Haushalt: kein Doppel, keine Frage.
- Dokumente (Paperless, Synology Drive) prüft und löscht nur peBs Assistent; hier geht es um die eigenen Einträge.
  Vorbild: Repo peBs-ha-assistent, `dubletten_logik.py`, `dubletten.py`, in der Karte `_dublettenHtml` und
  `_dubletteFrageHtml` (dort in der CLAUDE.md: „Dubletten ab“).
- Diese Regel ist hier nur festgehalten. Was es in dieser Integration schon gegen Doppeltes gibt, steht oben; bei der
  nächsten passenden Änderung angleichen. Verlangt eine Regel oben ausdrücklich ein OK vor dem Löschen, vorher fragen.

## Aktualisieren-Knopf und „Zuletzt aktualisiert“ (feste Regel für alle peBs-Karten, 27.12.2026)

- Jeder Knopf, der Daten neu holt, nutzt den gemeinsamen Baustein `PebsAktualisieren` (Attribut `data-pebs-ak`, unverändert
  aus den anderen Karten): Solange es läuft, dreht sich das ⟳; danach kurz ✓ (grün) oder rot mit dem Grund. Holt die
  Integration von selbst Daten, setzt die Karte `data-pebs-ak="laeuft"`.
- Beim Knopf steht immer `pebsStand(zeit)`: „Zuletzt aktualisiert: TT.MM.JJJJ, HH:MM Uhr“ – mit Datum, nicht „Stand“,
  „heute“ oder „vor 5 Min.“. `zeit` ist der letzte gelungene Abruf der Integration; lädt der Knopf nur die Ansicht neu,
  der Zeitpunkt dieses Ladens. Nach dem Aktualisieren muss dort die neue Zeit stehen.
- `pebsStand` steht direkt hinter `PebsAktualisieren` und ist in allen peBs-Karten gleich.

## „Antworten“ im Baustein „Weitergeben“ (gemeinsamer Baustein, ab 1.15.0)

- Wunsch des Nutzers (20.12.2026): direkt unter Claudes Antwort antworten können, ohne woandershin zu springen.
- Unter der letzten beantworteten Rückfrage aus „Claude fragen“ steht „Antworten“ – das Feld öffnet sich genau dort
  (`fragenFormular(karte, k, auf)`), gesendet über `pebs_assistent.frage` mit `antwort_auf`; Claude sieht dabei Frage
  und Antwort davor. Erklärung zugeklappt in der Hilfe („Claude antworten (neu in 1.15)“). Abhaken durch Claude
  (`erledigen` → `<domain>.eintrag_erledigt`, peBs Assistent ab 1.68.0) gibt diese Karte nicht mit – ohne ändert sich
  nichts. Den Baustein in allen peBs-Karten gleich halten (Vorlage: eine aktuelle Karte, z. B. peBs Kontoauszüge).

## Fragen an Claude als orange Zahl (ab 1.17.0, Regel für alle peBs-Karten mit „Claude fragen“)

- Wunsch des Nutzers (27.12.2026): Alles, was er in Home Assistant in ein Claude-Feld eingibt, bekommt eine orange Zahl
  und zählt in jedem Bereich mit, wo das geht – vom Absenden, bis die Antwort gesehen ist.
- Der Baustein „Weitergeben“ (gleich in allen peBs-Karten, Stand peBs Assistent 1.97.0) schickt beim Fragen den Reiter
  mit (`pebsReiter()` der Karte) und hat die Helfer `claudeAnzahl` (je Eintrag, Schlüssel wie bei
  `PebsWeitergeben.knoepfe`), `claudeJeReiter` (Fragen ohne oder mit unbekanntem Reiter zählen beim angegebenen Reiter,
  so ergeben die Reiter zusammen alle Fragen der Karte), `claudeZahl` (orange mit Sprechblase, `.pebs-claude-zahl`) und
  `claudeNeu` (in `set hass`: neu zeichnen, wenn sich die Zahlen ändern). Daten: `sensor.pebs_assistent_in_arbeit`,
  Attribute `claude_schluessel` und `claude_reiter`. peBs Menü-Zahlen färbt die Zahl grau, wenn „Fragen an Claude“ der
  Karte nicht mitzählt.
- Hier: Zahl je Reiter (Ziele und „Läufe“, `claudeJeReiter`), am Kopf eines Laufs (`lauf:<id>`, auch zugeklappt) und am Kopf der Vorschau (`<ziel>:vorschau:<erstellt>`); Vorschlag, Struktur und Empfehlungen tragen sie am Knopf „Claude fragen“ (peBs Menü-Zahlen). `pebsReiter()` = `this._tab`, `set hass` zeichnet bei `claudeNeu` neu. Hilfe: Punkt in „Wichtig zu wissen“.
- Neue Einträge mit „Claude fragen“ bekommen die Zahl ebenso, neue Bereiche die Summe ihrer Einträge.

## Veröffentlichung: Lizenz, Haftungsausschluss, keine echten Daten

Das Repo ist öffentlich. Seit 6.12.2026 gilt (so für alle peBs-Repos festgelegt):

- Lizenz MIT (Datei `LICENSE`). Die README endet mit dem Abschnitt „Haftungsausschluss“ (privates Hobbyprojekt,
  kostenlos und ohne Gewähr, Nutzung auf eigene Gefahr, darunter eine englische Zeile) – beim Überarbeiten der
  README stehen lassen.
- Tests, Beispiele und Kommentare nur mit erfundenen Namen und Orten (z. B. „Musterstadt“): keine echten Namen,
  Adressen, Koordinaten, Kennzeichen, Vertrags- oder Versichertennummern, Zugangsdaten oder Messwerte.

## Auswahllisten von A bis Z (gemeinsamer Baustein, ab 1.18.0)

- Regel für alle peBs-Karten (Wunsch des Nutzers vom 30.12.2026): alle Pull-Down-Felder alphabetisch von A bis Z – deutsch
  sortiert, Groß/klein egal, Umlaute beim Grundbuchstaben, Zahlen nach ihrem Wert.
- Baustein `PebsAz` (steht vor „✕ zum Leeren“, in allen peBs-Karten gleich – Änderungen überall mitziehen), eingebunden mit
  `PebsAz.anbinden(…)` direkt nach `PebsLeeren.anbinden(…)`. Er sortiert nach jedem Zeichnen jede `<datalist>` und jedes
  `<select>` mit dem Attribut `data-pebs-az`; die Auswahl bleibt erhalten. Oben bleiben Einträge mit leerem Wert („alle“,
  „automatisch“, „bitte wählen“), unten Einträge zum Neuanlegen (Wert beginnt mit „+“ oder „__“, oder ist „-“).
- Kein `data-pebs-az` bekommen Listen mit eigener Reihenfolge: Zeiträume, Jahre, Sortierung, Zustand, Einheiten, Stufen,
  Ja/Nein. Eine `<datalist>` mit eigener Reihenfolge bekommt `data-pebs-az="aus"`.
- Hier gekennzeichnet – `pebs-ordnerstruktur-karte.js`: `data-a="zielwahl"`.
- Neue Auswahllisten mit Namen (Personen, Kategorien, Konten, Gruppen …) immer mit `data-pebs-az` anlegen. Vorbild für
  Sortieren schon beim Erzeugen: peBs Geräteverwaltung (`az`, `azPaare`). Erklärt zugeklappt in der Hilfe der Karte
  („Auswahllisten von A bis Z“).

## Fragezeichen und Zahnrad (ab 1.19.0, gemeinsamer Baustein `PebsLeiste`)

- Regel des Nutzers für alle peBs-Karten (30.12.2026, Muster: peBs FRITZ!Box-Infos 1.14.0): Erklärungen stehen nur hinter
  einem Fragezeichen, Einstellungen nur hinter einem Zahnrad – beide rechts außen in einer schmalen Zeile über der Karte.
  Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten). Der Bereich geht direkt darunter auf: Erklärungen grün
  umrandet, Einstellungen blau (`#1976d2`), Kopf- und Fußzeile in der Rahmenfarbe mit Pfeil nach oben, beide schließen auf
  ganzer Breite. Abschnitte der Erklärungen als kräftige Balken: „Zu den Einstellungen“ (nur solange sie offen sind),
  „Zum Reiter …“ (nur der gerade offene Reiter – nicht überall dieselbe Hilfe), „Allgemein“.
- Baustein `PebsLeiste` (Block „Fragezeichen und Zahnrad (gleich in allen peBs-Karten)“, Vorlage: peBs-ha-update-ueberwachung (ab 1.3.0)) –
  unverändert übernehmen. Er hält Zeile und Bereiche in einem eigenen Knoten (`#pl`) und setzt ihn nach jedem Zeichnen an
  den Anfang des Schattenbaums: `PebsLeiste.zeichnen(this, { hilfe, einst, einstHilfe, geaendert, neu })` direkt nach
  dem Zeichnen, vor dem Anbinden der Klicks. Offen/zu: `PebsLeiste.offen(karte, name)`, `PebsLeiste.oeffnen(…)`.
- peBs Menü-Zahlen (ab 2.14.0): `pebsEinstellungenPlatz()` gibt `PebsLeiste.platz(this)` zurück – bei offenen
  Einstellungen `#pl-mz`, sonst `null`. Dort stehen die Schalter „Im Menü mitzählen“; Menü-Zahlen zeigt für die Karte kein
  eigenes Zahnrad mehr. Hat die Karte keine eigenen Einstellungen, zeigt sie das Zahnrad nur, wenn Menü-Zahlen nachfragt.
- In dieser Karte:
  - Keine eigenen Einstellungen in der Karte: nur das Fragezeichen.
  - `_hilfe` sammelt beim Zeichnen in `this._plTeile` (`reiter` bzw. `allg` für Schlüssel `allgemein:…`); die drei Erklärungen der Schritte heißen jetzt „1 · Neue Struktur – so funktioniert's“ usw., weil sie nicht mehr im Schritt stehen.
  - `details.mehr`: der Pfeil links (`mdi:chevron-right`) ist ausgeblendet, der Doppelpfeil rechts kommt von `PebsKlappen`.
- Auf- und Zuklappen: gemeinsamer Baustein `PebsKlappen` (unverändert aus peBs News 1.10.0), eingebunden mit
  `PebsKlappen.anbinden(shadowRoot)` – Doppelpfeil rechts an jeder aufklappbaren Zeile, ganze Zeile antippbar, Zeile
  „Zuklappen“ am Ende; ausnehmen mit `data-pebs-klapp="aus"`. Keine eigene `summary::after`-Gestaltung in der Karte.
- Neue Erklärungen weiter mit `_hilfe(…)` im betroffenen Reiter schreiben – sie landen von selbst hinter dem Fragezeichen.
  Nicht wieder unten in den Reiter oder als eigenen Reiter „Hilfe“/„Einstellungen“ bauen.
- Geprüft am 30.12.2026 im Test-Browser (echtes Chrome mit nachgebautem Home Assistant: Fragezeichen, Reiterwechsel,
  Zuklappen, Platz für Menü-Zahlen übersteht das Neuzeichnen); im echten Home Assistant vom Nutzer noch nicht angesehen.

### Zeilenfarben, Version in der Kopfzeile (ab 1.19.1, Baustein `PebsLeiste` wie in peBs-ha-youtube 1.26.5)

- Aufklappbare Zeilen im grünen und blauen Bereich hinterlegt (`--pl-zeile` grau, `--pl-zeile-offen` hellgrün/hellblau, oben und „Zuklappen“ unten) und schmaler.
- Im blauen Bereich keine Trennlinien (`section`, `hr`) und kein Leerraum vor den Überschriften-Balken.
- Versionsnummer rechts in der Kopfzeile: Getter `pebsVersion` der Karte (oder `version` an `PebsLeiste.zeichnen`); eigene Versionszeilen in Erklärungen/Einstellungen entfernt.

## Kleines Fragezeichen am Abschnitt (ab 1.20.0)

- Wunsch des Nutzers (31.12.2026, Regel für alle peBs-Karten, Vorbild peBs Assistent 1.113.0): Die Erklärung zu einem
  einzelnen Abschnitt oder Kasten steht nicht oben hinter dem großen Fragezeichen, sondern hinter einem kleinen grünen
  Fragezeichen rechts in der Überschrift des Abschnitts. Hinter dem großen Fragezeichen bleibt, was die ganze Karte, einen
  ganzen Reiter oder die Einstellungen erklärt.
- Baustein in der Karte: `_hilfeK(key, titel, punkte, nachsatz)` → `{ knopf, text }` (gleich in allen Karten mit diesem
  Umbau; Stil `.hk-knopf`, `.hk-text`, `.hk-zu`, `.hk-kopf`). `knopf` gehört in die Überschrift, `text` direkt darunter.
  Auf und zu geht ohne Neuzeichnen (ein Klick-Hörer an der Wurzel, Attribut `data-hk`); offen bleibt über `_hkOffen`
  auch nach dem Neuzeichnen. Kein Knopf in einen `<button>` setzen.
- Hier: die drei Abschnitte „1 · Neue Struktur“, „2 · Vorhandenes auflösen“, „3 · … umbenennen oder verschieben“ (`p1:`/`p2:`/`p3:<Ziel>`; `_abschnitt(…, hk)` zeigt Knopf und Text nur am offenen Abschnitt); „Läufe“ bleibt hinter dem großen Fragezeichen.
- Neue Abschnitte mit eigener Erklärung genauso bauen, nicht mit `_hilfe(…)`.
- Geprüft am 31.12.2026: Baustein für sich im Test-Browser (öffnen, schließen, Neuzeichnen, 40 px Tippfläche), die Karte
  selbst nur mit `node --check` und den Tests – nicht im Bild und nicht im echten Home Assistant.
