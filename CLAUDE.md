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

## Datenschutz

- Das Repo ist öffentlich: keine echten Ordner-, Datei- oder Labelnamen, Mailadressen, Pfade der NAS oder Zugangsdaten in Code, Tests, Kommentaren oder Commits. Beispiele in `tests/beispiele.py` sind frei erfunden.
- Echte Bestände nur in Home Assistant ansehen (Karte, Dienst `pebs_ordnerstruktur.daten`); in den Chat nur Zählwerte übernehmen, keine Namen.
- Die Integration speichert keine Zugangsdaten: WebDAV und IMAP kommen aus den Einträgen der Integrationen WebDAV und IMAP.
- Nichts ändern ohne OK des Nutzers: „überlegen“, „einlesen“, „auswahl_setzen“, „umbau_setzen“ und „vorschau“ lesen bzw. merken nur; „anlegen“, „aufloesen“, „umbauen“, „rueckgaengig“ und „duplikate_loeschen“ nur nach seiner ausdrücklichen Zustimmung auslösen.

## Aufbau

- Reine Logik ohne Home Assistant (testbar mit `python -m pytest tests`): `ordnung.py` (Kategorien mit Stichwörtern und Domains, Einordnen von Namen, Dateien und Mails, Namensvergleich), `baum.py` (Ordnerbaum), `vorschlag.py` (Vorschlag und Empfehlungen für vorhandene Ordner/Labels), `plan.py` (Drive-Plan auf nachgebildetem Dateisystem: Auflösen mit „so lassen“ und eigenen Zielen, Umbenennen/Verschieben, Duplikate, Namenskonflikte, Umkehren), `plan_mail.py` (Gmail-Plan: Auflösen, Umbenennen/Verschieben per RENAME, Duplikate über Message-ID, Umkehren), `mutf7.py` (IMAP-Namen).
- Unklares in Drive kommt nach `00 Eingang/_Unsortiert/<Ordner>` (`ordnung.UNSORTIERT`, `vorschlag.unklares_pfad`): „00 Eingang“ ist der Import-Ordner von peBs Assistent, und der lässt Ordner mit „_“ vorne liegen. Ändert sich eins davon, im anderen Repo mitziehen.
- Anbindung: `webdav.py` (PROPFIND, MKCOL, MOVE ohne Überschreiben, Löschen nur leerer Ordner, Prüfsummen), `gmail.py` (imaplib im Executor; Labels, MOVE, Papierkorb).
- Home-Assistant-Teil: `koordinator.py` (Abläufe im Hintergrund, Läufe mit Protokoll in eigenen Stores, Rückgängig), `__init__.py` (Dienste, Websocket `pebs_ordnerstruktur/daten`, `/abonnieren`, `/lauf`), `config_flow.py`, `button.py`, `sensor.py`, `diagnostics.py`, Karte in `frontend/`.
- Tests: `tests/ha_attrappe.py` (Home-Assistant-Schnittstellen), `tests/nas.py` (WebDAV im Speicher), `tests/postfach.py` (Gmail im Speicher); `tests/test_ablauf.py` und `tests/test_umbau.py` spielen ganze Läufe samt Rückgängig durch.
- Neue Stichwörter in `ordnung.py` immer normalisiert (ä→ae …) und mit Blick auf Fallen („bank“ in „Datenbank“, „steuer“ in „Heizungssteuerung“) – dafür gibt es `nicht`; Testfall in `tests/test_logik.py` ergänzen.
