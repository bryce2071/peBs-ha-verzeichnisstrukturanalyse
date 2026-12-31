/*
 * peBs Ordnerstruktur – Karte. Wird von der Integration ausgeliefert und auf allen Dashboards geladen.
 *
 * Je Ziel (Drive-Bereich „Meine Dateien“, ein zweiter Drive-Ordner wie „Familie“, Gmail) ein Reiter mit drei
 * getrennten Punkten, jeweils als Aufklapp-Bereich mit Doppelpfeil rechts:
 *   1 Neue Struktur      Vorschlag ansehen, Häkchen setzen, umbenennen, ergänzen – dann „OK – Struktur anlegen“
 *   2 Vorhandenes        Ordner bzw. Labels außerhalb der neuen Struktur als Baum; anhaken, was aufgelöst werden
 *     auflösen           soll – Art (übernehmen, als Unterordner, einzeln einsortieren, so lassen) und Ziel (Ordner der
 *                        Struktur oder ein anderer bzw. neuer Ordner) stehen schon als Empfehlung da
 *   3 Umbenennen oder    einzelne oder mehrere Ordner bzw. Labels gezielt umbenennen oder woandershin schieben –
 *     verschieben        unabhängig von der neuen Struktur
 * Punkt 2 und 3 haben je eine eigene Vorschau (was passiert, Duplikate, Hinweise) – geändert wird erst nach Bestätigung.
 * Jeder Punkt, der Reiter „Läufe“ und „Wichtig zu wissen“ haben eine zugeklappte Erklärung („So funktioniert's“).
 * Reiter „Läufe“: jeder Lauf mit Ergebnis, Protokoll, „Rückgängig“ und (Drive) „Duplikate endgültig löschen“.
 * Läuft etwas, zeigt ein Balken den Fortschritt; „Abbrechen“ hält nach dem aktuellen Schritt an.
 *
 * type: custom:pebs-ordnerstruktur-karte
 * ziel: drive          # optional: nur ein Ziel zeigen (drive, gemeinsam oder gmail)
 * titel: Ordnerstruktur # optional
 */
(() => {
  const TAG = "pebs-ordnerstruktur-karte";
  const VERSION = "1.20.0";
  const HERKUNFT = "peBs Ordnerstruktur";
  if (customElements.get(TAG)) return;

  const DOMAIN = "pebs_ordnerstruktur";
  const ZIEL_NAMEN = { drive: "Synology Drive", gemeinsam: "Zweiter Drive-Ordner", gmail: "Gmail" };
  const ZIEL_ICON = { drive: "mdi:folder-network-outline", gemeinsam: "mdi:folder-account-outline", gmail: "mdi:gmail" };
  const ZIELE_ALLE = ["drive", "gemeinsam", "gmail"];
  const ICON_ZU = "mdi:chevron-double-down";
  const ICON_AUF = "mdi:chevron-double-up";
  const LAUF_ICON = {
    ueberlegen: "mdi:lightbulb-on-outline", anlegen: "mdi:folder-plus-outline", aufloesen: "mdi:folder-move-outline",
    umbau: "mdi:folder-swap-outline", wechsel: "mdi:folder-arrow-right-outline", leer: "mdi:folder-remove-outline", rueckgaengig: "mdi:undo-variant", duplikate_loeschen: "mdi:delete-sweep-outline",
    dateien_loeschen: "mdi:file-remove-outline",
  };
  const AENDERNDE_LAEUFE = ["anlegen", "aufloesen", "umbau", "rueckgaengig"];
  const EINGABEN = ["namefeld", "zielpfad", "umb_name", "umb_ort", "umb_ort_alle"];
  const UMBAU_TEXT = { umbenennen: "umbenennen", verschieben: "verschieben", beides: "verschieben und umbenennen",
    zusammenfuehren: "zusammenführen", gleich: "unverändert", fehler: "geht nicht" };
  const STATUS = {
    laeuft: ["läuft", "var(--info-color, #039be5)"], fertig: ["fertig", "var(--success-color, #4caf50)"],
    teilweise: ["mit Fehlern", "var(--warning-color, #ff9800)"], fehler: ["Fehler", "var(--error-color, #db4437)"],
    abgebrochen: ["abgebrochen", "var(--warning-color, #ff9800)"],
  };
  const SICHERHEIT = { sicher: "sicher", wahrscheinlich: "wahrscheinlich", unklar: "unklar" };
  const SEITE = 200;

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const zahl = (n) => new Intl.NumberFormat("de-DE").format(Number(n) || 0);
  const mz = (n, eins, viele) => `${zahl(n)} ${Number(n) === 1 ? eins : viele}`;
  const groesse = (b) => {
    b = Number(b) || 0;
    if (b < 1024) return `${b} B`;
    const e = ["KB", "MB", "GB", "TB"];
    let i = -1;
    do { b /= 1024; i++; } while (b >= 1024 && i < e.length - 1);
    return `${new Intl.NumberFormat("de-DE", { maximumFractionDigits: b < 10 ? 1 : 0 }).format(b)} ${e[i]}`;
  };
  const zeit = (iso) => {
    if (!iso) return "–";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  };
  const blatt = (p) => String(p).split("/").pop();
  const elternVon = (p) => { const i = String(p).lastIndexOf("/"); return i < 0 ? "" : p.slice(0, i); };
  const sauber = (n) => String(n || "").replace(/[\\/:*?"<>|\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim().replace(/^\.+|\.+$/g, "").slice(0, 120);
  const kopie = (x) => JSON.parse(JSON.stringify(x ?? null));
  const nachName = (a, b) => (a === "." ? -1 : b === "." ? 1 : blatt(a).localeCompare(blatt(b), "de", { numeric: true, sensitivity: "base" }));
  const darin = (keys, pfad) => { let n = 0; for (const p of keys) if (p.startsWith(`${pfad}/`)) n++; return n; };

  const CSS = `
    :host { display: block; }
    ha-card { padding: 12px 16px 14px; color: var(--primary-text-color); }
    .kopf { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
    .kopf > ha-icon { color: var(--primary-color); --mdc-icon-size: 26px; }
    .kopf .titel { font-size: 1.25em; font-weight: 500; flex: 1; }
    .kopf .version { color: var(--secondary-text-color); font-size: 0.8em; }
    .reiter { display: flex; gap: 6px; flex-wrap: wrap; margin: 6px 0 10px; }
    .reiter button { font: inherit; display: inline-flex; gap: 6px; align-items: center; border: 1px solid var(--divider-color);
      background: none; color: var(--primary-text-color); border-radius: 18px; padding: 6px 14px; cursor: pointer; }
    .reiter button.an { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
    .reiter ha-icon { --mdc-icon-size: 18px; }
    .zahl { background: var(--secondary-background-color); color: var(--primary-text-color); border-radius: 10px;
      padding: 0 7px; font-size: 0.85em; }
    .reiter button.an .zahl { background: rgba(255,255,255,.25); color: inherit; }
    /* Kleines Fragezeichen am Abschnitt (gleich in allen peBs-Karten mit Abschnitts-Erklärungen) */
    .hk-knopf { flex: none; align-self: center; width: 40px; height: 40px; margin: -9px -8px -9px auto; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--success-color, #43a047); cursor: pointer; display: inline-grid; place-items: center; font: inherit; vertical-align: middle; }
    .hk-knopf ha-icon, h2 .hk-knopf ha-icon, h3 .hk-knopf ha-icon, h4 .hk-knopf ha-icon { --mdc-icon-size: 22px; color: var(--success-color, #43a047); }
    .hk-knopf:hover, .hk-knopf:focus-visible { background: color-mix(in srgb, var(--success-color, #43a047) 18%, transparent); outline: none; }
    .hk-kopf { display: flex; align-items: center; gap: 6px; }
    .ueberschrift > .hk-knopf { margin: -4px 0; }
    .hk-text { margin: 6px 0 8px; border: 2px solid var(--success-color, #43a047); border-radius: 10px; overflow: hidden; background: color-mix(in srgb, var(--success-color, #43a047) 9%, var(--card-background-color, #fff)); font-weight: 400; text-align: left; }
    .hk-text[hidden] { display: none; }
    .hk-inhalt { padding: 8px 12px; font-size: 13px; line-height: 1.45; color: var(--primary-text-color); }
    .hk-inhalt ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; } .hk-inhalt p { margin: 6px 0 0; } .hk-inhalt b { font-weight: 600; }
    .hk-zu { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 26px; margin: 0; padding: 2px 12px; border: 0; border-radius: 0; background: var(--success-color, #43a047); color: #fff; font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; text-align: left; --mdc-icon-size: 16px; }
    .hk-zu ha-icon { color: #fff; --mdc-icon-size: 16px; }
    .abschnitt { border-top: 1px solid var(--divider-color); padding: 10px 0 4px; }
    .abschnitt:first-of-type { border-top: none; }
    .ueberschrift { display: flex; align-items: center; gap: 8px; cursor: pointer; user-select: none; min-height: 32px; }
    .ueberschrift > ha-icon:first-child { color: var(--primary-color); --mdc-icon-size: 22px; }
    .ueberschrift .t { font-weight: 500; font-size: 1.05em; flex: 1; }
    .ueberschrift .zusatz { color: var(--secondary-text-color); font-size: 0.9em; }
    .ueberschrift .pfeil { color: var(--primary-color); --mdc-icon-size: 22px; }
    .inhalt { padding: 6px 0 4px; display: flex; flex-direction: column; gap: 8px; }
    .leise { color: var(--secondary-text-color); font-size: 0.9em; }
    .knoepfe { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .knopf { font: inherit; color: var(--primary-color); background: none; border: 1px solid var(--divider-color); border-radius: 18px;
      padding: 6px 14px; cursor: pointer; display: inline-flex; gap: 6px; align-items: center; }
    .knopf:hover { background: var(--secondary-background-color); }
    .knopf ha-icon { --mdc-icon-size: 18px; }
    .knopf.haupt { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
    .knopf.gefahr { color: var(--error-color, #db4437); }
    .knopf.haupt.gefahr { background: var(--error-color, #db4437); color: #fff; }
    .knopf:disabled { opacity: .45; cursor: default; }
    .klein { font-size: 0.85em; padding: 3px 10px; }
    .banner { border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; }
    .banner.job { border: 1px solid var(--primary-color); }
    .banner.fehler { border: 1px solid var(--error-color, #db4437); color: var(--error-color, #db4437); }
    .banner.hinweis { border: 1px solid var(--warning-color, #ff9800); }
    .zeile { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .zeile > ha-icon { --mdc-icon-size: 20px; flex: none; }
    .balken { height: 8px; border-radius: 4px; background: var(--secondary-background-color); overflow: hidden; }
    .balken > div { height: 100%; background: var(--primary-color); border-radius: 4px; transition: width .6s ease; }
    .balken.unbestimmt > div { width: 30% !important; animation: hinher 1.4s ease-in-out infinite alternate; }
    @keyframes hinher { from { margin-left: 0; } to { margin-left: 70%; } }
    .baum { display: flex; flex-direction: column; }
    .knoten { display: flex; align-items: flex-start; gap: 6px; padding: 5px 0; border-bottom: 1px solid var(--divider-color); }
    .knoten:last-child { border-bottom: none; }
    .knoten .einzug { flex: none; }
    .knoten .auf { background: none; border: none; padding: 0; cursor: pointer; color: var(--primary-color); display: inline-flex;
      width: 22px; justify-content: center; flex: none; }
    .knoten .auf ha-icon { --mdc-icon-size: 20px; transition: transform .2s; }
    .knoten .auf.offen ha-icon { transform: rotate(90deg); }
    .knoten .platz { width: 22px; flex: none; }
    .knoten input[type=checkbox] { width: 18px; height: 18px; margin: 1px 0 0; accent-color: var(--primary-color); flex: none; }
    .knoten .mitte { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
    .knoten .name { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; overflow-wrap: anywhere; }
    .knoten .name ha-icon { --mdc-icon-size: 18px; color: var(--secondary-text-color); }
    .knoten.aus .name { color: var(--secondary-text-color); text-decoration: line-through; }
    .knoten .werkzeug { display: flex; gap: 2px; flex: none; }
    .knoten .werkzeug button { background: none; border: none; cursor: pointer; color: var(--secondary-text-color); padding: 2px;
      border-radius: 50%; display: inline-flex; }
    .knoten .werkzeug button:hover { background: var(--secondary-background-color); color: var(--primary-color); }
    .knoten .werkzeug ha-icon { --mdc-icon-size: 18px; }
    .marke { font-size: 0.78em; border-radius: 8px; padding: 1px 7px; background: var(--secondary-background-color);
      color: var(--secondary-text-color); white-space: nowrap; }
    .marke.neu { background: rgba(76,175,80,.15); color: var(--success-color, #4caf50); }
    .marke.warn { background: rgba(255,152,0,.15); color: var(--warning-color, #ff9800); }
    .marke.sicher { background: rgba(76,175,80,.12); color: var(--success-color, #4caf50); }
    .marke.wahrscheinlich { background: rgba(3,155,229,.12); color: var(--info-color, #039be5); }
    .marke.unklar { background: rgba(158,158,158,.15); }
    .wahl { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 2px; }
    @media (max-width: 520px) { .wahl { grid-template-columns: 1fr; } }
    select, input[type=text], input[type=search] { font: inherit; color: var(--primary-text-color);
      background: var(--card-background-color, var(--ha-card-background)); border: 1px solid var(--divider-color);
      border-radius: 8px; padding: 6px 8px; width: 100%; box-sizing: border-box; min-width: 0; }
    select:disabled { opacity: .6; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; }
    .chip { border-radius: 14px; padding: 4px 10px; background: var(--secondary-background-color); display: inline-flex; gap: 6px;
      align-items: center; font-size: 0.92em; }
    .chip ha-icon { --mdc-icon-size: 16px; color: var(--primary-color); }
    .liste { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
    .liste li { padding: 4px 0; border-bottom: 1px solid var(--divider-color); display: flex; gap: 8px; align-items: flex-start;
      overflow-wrap: anywhere; }
    .liste li:last-child { border-bottom: none; }
    .liste li > ha-icon { --mdc-icon-size: 18px; flex: none; margin-top: 1px; }
    .ok { color: var(--success-color, #4caf50); } .warn { color: var(--warning-color, #ff9800); }
    .err { color: var(--error-color, #db4437); } .grau { color: var(--secondary-text-color); }
    details.mehr > summary { cursor: pointer; list-style: none; display: flex; gap: 6px; align-items: center; font-weight: 500; }
    details.mehr > summary::-webkit-details-marker { display: none; }
    details.mehr > summary ha-icon { --mdc-icon-size: 20px; color: var(--primary-color); transition: transform .2s; }
    details.mehr[open] > summary ha-icon { transform: rotate(90deg); }
    /* ab 1.19.0: Der Doppelpfeil rechts (Baustein PebsKlappen) zeigt auf/zu – der Pfeil links entfällt */
    details.mehr > summary ha-icon[icon="mdi:chevron-right"] { display: none; }
    details.mehr > div { padding: 6px 0 0 26px; }
    .lauf { border-bottom: 1px solid var(--divider-color); padding: 8px 0; }
    .lauf:last-child { border-bottom: none; }
    .lauf .lkopf { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
    .lauf .lkopf > ha-icon.art { --mdc-icon-size: 22px; color: var(--primary-color); flex: none; margin-top: 2px; }
    .lauf .lmitte { flex: 1; min-width: 0; }
    .lauf .ltitel { font-weight: 500; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .lauf .ltext { color: var(--secondary-text-color); font-size: 0.92em; margin-top: 2px; }
    .lauf .lpfeil { color: var(--primary-color); --mdc-icon-size: 22px; transition: transform .2s; flex: none; }
    .lauf.offen .lpfeil { transform: rotate(90deg); }
    .lauf .ldetail { padding: 8px 0 2px 32px; display: flex; flex-direction: column; gap: 8px; }
    .status { border-radius: 10px; padding: 1px 8px; font-size: 0.8em; font-weight: 500; color: #fff; }
    .frage { border: 1px solid var(--error-color, #db4437); border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; }
    .haken { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
    .haken input { width: 18px; height: 18px; margin: 1px 0 0; accent-color: var(--primary-color); flex: none; }
    .filter { display: flex; gap: 6px; flex-wrap: wrap; }
    .grund { font-size: 0.85em; color: var(--secondary-text-color); }
    .ziel-text { font-size: 0.85em; color: var(--secondary-text-color); }
    .ziel-text b { color: var(--primary-text-color); font-weight: 500; }
    .box { border: 1px solid var(--primary-color); border-radius: 10px; padding: 10px 12px; display: flex;
      flex-direction: column; gap: 8px; }
    .box > .boxkopf { display: flex; gap: 8px; align-items: center; font-weight: 500; }
    .box > .boxkopf ha-icon { --mdc-icon-size: 20px; color: var(--primary-color); }
    .eigen { margin-top: 2px; }
    .marke.gleich { opacity: .7; }
    .marke.fehler { background: rgba(219,68,55,.12); color: var(--error-color, #db4437); }
    .marke.zusammenfuehren { background: rgba(255,152,0,.15); color: var(--warning-color, #ff9800); }
    .marke.umbenennen, .marke.verschieben, .marke.beides { background: rgba(3,155,229,.12); color: var(--info-color, #039be5); }
    .sammel { display: grid; grid-template-columns: 1fr auto; gap: 6px; align-items: center; }
    details.hilfe { border: 1px dashed var(--divider-color); border-radius: 10px; padding: 6px 10px; }
    details.hilfe > summary { cursor: pointer; list-style: none; display: flex; gap: 6px; align-items: center;
      color: var(--primary-color); font-size: 0.92em; font-weight: 500; }
    details.hilfe > summary::-webkit-details-marker { display: none; }
    details.hilfe > summary ha-icon { --mdc-icon-size: 18px; }
    details.hilfe > summary .pfeil { margin-left: auto; transition: transform .2s; }
    details.hilfe[open] > summary .pfeil { transform: rotate(180deg); }
    .hilfe-text { font-size: 0.9em; line-height: 1.45; padding-top: 6px; }
    .hilfe-text ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
    .hilfe-text p { margin: 6px 0 0; }
    .hilfe-text b { font-weight: 500; }
  `;

  // ------------------------------------------------------------------ Position halten (gleich in allen peBs-Karten)
  // Was man antippt, bleibt beim Neuzeichnen der Karte genau an seiner Stelle auf dem Bildschirm – auch wenn sie kurz
  // nachlädt (solange hält die Karte ihre Höhe). Verschwindet es (z. B. ein erledigter Eintrag), rückt das Nächste an
  // seine Stelle. Zeichnet die Karte ohne Tippen neu (neue Daten), bleibt stehen, was oben im Bild ist. Rollt man selbst
  // (Wischen, Mausrad, Tasten), tippt man außerhalb der Karte oder ändert sich die Größe des Bildes (Tastatur auf dem
  // Handy), hält der Baustein nichts mehr fest; Elemente in einem Fenster über der Seite hält er nie. Von selbst rollt
  // eine Karte nie mehr ganz nach oben: PebsPosition.zeigen(el) bringt Aufgeklapptes nur so weit ins Bild, dass sein
  // Anfang zu sehen ist ({ ganz: true }: das ganze Element, wenn es passt); nur Sprünge aus einer anderen Karte dürfen
  // mit { oben: true } an den oberen Rand. Erkannt werden Elemente am Merkmal (data-…, id, name, for, href; sonst Tag und
  // Klassen) und ihrer Nummer darunter – so übersteht der Halt das Neuzeichnen (innerHTML).
  // „Weitere zeigen“ (Attribut data-pebs-weiter am Knopf, bei Umschaltern nur im zugeklappten Zustand): gehalten wird,
  // was über dem Knopf steht, nicht der Knopf oder das Nächste – neue Zeilen wachsen nach unten, die Ansicht bleibt stehen.
  // Einbinden: PebsPosition.anbinden(this.shadowRoot) direkt nach attachShadow; mehrfaches Anbinden schadet nicht.
  class PebsPosition {
    static anbinden(wurzel) {
      if (!wurzel || typeof MutationObserver === "undefined" || typeof wurzel.addEventListener !== "function") return null;
      let p = PebsPosition.gebunden.get(wurzel);
      if (!p) {
        try {
          p = new PebsPosition(wurzel);
        } catch (_e) {
          return null; // Tests ohne echtes DOM: ohne Halt
        }
        PebsPosition.gebunden.set(wurzel, p);
      }
      return p;
    }

    // Element ins Bild bringen, ohne zu springen: nur wenn sein Anfang nicht zu sehen ist, und nur so weit wie nötig.
    static zeigen(el, { oben = false, ganz = false, glatt = true } = {}) {
      if (!el?.isConnected || typeof el.getBoundingClientRect !== "function") return;
      for (const w of [el.shadowRoot, el.getRootNode?.()]) {
        const p = w && PebsPosition.gebunden.get(w);
        if (!p) continue;
        p.loslassen(); // die Karte will selbst dorthin – nichts mehr festhalten …
        p.frei = Date.now() + 1200; // … auch nicht beim gleich folgenden Neuzeichnen
      }
      const r = el.getBoundingClientRect();
      if (!r.height && !r.width) return;
      const kopf = PebsPosition.kopf(el);
      const hoehe = window.innerHeight || document.documentElement.clientHeight || 0;
      let dy = 0;
      if (oben || r.top < kopf) dy = r.top - kopf - 8;
      else {
        // so viel vom Anfang soll zu sehen sein: ein Drittel des Bildes – mit ganz das ganze Element, wenn es passt
        const passt = ganz && r.height <= hoehe - kopf - 16;
        const anfang = passt ? r.height : Math.min(r.height, Math.max(80, (hoehe - kopf) * 0.33));
        if (r.top + anfang > hoehe) dy = Math.min(r.top + anfang - hoehe + 8, r.top - kopf - 8);
      }
      if (Math.abs(dy) >= 1) PebsPosition.rollen(el, dy, glatt);
    }

    // Unterkante der Kopfleiste von Home Assistant (Titel und Tabs) – darunter beginnt das Sichtbare
    static kopf(start) {
      let n = start;
      for (let i = 0; i < 40 && n; i += 1) {
        const host = n.getRootNode?.()?.host;
        if (!host) break;
        if (host.localName === "hui-root") {
          const r = host.shadowRoot?.querySelector(".header")?.getBoundingClientRect();
          if (r) return r.height > 0 ? Math.max(0, r.bottom) : 0;
          break;
        }
        n = host;
      }
      try {
        const h = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--header-height"));
        return Number.isFinite(h) && h > 0 ? h : 56;
      } catch (_e) {
        return 56;
      }
    }

    // Der Bereich, in dem die Karte rollt (in Home Assistant meist die ganze Seite)
    static rollbar(start) {
      for (let n = start; n;) {
        n = n.assignedSlot || n.parentElement || n.parentNode?.host || null;
        if (!n || n === document.body || n === document.documentElement) break;
        let oy = "";
        try {
          oy = getComputedStyle(n).overflowY;
        } catch (_e) {
          oy = "";
        }
        if (["auto", "scroll", "overlay"].includes(oy) && n.scrollHeight > n.clientHeight + 1) return n;
      }
      return document.scrollingElement || document.documentElement;
    }

    // Rollen; gibt den Bereich zurück und wie weit er sich (sofort) bewegt hat
    static rollen(start, dy, glatt = false) {
      const s = PebsPosition.rollbar(start);
      const vorher = s.scrollTop;
      let ruhig = false;
      try {
        ruhig = matchMedia("(prefers-reduced-motion: reduce)").matches;
      } catch (_e) {
        ruhig = false;
      }
      try {
        s.scrollBy({ top: dy, behavior: glatt && !ruhig ? "smooth" : "instant" });
      } catch (_e) {
        s.scrollTop += dy;
      }
      return { s, bewegt: s.scrollTop - vorher };
    }

    // Merkmal eines Elements, das das Neuzeichnen übersteht (leer: keins)
    static merkmal(el) {
      if (!el || el.nodeType !== 1 || !el.attributes) return "";
      const teile = [];
      for (const a of el.attributes) {
        const stark = (a.name.startsWith("data-") && !a.name.startsWith("data-pebs")) ||
          ["id", "name", "for", "href"].includes(a.name);
        if (stark && a.value.length <= 300) teile.push(`[${a.name}="${window.CSS.escape(a.value)}"]`);
      }
      if (teile.length) return el.localName + teile.join("");
      const klassen = [...(el.classList || [])].filter((k) => !/^(auf|zu|offen|aktiv|an|aus|busy|laeuft|neu|gewaehlt|markiert)$/.test(k));
      return klassen.length ? el.localName + klassen.map((k) => `.${window.CSS.escape(k)}`).join("") : "";
    }

    static global() {
      if (PebsPosition.angemeldet) return;
      PebsPosition.angemeldet = true;
      const nutzer = () => {
        const t = Date.now();
        for (const p of PebsPosition.alle) {
          if (!p.wurzel.host?.isConnected) PebsPosition.alle.delete(p); // kommt beim nächsten Tippen wieder dazu
          p.bewegt = t;
          p.loslassen();
        }
      };
      let startY = null;
      window.addEventListener("wheel", nutzer, { passive: true, capture: true });
      window.addEventListener("touchstart", (ev) => { startY = ev.touches?.[0]?.clientY ?? null; }, { passive: true, capture: true });
      window.addEventListener("touchmove", (ev) => {
        const y = ev.touches?.[0]?.clientY;
        if (startY === null || y === undefined || Math.abs(y - startY) > 10) nutzer(); // kleines Zittern beim Tippen zählt nicht
      }, { passive: true, capture: true });
      window.addEventListener("keydown", (ev) => {
        const t = ev.composedPath?.()[0];
        if (t && (t.isContentEditable || ["input", "textarea", "select"].includes(t.localName))) return;
        if (["PageDown", "PageUp", "ArrowDown", "ArrowUp", "Home", "End", " "].includes(ev.key)) nutzer();
      }, true);
      // Ein Tipp außerhalb einer Karte (auch auf die Bildlaufleiste) beendet ihren Halt
      window.addEventListener("pointerdown", (ev) => {
        const pfad = ev.composedPath?.() || [];
        for (const p of PebsPosition.alle) if (!pfad.includes(p.wurzel)) p.loslassen();
      }, { passive: true, capture: true });
      // Tastatur auf dem Handy, Drehen, anderes Fenster: das Bild ändert sich – der Browser rollt dann selbst
      window.addEventListener("resize", nutzer, { passive: true });
      window.visualViewport?.addEventListener("resize", nutzer, { passive: true });
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.halt = null; // nach dem Tippen: { kette, seit, ende, max, hoehe }
      this.oben = null; // ohne Tippen: was oben im Bild ist
      this.bewegt = 0;
      this.gerollt = 0;
      this.min = null;
      this.box = null;
      this.uhr = null;
      this.bild = 0;
      this.frei = 0; // bis dahin hält der Baustein nichts fest (die Karte rollt selbst, zeigen)
      const merken = (ev) => this.tippen(ev);
      wurzel.addEventListener("pointerdown", merken, true);
      wurzel.addEventListener("click", merken, true);
      wurzel.addEventListener("change", merken, true);
      wurzel.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") merken(ev); }, true);
      PebsPosition.global();
      this.zeichnenAbfangen();
      this.beob = new MutationObserver(() => this.neu());
      this.beob.observe(wurzel, { childList: true, subtree: true });
    }

    // Zeichnet die Karte alles neu (wurzel.innerHTML = …), ist die neue ha-card einen Moment lang leer. Der Browser
    // rollte dann ganz nach oben. Deshalb vorher die Höhe festhalten; neu() gibt sie wieder frei.
    zeichnenAbfangen() {
      const art = typeof ShadowRoot === "undefined" ? null : Object.getOwnPropertyDescriptor(ShadowRoot.prototype, "innerHTML")
        || Object.getOwnPropertyDescriptor(window.Element?.prototype || {}, "innerHTML");
      if (!art?.set || !(this.wurzel instanceof ShadowRoot)) return;
      const p = this;
      Object.defineProperty(this.wurzel, "innerHTML", {
        configurable: true,
        get() { return art.get.call(this); },
        set(html) {
          const host = this.host;
          if (!p.min && host?.isConnected && host.style) {
            const h = host.getBoundingClientRect().height;
            if (h && PebsPosition.rollbar(host).scrollTop >= 1) {
              p.min = { alt: host.style.minHeight };
              host.style.minHeight = `${Math.round(h)}px`;
            }
          }
          art.set.call(this, html);
        },
      });
    }

    // Die neue ha-card, solange sie ihren Inhalt noch nicht zeigt (Lit zeichnet erst im nächsten Schritt)
    unfertig() {
      const k = this.wurzel.querySelector("ha-card");
      return k?.shadowRoot && !k.shadowRoot.querySelector("slot") ? k : null;
    }

    tippen(ev) {
      const jetzt = Date.now();
      if (ev.type !== "pointerdown" && this.halt && jetzt - this.halt.seit < 800) return; // schon gemerkt
      const host = this.wurzel.host;
      if (!host?.isConnected) return;
      const pfad = ev.composedPath?.() || [];
      const ziel = pfad.find((n) => n?.nodeType === 1 && n.getRootNode?.() === this.wurzel);
      const kette = [];
      for (let el = ziel; el && kette.length < 8; el = el.parentElement) {
        const k = this.eintrag(el);
        if (k) kette.push(k);
      }
      // Eindeutige Merkmale (data-…, id) zuerst: Klassen allein treffen nach dem Aufklappen leicht die nächste Zeile
      kette.sort((a, b) => b.sel.includes("[") - a.sel.includes("["));
      const oben = this.obenFinden();
      if (oben) kette.push(oben); // zur Not: was oben im Bild ist
      const weiter = pfad.find((n) => n?.nodeType === 1 && n.hasAttribute?.("data-pebs-weiter"));
      const fest = weiter ? this.darueber(weiter) : null;
      if (fest) kette.splice(0, kette.length, fest);
      if (!kette.length) return;
      PebsPosition.alle.add(this);
      this.anschliessen();
      this.mindestEnde();
      this.halt = { kette, seit: jetzt, ende: jetzt + PebsPosition.FENSTER, max: jetzt + PebsPosition.MAX,
        hoehe: host.getBoundingClientRect().height || 0 };
      this.wecker();
    }

    // Was über einem Knopf „Weitere zeigen“ steht (am Knopf hochsteigen, bis davor etwas mit Merkmal kommt)
    darueber(knopf) {
      for (let n = knopf; n && n.getRootNode?.() === this.wurzel; n = n.parentElement) {
        const oben = n.getBoundingClientRect().top;
        for (let v = n.previousElementSibling; v; v = v.previousElementSibling) {
          const k = v.getBoundingClientRect().bottom <= oben + 1 ? this.eintrag(v) : null;
          if (k) return { ...k, danach: null, davor: null };
        }
      }
      return null;
    }

    eintrag(el) {
      const sel = PebsPosition.merkmal(el);
      if (!sel) return null;
      const r = el.getBoundingClientRect();
      if (!r.height && !r.width) return null;
      return { sel, nr: this.nummer(el, sel), top: r.top, danach: this.nachbar(el, "nextElementSibling"),
        davor: this.nachbar(el, "previousElementSibling") };
    }

    nachbar(el, richtung) {
      let n = el[richtung];
      for (let i = 0; n && i < 6; i += 1, n = n[richtung]) {
        const sel = PebsPosition.merkmal(n);
        const r = n.getBoundingClientRect();
        if (sel && (r.height || r.width)) return { sel, nr: this.nummer(n, sel), top: r.top };
      }
      return null;
    }

    nummer(el, sel) {
      try {
        return Math.max(0, [...this.wurzel.querySelectorAll(sel)].indexOf(el));
      } catch (_e) {
        return 0;
      }
    }

    finden(sel, nr) {
      try {
        return this.wurzel.querySelectorAll(sel)[nr] || null;
      } catch (_e) {
        return null;
      }
    }

    // Nach dem Neuzeichnen (MutationObserver – noch vor dem nächsten Bild)
    neu(versuch = 0) {
      const jetzt = Date.now();
      if (this.halt && jetzt > this.halt.ende) this.loslassen(false);
      const host = this.wurzel.host;
      if (!host?.isConnected) {
        this.mindestEnde();
        return;
      }
      const karte = versuch < 5 ? this.unfertig() : null;
      if (karte) { // erst messen, wenn die ha-card fertig ist – noch vor dem nächsten Bild, notfalls im nächsten
        const weiter = () => this.neu(versuch + 1);
        if (versuch < 4) Promise.resolve(karte.updateComplete).then(weiter, weiter);
        else requestAnimationFrame(weiter);
        return;
      }
      PebsPosition.alle.add(this);
      this.anschliessen(); // ab jetzt merkt sich der Baustein beim Rollen, was oben im Bild ist
      if (jetzt < this.frei) {
        // die Karte rollt gerade selbst (zeigen) – nichts festhalten
      } else if (this.halt) {
        this.halt.ende = Math.min(this.halt.max, Math.max(this.halt.ende, jetzt + PebsPosition.NACHLAUF));
        this.mindestHalten(); // erst die Höhe halten, dann messen – sonst rollt der Browser schon nach oben
        if (this.halten(this.halt.kette, true)) this.mindestEnde();
        this.wecker();
      } else if (this.oben && jetzt - this.bewegt > 400 && jetzt - this.gerollt > 200) {
        this.halten([this.oben], false); // nicht, während die Seite noch rollt (Schwung nach dem Wischen)
      }
      if (!this.halt) this.mindestEnde();
      this.oben = this.obenFinden();
    }

    halten(kette, tipp) {
      for (const k of kette) {
        let el = this.finden(k.sel, k.nr);
        let soll = k.top;
        if (!el && k.danach) el = this.finden(k.danach.sel, k.danach.nr); // das Nächste rückt an die Stelle
        if (!el && k.davor) {
          el = this.finden(k.davor.sel, k.davor.nr);
          soll = k.davor.top;
        }
        if (!el) continue;
        const r = el.getBoundingClientRect();
        if (!r.height && !r.width) continue;
        const dy = r.top - soll;
        if (Math.abs(dy) < 1) return true;
        const { s, bewegt } = PebsPosition.rollen(this.wurzel.host, dy, false);
        if (Math.abs(bewegt) >= 1 && Math.abs(el.getBoundingClientRect().top - r.top) < 0.5) {
          // bleibt beim Rollen stehen (z. B. in einem Fenster über der Seite): zurück, das Nächste versuchen
          try {
            s.scrollBy({ top: -bewegt, behavior: "instant" });
          } catch (_e) {
            s.scrollTop -= bewegt;
          }
          continue;
        }
        return true;
      }
      return !tipp;
    }

    // Was oben im Bild ist (nur wenn die Karte oben aus dem Bild ragt)
    obenFinden() {
      const host = this.wurzel.host;
      if (!host?.isConnected || typeof this.wurzel.elementFromPoint !== "function") return null;
      const kopf = PebsPosition.kopf(host);
      const h = host.getBoundingClientRect();
      if (h.top >= kopf || h.bottom <= kopf + 20) return null;
      const x = Math.min(Math.max(h.left + h.width / 2, 1), (window.innerWidth || 1) - 1);
      let el = this.wurzel.elementFromPoint(x, kopf + 12);
      for (; el && el.getRootNode?.() === this.wurzel; el = el.parentElement) {
        const k = this.eintrag(el);
        if (k) return k;
      }
      return null;
    }

    anschliessen() {
      const s = PebsPosition.rollbar(this.wurzel.host);
      if (s === this.box) return;
      const auf = s === document.scrollingElement || s === document.documentElement ? window : s;
      if (this.box) (this.box === document.scrollingElement || this.box === document.documentElement ? window : this.box)
        .removeEventListener("scroll", this.beimRollen);
      this.beimRollen = this.beimRollen || (() => {
        this.gerollt = Date.now();
        if (this.bild) return;
        this.bild = requestAnimationFrame(() => {
          this.bild = 0;
          if (!this.halt) this.oben = this.obenFinden();
        });
      });
      auf.addEventListener("scroll", this.beimRollen, { passive: true });
      this.box = s;
    }

    mindestHalten() {
      const host = this.wurzel.host;
      if (this.min || !host?.style || !this.halt?.hoehe) return;
      this.min = { alt: host.style.minHeight };
      host.style.minHeight = `${Math.round(this.halt.hoehe)}px`;
    }

    mindestEnde() {
      const host = this.wurzel.host;
      if (!this.min) return;
      if (host?.style) host.style.minHeight = this.min.alt;
      this.min = null;
    }

    wecker() {
      clearTimeout(this.uhr);
      const h = this.halt;
      if (!h) return;
      this.uhr = setTimeout(() => {
        if (this.halt === h && Date.now() >= h.ende) this.loslassen();
        else if (this.halt === h) this.wecker();
      }, Math.max(50, h.ende - Date.now() + 20));
    }

    loslassen(freigeben = true) {
      this.halt = null;
      clearTimeout(this.uhr);
      if (freigeben) this.mindestEnde();
    }
  }
  PebsPosition.gebunden = new WeakMap();
  PebsPosition.alle = new Set();
  PebsPosition.angemeldet = false;
  PebsPosition.FENSTER = 2500; // so lange nach dem Tippen hält der Baustein fest …
  PebsPosition.NACHLAUF = 1500; // … und nach jedem Neuzeichnen noch so lange (die Antwort des Diensts kommt später) …
  PebsPosition.MAX = 10000; // … höchstens aber so lange

  // ------------------------------------------------------------------ Animierter Aktualisieren-Knopf (gleich in allen peBs-Karten)
  // Knöpfe, die Daten neu holen, tragen data-pebs-ak. Gedrückt dreht sich das ⟳, ein Lichtstreifen läuft über den Knopf und
  // dort steht „Wird aktualisiert …“; danach steht kurz „Aktualisiert“ mit ✓ (grün) oder „Nicht aktualisiert“ (rot, Grund
  // darunter). Läuft eine Aktualisierung im Hintergrund (Zeitplan, anderes Gerät), setzt die Karte data-pebs-ak="laeuft" –
  // dann dreht sich der Knopf ebenso (ohne ✓ am Ende). Der Zustand hängt am Merkmal des Knopfs (Aktion,
  // Kennung, Beschriftung) und übersteht das Neuzeichnen der Karte; die Drehung läuft dabei ohne Sprung weiter. Eigene
  // Texte: data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" am Knopf oder optionen beim Drücken.
  // Einbinden: PebsAktualisieren.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  // Drücken: PebsAktualisieren.anbinden(wurzel).aktualisieren(knopf, arbeit, optionen). arbeit() meldet: false = nicht
  // aktualisiert, Text = nicht aktualisiert mit Grund, Fehler werfen = nicht aktualisiert mit Fehlertext, null = abgebrochen
  // (keine Anzeige), alles andere = aktualisiert. optionen: { laeuft, ok, fehler } ersetzt die Texte; warten (ms, Standard
  // 15 s): so lange weiterdrehen, wie die Karte den Knopf danach noch als laufend zeigt.
  class PebsAktualisieren {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let a = PebsAktualisieren.gebunden.get(wurzel);
      if (!a) {
        a = new PebsAktualisieren(wurzel);
        PebsAktualisieren.gebunden.set(wurzel, a);
      }
      return a;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.staende = new Map(); // Merkmal → { phase, beginn, texte, grund }
      this.extern = new Map(); // Merkmal → Beginn einer Aktualisierung, die die Karte als laufend zeigt
      this.geaendert = new Set();
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsAktualisieren.STIL);
        wurzel.adoptedStyleSheets = [...wurzel.adoptedStyleSheets, blatt];
      } catch (e) {
        /* ohne eigenen Stil: nur Symbol und Text wechseln */
      }
      this.beobachter = typeof MutationObserver === "undefined" ? null : new MutationObserver(() => this.anwenden());
      this.anwenden();
    }

    static merkmal(knopf) {
      if (knopf._pebsAk) return knopf._pebsAk.merkmal;
      const attr = (el) => [...el.attributes]
        .filter((a) => /^(data-|id$|name$|value$|type$)/.test(a.name) && !a.name.startsWith("data-pebs-"))
        .map((a) => `${a.name}=${a.value}`).join(",");
      const teile = [`${knopf.tagName}[${attr(knopf)}]`];
      for (let el = knopf.parentElement; el; el = el.parentElement) {
        const d = el.dataset || {};
        if (d.id || d.key || d.uid) {
          teile.push(`${el.tagName}[${d.id || ""},${d.key || ""},${d.uid || ""}]`);
          break;
        }
      }
      teile.push((knopf.textContent || "").trim());
      return teile.join("|");
    }

    static texte(knopf, s) {
      const [laeuft, ok, fehler] = String(knopf.getAttribute("data-pebs-ak-text") || "").split("|");
      const eigen = Object.fromEntries(Object.entries({ laeuft, ok, fehler }).filter(([, t]) => t));
      return { ...PebsAktualisieren.TEXTE, ...eigen, ...(s ? s.texte : {}) };
    }

    // Zeigt die Karte den Knopf (nach dem Neuzeichnen) als laufend?
    laeuftExtern(merkmal) {
      if (typeof this.wurzel.querySelectorAll !== "function") return false;
      return [...this.wurzel.querySelectorAll('[data-pebs-ak="laeuft"]')].some((k) => PebsAktualisieren.merkmal(k) === merkmal);
    }

    // arbeit ausführen und den Stand am Knopf zeigen
    async aktualisieren(knopf, arbeit, optionen = {}) {
      if (!knopf || !knopf.isConnected) return arbeit();
      if (!knopf.hasAttribute("data-pebs-ak")) knopf.setAttribute("data-pebs-ak", "");
      const merkmal = PebsAktualisieren.merkmal(knopf);
      const alt = this.staende.get(merkmal);
      if (alt && alt.phase === "laeuft") return undefined; // läuft schon
      clearTimeout(alt?.uhr);
      const { warten = 15000, ...texte } = optionen || {};
      const s = { merkmal, phase: "laeuft", beginn: this.extern.get(merkmal) ?? Date.now(), grund: "", texte };
      this.staende.set(merkmal, s);
      this.anwenden();
      const start = Date.now();
      let ergebnis;
      let grund = "";
      try {
        ergebnis = await arbeit();
      } catch (e) {
        ergebnis = false;
        grund = String(e?.message || e || "");
      }
      if (ergebnis === null && !grund) {
        if (this.staende.get(merkmal) === s) this.loesen(merkmal);
        return null;
      }
      if (typeof ergebnis === "string") grund = ergebnis;
      const ok = ergebnis !== false && typeof ergebnis !== "string" && !grund;
      const rest = 1000 - (Date.now() - start); // mindestens eine Umdrehung – man sieht, dass der Druck ankam
      if (rest > 0) await new Promise((fertig) => setTimeout(fertig, rest));
      // Zeigt die Karte noch „läuft“ (Arbeit im Hintergrund), weiterdrehen, bis sie fertig meldet
      const bis = Date.now() + warten;
      while (ok && this.staende.get(merkmal) === s && Date.now() < bis && this.laeuftExtern(merkmal)) {
        await new Promise((fertig) => setTimeout(fertig, 250));
      }
      if (this.staende.get(merkmal) !== s) return ergebnis;
      this.extern.delete(merkmal); // das ✓ kommt von hier, nicht noch einmal vom Ende im Hintergrund
      s.phase = ok ? "ok" : "fehler";
      s.grund = ok ? "" : grund;
      this.anwenden();
      s.uhr = setTimeout(() => {
        if (this.staende.get(merkmal) === s) this.loesen(merkmal);
      }, ok ? 2200 : 6000);
      return ergebnis;
    }

    loesen(merkmal) {
      clearTimeout(this.staende.get(merkmal)?.uhr);
      this.staende.delete(merkmal);
      this.anwenden();
    }

    anwenden() {
      if (!this.wurzel || typeof this.wurzel.querySelectorAll !== "function") return;
      this.beobachter?.disconnect();
      try {
        const jetzt = Date.now();
        const knoepfe = [...this.wurzel.querySelectorAll("[data-pebs-ak]")];
        const gesehen = new Map(); // Merkmal → läuft laut Karte
        for (const k of knoepfe) {
          const m = PebsAktualisieren.merkmal(k);
          gesehen.set(m, gesehen.get(m) || k.getAttribute("data-pebs-ak") === "laeuft");
        }
        // Lauf im Hintergrund zu Ende (oder Knopf nicht mehr zu sehen): einfach wieder normal – das ✓ gibt es nur nach dem Drücken
        for (const m of this.extern.keys()) {
          if (!gesehen.get(m)) this.extern.delete(m);
        }
        for (const [m, laeuft] of gesehen) {
          if (laeuft && !this.extern.has(m)) this.extern.set(m, this.staende.get(m)?.beginn ?? jetzt);
        }
        for (const k of this.geaendert) {
          if (!k.isConnected) {
            k._pebsAkGrund?.remove();
            this.geaendert.delete(k);
          }
        }
        for (const k of knoepfe) {
          const m = PebsAktualisieren.merkmal(k);
          const s = this.staende.get(m);
          const phase = s ? s.phase : this.extern.has(m) ? "laeuft" : "";
          this.zeigen(k, phase, s, s?.beginn ?? this.extern.get(m) ?? jetzt);
        }
      } finally {
        this.beobachter?.observe(this.wurzel, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-pebs-ak"] });
      }
    }

    zeigen(k, phase, s, beginn) {
      if (!phase) {
        if (k._pebsAk) this.zuruecksetzen(k);
        return;
      }
      const grund = phase === "fehler" && s ? s.grund : "";
      if (!k._pebsAk) {
        k._pebsAk = {
          merkmal: PebsAktualisieren.merkmal(k), html: k.innerHTML, phase: "", grund: "",
          titel: k.getAttribute("title"), aria: k.getAttribute("aria-label"),
        };
        this.geaendert.add(k);
      }
      if (k._pebsAk.phase === phase && k._pebsAk.grund === grund) return;
      if (phase === "laeuft" && k._pebsAk.phase !== "laeuft") {
        k.style.setProperty("--pebs-ak-phase", `-${(Date.now() - beginn) % 1000}ms`); // Drehung ohne Sprung fortsetzen
      }
      k._pebsAk.phase = phase;
      k._pebsAk.grund = grund;
      const texte = PebsAktualisieren.texte(k, s);
      const vorlage = document.createElement("template");
      vorlage.innerHTML = k._pebsAk.html;
      const inhalt = vorlage.content;
      const symbol = { laeuft: "mdi:refresh", ok: "mdi:check", fehler: "mdi:alert-circle-outline" }[phase];
      let ikon = inhalt.querySelector("ha-icon");
      if (!ikon) {
        ikon = document.createElement("ha-icon");
        const anderes = inhalt.querySelector("ha-svg-icon, svg");
        if (anderes) anderes.replaceWith(ikon);
        else inhalt.prepend(ikon);
      }
      ikon.setAttribute("icon", symbol);
      ikon.classList.add("pebs-ak-ikon");
      // Beschriftung: der erste Text außerhalb des Symbols bekommt den neuen Text (Leerzeichen davor und danach bleiben),
      // weitere Texte werden leer
      let beschriftet = false;
      const gang = document.createTreeWalker(inhalt, NodeFilter.SHOW_TEXT);
      for (let t = gang.nextNode(); t; t = gang.nextNode()) {
        if (ikon.contains(t) || !t.nodeValue.trim()) continue;
        const [, vor, , nach] = t.nodeValue.match(/^(\s*)([\s\S]*?)(\s*)$/);
        t.nodeValue = beschriftet ? "" : vor + texte[phase] + nach;
        beschriftet = true;
      }
      k.replaceChildren(inhalt);
      k.classList.remove("pebs-ak-laeuft", "pebs-ak-ok", "pebs-ak-fehler");
      k.classList.add(`pebs-ak-${phase}`);
      k.classList.toggle("pebs-ak-rund", !beschriftet);
      if (phase === "laeuft") k.setAttribute("aria-busy", "true");
      else k.removeAttribute("aria-busy");
      const titel = grund ? `${texte[phase]}: ${grund}` : texte[phase];
      k.setAttribute("title", titel);
      if (!beschriftet) k.setAttribute("aria-label", titel);
      k._pebsAkGrund?.remove();
      k._pebsAkGrund = null;
      if (grund && beschriftet) {
        const g = document.createElement("span");
        g.className = "pebs-ak-grund";
        g.setAttribute("role", "alert");
        g.textContent = grund;
        if (k.parentElement) k.parentElement.appendChild(g); // unter die Knopfreihe, nicht zwischen die Knöpfe
        else k.insertAdjacentElement("afterend", g);
        k._pebsAkGrund = g;
      }
    }

    zuruecksetzen(k) {
      const a = k._pebsAk;
      k._pebsAkGrund?.remove();
      k.innerHTML = a.html;
      k.classList.remove("pebs-ak-laeuft", "pebs-ak-ok", "pebs-ak-fehler", "pebs-ak-rund");
      k.removeAttribute("aria-busy");
      k.style.removeProperty("--pebs-ak-phase");
      if (a.titel === null) k.removeAttribute("title");
      else k.setAttribute("title", a.titel);
      if (a.aria === null) k.removeAttribute("aria-label");
      else k.setAttribute("aria-label", a.aria);
      delete k._pebsAk;
      delete k._pebsAkGrund;
      this.geaendert.delete(k);
    }
  }
  PebsAktualisieren.gebunden = new WeakMap();
  PebsAktualisieren.TEXTE = { laeuft: "Wird aktualisiert …", ok: "Aktualisiert", fehler: "Nicht aktualisiert" };
  PebsAktualisieren.STIL = `
    [data-pebs-ak] { transition:transform .12s ease, background-color .25s ease, border-color .25s ease, color .25s ease; }
    [data-pebs-ak]:active { transform:scale(.94); }
    [data-pebs-ak] ha-icon { display:inline-flex; transition:transform .45s ease; }
    @media (hover: hover) {
      [data-pebs-ak]:not(.pebs-ak-laeuft, .pebs-ak-ok, .pebs-ak-fehler, :disabled):hover ha-icon { transform:rotate(180deg); }
    }
    .pebs-ak-laeuft, .pebs-ak-ok, .pebs-ak-fehler { position:relative; overflow:hidden; opacity:1 !important; }
    .pebs-ak-laeuft { pointer-events:none; cursor:progress; }
    .pebs-ak-laeuft .pebs-ak-ikon { animation:pebs-ak-drehen 1s linear infinite; animation-delay:var(--pebs-ak-phase, 0ms); }
    .pebs-ak-laeuft:not(.pebs-ak-rund)::after {
      content:""; position:absolute; inset:0; border-radius:inherit; pointer-events:none;
      background:linear-gradient(105deg, transparent 30%, rgba(255,255,255,.5) 50%, transparent 70%) no-repeat;
      background:linear-gradient(105deg, transparent 30%, color-mix(in srgb, currentColor 40%, transparent) 50%, transparent 70%) no-repeat;
      background-size:250% 100%; animation:pebs-ak-streifen 1.4s ease-in-out infinite;
    }
    .pebs-ak-laeuft.pebs-ak-rund { color:var(--primary-color, #03a9f4) !important; animation:pebs-ak-puls 1.2s ease-out infinite; }
    .pebs-ak-ok { background:var(--success-color, #43a047) !important; border-color:var(--success-color, #43a047) !important; color:#fff !important; }
    .pebs-ak-fehler { background:var(--error-color, #db4437) !important; border-color:var(--error-color, #db4437) !important; color:#fff !important;
      animation:pebs-ak-wackeln .45s ease-in-out; }
    .pebs-ak-ok .pebs-ak-ikon { animation:pebs-ak-hupf .5s cubic-bezier(.3, 1.6, .5, 1) both; }
    .pebs-ak-grund { display:block; flex-basis:100%; margin-top:4px; color:var(--error-color, #db4437); font-size:.8rem; line-height:1.3; }
    @keyframes pebs-ak-drehen { to { transform:rotate(360deg); } }
    @keyframes pebs-ak-streifen { from { background-position:130% 0; } to { background-position:-30% 0; } }
    @keyframes pebs-ak-puls {
      from { box-shadow:0 0 0 0 rgba(3, 169, 244, .45); box-shadow:0 0 0 0 color-mix(in srgb, var(--primary-color, #03a9f4) 45%, transparent); }
      to { box-shadow:0 0 0 10px rgba(3, 169, 244, 0); box-shadow:0 0 0 10px color-mix(in srgb, var(--primary-color, #03a9f4) 0%, transparent); }
    }
    @keyframes pebs-ak-hupf { from { transform:scale(.2) rotate(-120deg); opacity:0; } to { transform:none; opacity:1; } }
    @keyframes pebs-ak-wackeln { 20%, 60% { transform:translateX(-3px); } 40%, 80% { transform:translateX(3px); } }
    @media (prefers-reduced-motion: reduce) {
      .pebs-ak-laeuft .pebs-ak-ikon { animation-duration:2.5s; }
      .pebs-ak-laeuft::after, .pebs-ak-laeuft.pebs-ak-rund, .pebs-ak-ok .pebs-ak-ikon, .pebs-ak-fehler { animation:none; }
    }
  `;

  // ------------------------------------------------------------------ Zeile „Zuletzt aktualisiert“ (gleich in allen peBs-Karten)
  // Steht neben jedem Aktualisieren-Knopf: immer mit Datum und Uhrzeit, z. B. „Zuletzt aktualisiert: 27.12.2026, 17:13 Uhr“.
  // zeit: ISO-Text, Millisekunden oder leer (dann „noch nie“). Reiner Text ohne HTML.
  const pebsStand = (zeit) => {
    const d = new Date(typeof zeit === "string" ? zeit.trim().replace(/^(\d{4}-\d{2}-\d{2}) (?=\d)/, "$1T") : zeit || NaN);
    if (Number.isNaN(d.getTime())) return "Zuletzt aktualisiert: noch nie";
    const z = (n) => String(n).padStart(2, "0");
    return `Zuletzt aktualisiert: ${z(d.getDate())}.${z(d.getMonth() + 1)}.${d.getFullYear()}, ${z(d.getHours())}:${z(d.getMinutes())} Uhr`;
  };
  // ------------------------------------------------------------------ Ende „Animierter Aktualisieren-Knopf“

  // ------------------------------------------------------------------ Suchfeld bleibt beim Tippen stehen
  // Mit innerHTML verlor ein Suchfeld nach jedem Buchstaben den Cursor (die Tastatur schloss sich). Deshalb:
  // einsetzen() lässt das Suchfeld, in das gerade getippt wird, samt seinen Vorfahren stehen und ersetzt nur alles daneben
  // (passt der Aufbau nicht, wie bisher alles). setzen() wählt ein neu gezeichnetes Feld wieder aus – notfalls einen
  // Schritt später, denn die neue ha-card zeigt ihren Inhalt erst, wenn Lit gezeichnet hat; vorher wirkt focus() nicht.
  class PebsFeld {
    static einsetzen(w, html, sel) {
      const feld = sel ? w.activeElement : null;
      let vorlage = null;
      let neu = null;
      if (feld?.localName === "input" && feld.type === "search" && feld.matches(sel)) {
        vorlage = document.createElement("template");
        vorlage.innerHTML = html;
        neu = vorlage.content.querySelector(sel);
      }
      const kette = (el, wurzel) => { const k = []; for (let n = el; n && n !== wurzel; n = n.parentNode) k.unshift(n); return k; };
      const alt = neu ? kette(feld, w) : [];
      const ziel = neu ? kette(neu, vorlage.content) : [];
      if (!alt.length || alt.length !== ziel.length || alt.some((n, i) => n.localName !== ziel[i].localName)) {
        w.innerHTML = html;
        return;
      }
      let eltern = w;
      let neueEltern = vorlage.content;
      alt.forEach((bleibt, i) => {
        const ersatz = ziel[i];
        for (const n of [...eltern.childNodes]) if (n !== bleibt) n.remove();
        const kinder = [...neueEltern.childNodes];
        const stelle = kinder.indexOf(ersatz);
        for (const n of kinder.slice(0, stelle)) eltern.insertBefore(n, bleibt);
        for (const n of kinder.slice(stelle + 1)) eltern.appendChild(n);
        // Merkmale übernehmen; das Feld selbst bleibt, wie es ist, und eigene Elemente wie ha-card behalten ihre
        if (bleibt !== feld) {
          if (!bleibt.localName.includes("-")) for (const a of [...bleibt.attributes]) if (!ersatz.hasAttribute(a.name)) bleibt.removeAttribute(a.name);
          for (const a of [...ersatz.attributes]) if (bleibt.getAttribute(a.name) !== a.value) bleibt.setAttribute(a.name, a.value);
        }
        eltern = bleibt;
        neueEltern = ersatz;
      });
    }

    static setzen(w, el, a = null, b = a) {
      if (!el || w.activeElement === el) return;
      const versuch = () => {
        el.focus({ preventScroll: true });
        if (w.activeElement !== el) return false;
        try { if (a !== null && a !== undefined) el.setSelectionRange(a, b); } catch (_e) { /* nicht jedes Feld */ }
        return true;
      };
      if (versuch()) return;
      Promise.resolve(w.querySelector("ha-card")?.updateComplete).then(() => {
        if (el.isConnected && !w.activeElement) versuch();
      });
    }
  }

  // ------------------------------------------------------------------ Auswahllisten von A bis Z (gleich in allen peBs-Karten)
  // Regel des Nutzers (30.12.2026): Auswahllisten sind alphabetisch von A bis Z sortiert – deutsch, Groß/klein egal, Umlaute
  // beim Grundbuchstaben, Zahlen nach ihrem Wert. Sortiert werden alle <datalist> (Vorschläge beim Tippen) und jedes
  // <select> mit dem Attribut data-pebs-az. Oben bleiben Einträge mit leerem Wert („alle“, „automatisch“, „bitte wählen“),
  // unten Einträge zum Neuanlegen (Wert beginnt mit „+“ oder „__“, oder ist „-“). Die Auswahl bleibt erhalten. Kein
  // data-pebs-az bekommen Listen mit eigener Reihenfolge: Zeiträume, Jahre, Sortierung, Zustand, Einheiten, Stufen.
  // Eine <datalist> mit eigener Reihenfolge bekommt data-pebs-az="aus".
  // Einbinden: PebsAz.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsAz {
    static vergleich(a, b) {
      return String(a ?? "").localeCompare(String(b ?? ""), "de", { sensitivity: "base", numeric: true });
    }

    static ordnen(wurzel) {
      for (const liste of wurzel.querySelectorAll("select[data-pebs-az], datalist")) {
        if (liste.getAttribute("data-pebs-az") === "aus") continue;
        const wahl = liste.tagName === "SELECT";
        const vorher = wahl ? liste.value : null;
        let bewegt = false;
        for (const eltern of [liste, ...liste.querySelectorAll("optgroup")]) {
          const alt = [...eltern.children].filter((o) => o.tagName === "OPTION");
          if (alt.length < 2) continue;
          const neu = alt.map((o, i) => {
            const wert = o.hasAttribute("value") ? o.getAttribute("value") : o.textContent.trim();
            const rang = !wahl ? 1 : wert === "" ? 0 : /^(\+|__)|^-$/.test(wert) ? 2 : 1;
            return { o, i, rang, text: (wahl ? o.textContent : wert || o.textContent).trim() };
          }).sort((a, b) => a.rang - b.rang || (a.rang === 1 ? PebsAz.vergleich(a.text, b.text) : 0) || a.i - b.i).map((x) => x.o);
          if (neu.every((o, i) => o === alt[i])) continue;
          const platz = alt.map((o) => { const p = document.createComment(""); eltern.replaceChild(p, o); return p; });
          platz.forEach((p, i) => eltern.replaceChild(neu[i], p));
          bewegt = true;
        }
        if (bewegt && wahl && liste.value !== vorher) liste.value = vorher;
      }
    }

    static anbinden(wurzel) {
      if (!wurzel || PebsAz.gebunden.has(wurzel) || typeof MutationObserver === "undefined") return;
      PebsAz.gebunden.add(wurzel);
      const beobachter = new MutationObserver(() => lauf());
      const lauf = () => {
        beobachter.disconnect(); // das eigene Umsortieren nicht wieder beobachten
        try { PebsAz.ordnen(wurzel); } catch (_e) { /* eine Liste, die sich nicht sortieren lässt, bleibt, wie sie ist */ }
        beobachter.observe(wurzel, { childList: true, subtree: true });
      };
      lauf();
    }
  }
  PebsAz.gebunden = new WeakSet();
  // ------------------------------------------------------------------ Ende „Auswahllisten von A bis Z“

  // ------------------------------------------------------------------ ✕ zum Leeren (gleich in allen peBs-Karten)
  // Jedes Eingabe- und Suchfeld (Text, Zahl, Suche, E-Mail, Telefon, Passwort, mehrzeilig) zeigt rechts ein ✕, sobald etwas
  // drinsteht: in Suchfeldern immer, in den anderen Feldern, solange man darin schreibt (am Rechner auch beim Darüberfahren).
  // Ein Tipp aufs ✕ leert das Feld und meldet das der Karte wie getippt: „input“ sofort, „change“ beim Verlassen des Felds –
  // oder sofort, wenn das Feld nicht ausgewählt war. Ein Suchfeld, das nicht ausgewählt war, wird dabei nicht ausgewählt
  // (am Handy geht keine Tastatur auf). Strg+Z direkt danach holt den Text zurück. Am Aufbau der Karte ändert sich nichts:
  // Das ✕ ist ein Hintergrundbild im Feld, ein Tipp in seinen Bereich wird abgefangen. Ohne ✕ bleiben Datum und Uhrzeit,
  // schreibgeschützte Felder und Felder mit data-pebs-x="aus" (z. B. mit eigenem Knopf zum Leeren).
  // Einbinden: PebsLeeren.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsLeeren {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let l = PebsLeeren.gebunden.get(wurzel);
      if (!l) {
        l = new PebsLeeren(wurzel);
        PebsLeeren.gebunden.set(wurzel, l);
      }
      return l;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.treffer = null;
      this.ueber = null;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsLeeren.stil());
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), blatt];
      } catch (e) {
        return; // ältere Browser oder Tests ohne echtes DOM: ohne ✕
      }
      if (typeof wurzel.addEventListener !== "function") return;
      this.markieren(wurzel);
      if (typeof MutationObserver !== "undefined") {
        new MutationObserver((liste) => {
          for (const m of liste) for (const n of m.addedNodes) if (n.nodeType === 1) this.markieren(n);
        }).observe(wurzel, { childList: true, subtree: true });
      }
      const an = (art, f) => wurzel.addEventListener(art, f, true);
      an("pointerdown", (e) => this.runter(e));
      an("mousedown", (e) => {
        // Ohne frisches pointerdown hier prüfen: Am Handy schluckt der Griff zum Vergrößern niedriger Textfelder (unten rechts,
        // für Finger größer) die Berührung, nur mousedown und click kommen an (seit 28.12.2026).
        const t = this.treffer;
        if (!t || t.el !== e.target || Date.now() - t.zeit > 2500) this.runter(e);
        if (this.treffer && this.treffer.el === e.target) e.preventDefault(); // Fokus und Einfügemarke bleiben, wo sie sind
      });
      an("click", (e) => this.klick(e));
      an("pointerover", (e) => {
        if (e.pointerType === "mouse") this.breite(e.target);
      });
      an("pointermove", (e) => this.zeiger(e));
      an("pointerout", (e) => {
        if (e.target === this.ueber) this.zeiger(null);
      });
      an("focusin", (e) => this.breite(e.target));
      an("focusout", (e) => this.verlassen(e.target));
      an("input", (e) => {
        if (e.isTrusted && e.target) delete e.target._pebsLeerAlt; // danach selbst getippt: Strg+Z wie gewohnt
        if (e.target && e.target.localName === "textarea") this.breite(e.target); // Rollbalken kann dazukommen
      });
      an("change", (e) => {
        if (e.target) delete e.target._pebsLeerOffen;
      });
      an("keydown", (e) => this.taste(e));
    }

    static feld(el) {
      if (!el || el.nodeType !== 1) return false;
      if (el.localName === "textarea") return true;
      return el.localName === "input" && PebsLeeren.TYPEN.includes(el.type);
    }

    static suche(el) {
      if (el.type === "search" || el.getAttribute("role") === "searchbox") return true;
      const d = el.dataset ? Object.values(el.dataset) : [];
      const text = [el.name, el.getAttribute("class"), el.getAttribute("aria-label"), el.getAttribute("placeholder"), ...d].join(" ");
      return /such|search|filter/i.test(text);
    }

    // Felder kennzeichnen; ohne Platzhalter bekommen sie einen leeren, damit :placeholder-shown „leer“ anzeigt
    markieren(knoten) {
      const liste = PebsLeeren.feld(knoten) ? [knoten] : knoten.querySelectorAll ? knoten.querySelectorAll("input, textarea") : [];
      for (const el of liste) {
        if (!PebsLeeren.feld(el) || el.hasAttribute("data-pebs-x")) continue;
        const suche = PebsLeeren.suche(el);
        el.setAttribute("data-pebs-x", suche ? "suche" : "");
        if (!(el.getAttribute("placeholder") || "").trim()) el.setAttribute("placeholder", " ");
        if (suche && el.isConnected) this.breite(el);
      }
    }

    aktiv(el) {
      const a = el && el.getAttribute("data-pebs-x");
      return a !== null && a !== undefined && a !== "aus";
    }

    // Schmale Felder bekommen ein kleineres ✕; in mehrzeiligen Feldern rückt es links neben den Rollbalken
    breite(el) {
      if (!PebsLeeren.feld(el) || !this.aktiv(el)) return;
      if (el.localName === "textarea") {
        const st = getComputedStyle(el);
        const rb = el.offsetWidth - el.clientWidth - (parseFloat(st.borderLeftWidth) || 0) - (parseFloat(st.borderRightWidth) || 0);
        const neu = rb > 0 ? `${rb}px` : "";
        if (el.style.getPropertyValue("--pebs-x-rb") !== neu) {
          if (neu) el.style.setProperty("--pebs-x-rb", neu);
          else el.style.removeProperty("--pebs-x-rb");
        }
        return;
      }
      const w = el.offsetWidth;
      if (w) el.toggleAttribute("data-pebs-x-eng", w < 110);
    }

    leer(el) {
      try {
        return el.matches(":placeholder-shown");
      } catch (e) {
        return !el.value;
      }
    }

    // Ist das ✕ gerade zu sehen?
    sichtbar(el, e) {
      if (!this.aktiv(el) || el.readOnly || el.disabled || this.leer(el)) return false;
      if (el.getAttribute("data-pebs-x") === "suche" || this.wurzel.activeElement === el) return true;
      if (!e || e.pointerType !== "mouse") return false;
      try {
        return matchMedia("(any-hover: hover)").matches;
      } catch (x) {
        return true;
      }
    }

    // Liegt der Zeiger auf dem ✕? Rechts im Feld, bei mehrzeiligen Feldern oben rechts
    imX(el, e) {
      const r = el.getBoundingClientRect();
      if (!r.width) return false;
      const st = getComputedStyle(el);
      const rechts = el.localName === "textarea" // mehrzeilig: links vom Rollbalken
        ? r.left + (parseFloat(st.borderLeftWidth) || 0) + el.clientWidth
        : r.right - (parseFloat(st.borderRightWidth) || 0);
      const breite = el.hasAttribute("data-pebs-x-eng") ? 26 : 34;
      if (e.clientX < rechts - breite || e.clientX > rechts + 1) return false;
      if (el.localName === "textarea") return e.clientY <= r.top + (parseFloat(st.borderTopWidth) || 0) + 34;
      return true;
    }

    runter(e) {
      this.treffer = null;
      const el = e.target;
      if (e.button || !PebsLeeren.feld(el) || !this.sichtbar(el, e) || !this.imX(el, e)) return;
      this.treffer = { el, fokus: this.wurzel.activeElement === el, zeit: Date.now() };
    }

    klick(e) {
      const t = this.treffer;
      this.treffer = null;
      if (!t || t.el !== e.target || e.button || Date.now() - t.zeit > 2500 || !this.imX(t.el, e)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      this.leeren(t.el, t.fokus);
    }

    leeren(el, fokus) {
      el._pebsLeerAlt = el.value;
      el.value = "";
      this.melden(el, fokus);
      if (fokus && !el.isConnected) this.wiederfinden(el); // die Karte hat das Feld neu gezeichnet: dort weiterschreiben
    }

    // input sofort; change beim Verlassen des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt ist
    melden(el, fokus) {
      let ereignis;
      try {
        ereignis = new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContentBackward" });
      } catch (x) {
        ereignis = new Event("input", { bubbles: true, composed: true });
      }
      el.dispatchEvent(ereignis);
      if (fokus && el.isConnected && this.wurzel.activeElement === el) el._pebsLeerOffen = true;
      else el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    verlassen(el) {
      if (!el || !el._pebsLeerOffen) return;
      delete el._pebsLeerOffen;
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    wiederfinden(alt) {
      const merkmal = (el) => [el.localName, el.type, el.name, el.getAttribute("class"),
        ...[...el.attributes].filter((a) => a.name.startsWith("data-") && !a.name.startsWith("data-pebs-x")).map((a) => `${a.name}=${a.value}`)].join("|");
      const m = merkmal(alt);
      const gleich = [...this.wurzel.querySelectorAll("input, textarea")].filter((el) => merkmal(el) === m);
      if (gleich.length === 1) {
        try {
          gleich[0].focus({ preventScroll: true });
        } catch (x) {
          /* nichts */
        }
      }
    }

    // Strg+Z gleich nach dem Leeren holt den Text zurück
    taste(e) {
      const el = e.target;
      if (!el || el._pebsLeerAlt === undefined || el.value !== "") return;
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || String(e.key).toLowerCase() !== "z") return;
      e.preventDefault();
      const alt = el._pebsLeerAlt;
      delete el._pebsLeerAlt;
      el.value = alt;
      const offen = el._pebsLeerOffen;
      delete el._pebsLeerOffen;
      el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
      if (!offen) el.dispatchEvent(new Event("change", { bubbles: true })); // war das Leeren schon gemeldet, auch das Zurückholen
    }

    // Maus über dem ✕: Hand als Zeiger, ✕ dunkler
    zeiger(e) {
      const el = e && e.pointerType === "mouse" && PebsLeeren.feld(e.target) && this.sichtbar(e.target, e) && this.imX(e.target, e)
        ? e.target : null;
      if (el === this.ueber) return;
      if (this.ueber) this.ueber.removeAttribute("data-pebs-x-ueber");
      this.ueber = el;
      if (el) el.setAttribute("data-pebs-x-ueber", "");
    }

    static stil() {
      const bild = (deckung) => `url("data:image/svg+xml,${encodeURIComponent(
        `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><circle cx='12' cy='12' r='10' fill='#7a7a7a' fill-opacity='${deckung}'/>`
        + "<path d='M8.2 8.2l7.6 7.6M15.8 8.2l-7.6 7.6' stroke='#fff' stroke-width='2.2' stroke-linecap='round'/></svg>")}")`;
      const v = '[data-pebs-x]:not([data-pebs-x="aus"]):not(:placeholder-shown):read-write';
      const zu = (z) => [`${v}:is(:focus, [data-pebs-x="suche"])${z}`];
      const ueber = (z) => [`${v}:hover${z}`];
      const regel = (sel, inhalt) => `${sel.join(", ")} { ${inhalt} }`;
      const an = `padding-right:30px !important; background-image:${bild(0.6)} !important; background-repeat:no-repeat !important;
        background-size:18px 18px !important; background-position:right 7px center !important; background-origin:padding-box !important;`;
      const eng = "padding-right:24px !important; background-size:15px 15px !important; background-position:right 5px center !important;";
      const oben = "background-position:right calc(7px + var(--pebs-x-rb, 0px)) top 7px !important;";
      const ohneDreher = "-webkit-appearance:none; appearance:none; margin:0;";
      return `
        ${regel(zu(""), an)}
        ${regel(zu("[data-pebs-x-eng]"), eng)}
        ${regel(zu("").map((s) => `textarea${s}`), oben)}
        ${regel(zu("[data-pebs-x-eng]").map((s) => `input[type="number"]${s}::-webkit-inner-spin-button`), ohneDreher)}
        @media (any-hover: hover) {
          ${regel(ueber(""), an)}
          ${regel(ueber("[data-pebs-x-eng]"), eng)}
          ${regel(ueber("").map((s) => `textarea${s}`), oben)}
          ${regel(ueber("[data-pebs-x-eng]").map((s) => `input[type="number"]${s}::-webkit-inner-spin-button`), ohneDreher)}
          ${v}[data-pebs-x-ueber] { cursor:pointer !important; background-image:${bild(0.9)} !important; }
        }
        textarea[data-pebs-x]:not([data-pebs-x="aus"]):read-write { padding-right:30px !important; }
        input[type="search"][data-pebs-x]:not([data-pebs-x="aus"])::-webkit-search-cancel-button { -webkit-appearance:none; appearance:none; display:none; }
      `;
    }
  }
  PebsLeeren.TYPEN = ["text", "search", "number", "email", "url", "tel", "password"];
  PebsLeeren.gebunden = new WeakMap();
  // ------------------------------------------------------------------ Ende „✕ zum Leeren“

  // ------------------------------------------------------------------ Markieren und kopieren (gleich in allen peBs-Karten)
  // Home Assistant sperrt im Dashboard das Markieren (hui-root: user-select:none). Der Baustein macht Texte und Zahlen der
  // Karte wieder markierbar (am Handy lange drücken, am Rechner ziehen oder doppelklicken); Knöpfe, Reiter und Schalter
  // bleiben ausgenommen. Solange etwas markiert oder ein Zettel offen ist, hält halten() das Neuzeichnen an und holt es
  // danach nach. Der Klick am Ende einer Markierung löst nichts aus. In Diagrammen öffnet ein Tipp auf einen Teil mit
  // data-tip (HTML) oder SVG-<title> einen Zettel mit den Werten: Er bleibt stehen, bis woanders getippt wird, lässt sich
  // markieren und kopiert mit „Kopieren“ alles. zeigen(html|{text}, ereignis, element[, behaelter]) öffnet ihn auch für eigene Tooltips.
  // Optionen: nurIn = nur diese Teile markierbar, tips = eigene Tooltips der Karte (bei offenem Zettel ausgeblendet),
  // aktionen = weitere Teile, die selbst etwas tun (dort kein Zettel), titel = auch der Hinweistext (title) von HTML-Teilen.
  class PebsMarkieren {
    constructor(wurzel, optionen = {}) {
      this.wurzel = wurzel;
      this.opt = optionen;
      this.wartet = new Map(); // aufgeschobenes Neuzeichnen, je Aufruf nur das letzte
      this.zettelEl = null;
      this.tippsBlatt = null;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsMarkieren.stil(optionen));
        const neu = [blatt];
        if (optionen.tips) {
          this.tippsBlatt = new CSSStyleSheet();
          this.tippsBlatt.replaceSync(`${optionen.tips} { visibility:hidden !important; }`);
          this.tippsBlatt.disabled = true;
          neu.push(this.tippsBlatt);
        }
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), ...neu];
      } catch (e) {
        /* ältere Browser: ohne eigenen Stil */
      }
      if (!wurzel || typeof wurzel.addEventListener !== "function") return; // ohne echtes DOM (Tests)
      wurzel.addEventListener("pointerdown", (e) => this._runter(e), true);
      wurzel.addEventListener("click", (e) => this._klickVorher(e), true);
      wurzel.addEventListener("click", (e) => this._klickNachher(e));
      PebsMarkieren.global();
    }

    static stil(o) {
      return `${o.nurIn || ":host"} { -webkit-user-select:text; user-select:text; -webkit-touch-callout:default; }
      ${PebsMarkieren.NICHT_MARKIERBAR} { -webkit-user-select:none; user-select:none; }
      input, textarea, [contenteditable]:not([contenteditable="false"]) { -webkit-user-select:text; user-select:text; }
      .pebs-mk-zettel { position:absolute; z-index:30; box-sizing:border-box; min-width:130px; max-width:min(300px, calc(100% - 8px));
        padding:8px 10px 6px; border-radius:10px; border:1px solid var(--divider-color, #ddd); text-align:left; white-space:normal;
        background:var(--card-background-color, var(--ha-card-background, #fff)); color:var(--primary-text-color, #212121);
        box-shadow:0 4px 14px rgba(0,0,0,.22); font-size:.82rem; line-height:1.4; font-weight:normal; letter-spacing:normal;
        -webkit-user-select:text; user-select:text; pointer-events:auto; cursor:auto; }
      .pebs-mk-inhalt { overflow-wrap:anywhere; }
      .pebs-mk-inhalt.pebs-mk-text { white-space:pre-line; }
      .pebs-mk-leiste { display:flex; justify-content:flex-end; gap:6px; margin-top:6px; }
      .pebs-mk-zettel button { all:unset; display:inline-flex; align-items:center; box-sizing:border-box; padding:3px 10px; min-height:26px;
        border-radius:13px; border:1px solid var(--divider-color, #ddd); font:inherit; font-size:.78rem; line-height:1.2;
        color:var(--primary-color, #03a9f4); background:transparent; cursor:pointer; -webkit-user-select:none; user-select:none; }
      .pebs-mk-zettel button:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
      .pebs-mk-zettel button.pebs-mk-zu { color:var(--secondary-text-color, #727272); }`;
    }

    // Markierter Text in dieser Karte?
    markiert() {
      let s = null;
      try {
        s = this.wurzel.getSelection ? this.wurzel.getSelection() : document.getSelection();
      } catch (e) {
        s = null;
      }
      if (!s || s.isCollapsed || !s.rangeCount || !String(s).trim()) return false;
      const drin = (n) => !!n && (n === this.wurzel.host || this.wurzel.contains(n));
      if (drin(s.anchorNode) || drin(s.focusNode)) return true;
      try {
        const r = s.getComposedRanges ? s.getComposedRanges({ shadowRoots: [this.wurzel] })[0] : null;
        return !!r && (drin(r.startContainer) || drin(r.endContainer));
      } catch (e) {
        return false;
      }
    }

    belegt() {
      if (this.zettelEl && !this.zettelEl.isConnected) this.zettelZu(false);
      return !!this.zettelEl || this.markiert();
    }

    // Am Anfang des Neuzeichnens: if (this._mk.halten(() => this._render())) return; – später kommt jeder Aufruf einmal dran
    halten(weiter) {
      if (!this.belegt()) return false;
      const k = String(weiter);
      this.wartet.delete(k);
      this.wartet.set(k, weiter);
      PebsMarkieren.wartende.add(this);
      return true;
    }

    nachholen() {
      if (PebsMarkieren.unten || this.belegt()) return;
      PebsMarkieren.wartende.delete(this);
      const alle = [...this.wartet.values()];
      this.wartet.clear();
      alle.forEach((f) => {
        try {
          f();
        } catch (e) {
          console.error(e);
        }
      });
    }

    // Knopf antippen beendet die Markierung, damit er wirkt; in Text tippen erledigt der Browser selbst
    _runter(e) {
      if (e.button || !this.markiert()) return;
      let weg = !!this.opt.nurIn;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.matches(PebsMarkieren.STEUERUNG)) {
          weg = true;
          break;
        }
        const st = getComputedStyle(el);
        const us = st.userSelect || st.webkitUserSelect;
        if (us && us !== "auto") {
          weg = us === "none";
          break;
        }
      }
      if (weg) {
        try {
          document.getSelection().removeAllRanges();
        } catch (e2) {
          /* nichts */
        }
      }
    }

    // Ende einer Markierung (ziehen, doppelt oder dreifach klicken): nicht auf- und zuklappen oder auswählen
    _klickVorher(e) {
      if (e.button || !this.markiert()) return;
      let zusammenfassung = false;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.matches(PebsMarkieren.STEUERUNG)) return;
        if (el.localName === "summary") zusammenfassung = true;
      }
      e.stopImmediatePropagation();
      e.stopPropagation();
      if (zusammenfassung) e.preventDefault();
    }

    _klickNachher(e) {
      if (e.button || this.markiert()) return;
      let quelle = null;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.classList.contains("pebs-mk-zettel") || el.matches(PebsMarkieren.AKTION)) return;
        if (this.opt.aktionen && el.matches(this.opt.aktionen)) return;
        if (!quelle) quelle = PebsMarkieren.quelle(el, this.opt.titel);
      }
      if (!quelle) return;
      // erst nach den Klick-Handlern der Karte: zeichnet sie dabei neu, war es eine Aktion – dann kein Zettel
      const pfad = e.composedPath();
      const ort = { clientX: e.clientX, clientY: e.clientY, composedPath: () => pfad };
      setTimeout(() => {
        if (quelle.el.isConnected && !this.markiert()) {
          this.zeigen(quelle.html != null ? quelle.html : { text: quelle.text }, ort, quelle.el);
        }
      }, 0);
    }

    static quelle(el, mitTitel) {
      const tip = el.getAttribute("data-tip");
      if (tip && tip.trim()) return { el, html: tip };
      if (typeof SVGElement !== "undefined" && el instanceof SVGElement) {
        const t = [...el.children].find((k) => k.localName === "title");
        const text = t ? t.textContent.trim() : "";
        if (text) return { el, text };
      }
      const titel = mitTitel ? (el.getAttribute("title") || "").trim() : "";
      return titel ? { el, text: titel } : null;
    }

    // Zettel mit den Werten (html: Text mit HTML der Karte, sonst { text }); behaelter: wohin (auch die Wurzel selbst)
    zeigen(inhaltWert, ereignis, el, behaelter) {
      this.zettelZu(false);
      const pfad = ereignis && ereignis.composedPath ? ereignis.composedPath() : [];
      // Kind ohne eigenes Schatten-DOM (dort würde der Zettel nicht gezeigt), sonst die Wurzel selbst
      const ohne = (x) => x && x.nodeType === 1 && !x.shadowRoot && !/^(style|link|script|template)$/.test(x.localName);
      behaelter = behaelter
        || pfad.find((x) => x && x.localName === "ha-card" && this.wurzel.contains(x))
        || (el && el.closest && el.closest("ha-card"))
        || this.wurzel.querySelector("ha-card")
        || [...this.wurzel.children].find(ohne)
        || this.wurzel;
      const mass = behaelter.host || behaelter; // an der Wurzel selbst: an der Karte messen
      const z = document.createElement("div");
      z.className = "pebs-mk-zettel";
      z.setAttribute("role", "dialog");
      z.setAttribute("aria-label", "Werte");
      z.innerHTML = '<div class="pebs-mk-inhalt"></div><div class="pebs-mk-leiste">'
        + '<button type="button" class="pebs-mk-kopieren">Kopieren</button>'
        + '<button type="button" class="pebs-mk-zu" title="Schließen" aria-label="Schließen">✕</button></div>';
      const inhalt = z.firstElementChild;
      if (typeof inhaltWert === "string") inhalt.innerHTML = inhaltWert;
      else {
        inhalt.textContent = (inhaltWert && inhaltWert.text) || "";
        inhalt.classList.add("pebs-mk-text");
      }
      z.querySelector(".pebs-mk-kopieren").addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const k = ev.currentTarget;
        const ok = await PebsMarkieren.kopieren(inhalt.innerText.trim());
        k.textContent = ok ? "✓ Kopiert" : "✗ Nicht kopiert";
        clearTimeout(k._uhr);
        k._uhr = setTimeout(() => { k.textContent = "Kopieren"; }, 1800);
      });
      z.querySelector(".pebs-mk-zu").addEventListener("click", (ev) => {
        ev.stopPropagation();
        this.zettelZu();
      });
      if (getComputedStyle(mass).position === "static") mass.style.position = "relative";
      behaelter.appendChild(z);
      this.zettelEl = z;
      PebsMarkieren.offen.add(this);
      if (this.tippsBlatt) this.tippsBlatt.disabled = false;
      this._legen(z, mass, ereignis, el);
    }

    _legen(z, b, e, el) {
      const er = el && el.getBoundingClientRect ? el.getBoundingClientRect() : b.getBoundingClientRect();
      const x = e && e.clientX ? e.clientX : er.left + er.width / 2;
      const y = e && e.clientY ? e.clientY : er.top + er.height / 2;
      const br = b.getBoundingClientRect();
      const ox = br.left + b.clientLeft;
      const oy = br.top + b.clientTop;
      const zb = z.offsetWidth;
      const zh = z.offsetHeight;
      const bb = b.clientWidth;
      const bh = b.clientHeight;
      const links = Math.max(4, Math.min(x - ox - zb / 2, bb - zb - 4));
      let oben = y - oy + 16;
      if (oben + zh > bh - 4 && y - oy - zh - 16 >= 4) oben = y - oy - zh - 16;
      const st = getComputedStyle(b);
      const schneidet = st.overflowX !== "visible" || st.overflowY !== "visible";
      if (schneidet && (oben + zh > bh - 2 || oben < 2 || zb > bb - 8)) {
        // Karte zu klein und schneidet ab: über allem am Bildschirm festmachen
        z.style.position = "fixed";
        const fl = Math.max(4, Math.min(x - zb / 2, window.innerWidth - zb - 4));
        const fo = y + 16 + zh > window.innerHeight - 4 ? Math.max(4, y - zh - 16) : y + 16;
        z.style.left = `${fl}px`;
        z.style.top = `${fo}px`;
        const ist = z.getBoundingClientRect(); // ein Vorfahr mit transform verschiebt „fixed“ – ausgleichen
        z.style.left = `${2 * fl - ist.left}px`;
        z.style.top = `${2 * fo - ist.top}px`;
        return;
      }
      z.style.left = `${links}px`;
      z.style.top = `${oben}px`;
    }

    zettelZu(nachholen = true) {
      if (this.zettelEl) this.zettelEl.remove();
      this.zettelEl = null;
      PebsMarkieren.offen.delete(this);
      if (this.tippsBlatt) this.tippsBlatt.disabled = true;
      if (nachholen) PebsMarkieren.spaeter();
    }

    static async kopieren(text) {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (e) {
        /* weiter mit dem alten Weg */
      }
      const feld = document.createElement("textarea");
      feld.value = text;
      feld.setAttribute("readonly", "");
      feld.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
      document.body.appendChild(feld);
      feld.select();
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (e) {
        ok = false;
      }
      feld.remove();
      return ok;
    }

    static spaeter(ms = 150) {
      clearTimeout(PebsMarkieren.uhr);
      PebsMarkieren.uhr = setTimeout(() => [...PebsMarkieren.wartende].forEach((m) => m.nachholen()), ms);
    }

    static global() {
      if (PebsMarkieren.bereit || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
      PebsMarkieren.bereit = true;
      document.addEventListener("selectionchange", () => PebsMarkieren.spaeter());
      window.addEventListener("pointerdown", (e) => {
        PebsMarkieren.unten = true;
        const pfad = e.composedPath();
        [...PebsMarkieren.offen].forEach((m) => {
          if (!pfad.includes(m.zettelEl)) m.zettelZu();
        });
        // Tipp außerhalb einer wartenden Karte beendet deren Markierung – wo nichts markierbar ist, hebt der Browser
        // sie sonst nicht auf und die Karte bliebe angehalten
        if (!e.button) {
          [...PebsMarkieren.wartende].forEach((m) => {
            if (!pfad.includes(m.wurzel.host) && m.markiert()) {
              try {
                document.getSelection().removeAllRanges();
              } catch (e2) {
                /* nichts */
              }
            }
          });
        }
      }, true);
      const hoch = () => {
        PebsMarkieren.unten = false;
        PebsMarkieren.spaeter(300);
      };
      window.addEventListener("pointerup", hoch, true);
      window.addEventListener("pointercancel", hoch, true);
      window.addEventListener("keydown", (e) => {
        if (e.key === "Escape") [...PebsMarkieren.offen].forEach((m) => m.zettelZu());
      }, true);
    }
  }
  PebsMarkieren.wartende = new Set();
  PebsMarkieren.offen = new Set();
  PebsMarkieren.unten = false;
  PebsMarkieren.LEER = { halten: () => false, zeigen() {}, zettelZu() {}, markiert: () => false };
  PebsMarkieren.STEUERUNG = "button, a[href], input, select, textarea, label, option, [role=tab], [role=link], [role=menuitem], "
    + "[role=option], [role=checkbox], [role=switch], [role=slider], [contenteditable]:not([contenteditable=false]), ha-icon-button, "
    + "ha-button, mwc-button, ha-switch, ha-checkbox, ha-radio, ha-select, ha-textfield, ha-slider, ha-formfield";
  PebsMarkieren.AKTION = `${PebsMarkieren.STEUERUNG}, summary, [role=button], [data-aktion], [data-action], [data-a], [data-tab], [data-pick], [onclick]`;
  PebsMarkieren.NICHT_MARKIERBAR = "button, label, select, option, [role=tab], [role=switch], [role=checkbox], [draggable=true], "
    + "ha-icon, ha-svg-icon, ha-state-icon, ha-icon-button, ha-button, mwc-button, ha-switch, ha-checkbox, ha-radio, ha-slider, ha-select";
  // ------------------------------------------------------------------ Ende „Markieren und kopieren“

  // ------------------------------------------------------------------ Weitergeben (gleich in allen peBs-Karten)
  // Unter jeder Einschätzung und jedem Eintrag – Befunden, Hinweisen, Empfehlungen, Fristen, Buchungen, Antworten von
  // Claude … – stehen vier Knöpfe: „Kopieren“ legt Titel und Text in die Zwischenablage (auch ohne HTTPS). „Teilen“ schickt
  // sie an eine App: in der Android-App von Home Assistant über die Android-Auswahl „Teilen mit …“ (ein intent:-Link, den
  // die App an Android weiterreicht), im Browser mit HTTPS über die Teilen-Funktion des Systems, sonst wird kopiert.
  // „Als Aufgabe“ öffnet das Formular „Neue Aufgabe“ von peBs Familienaufgaben vorausgefüllt über der Seite (ohne
  // Familienaufgaben fehlt der Knopf). „Claude fragen“ schickt eine Frage samt Text des Eintrags an den peBs Assistenten
  // (Dienst frage); dieselbe Claude-Aufgabe, die dort die Dokumente auswertet, beantwortet sie. Frage, Stand und Antwort
  // stehen danach unter dem Eintrag (Websocket pebs_assistent/fragen) – die Antwort wieder mit Kopieren, Teilen, Als
  // Aufgabe. Unter der letzten Antwort steht „Antworten“: Das Feld öffnet sich genau dort, die Antwort geht mit
  // antwort_auf als weitere Frage zum selben Eintrag (Assistent ab 1.68.0). Mit erledigen = { domain, ziel, was } – nur
  // bei Einträgen, die sich abhaken lassen, z. B. offenen Hinweisen – darf Claude den Eintrag abhaken, wenn die Frage
  // sagt, dass er erledigt ist: Der Assistent ruft dann <domain>.eintrag_erledigt auf (ziel, auftrag, grund, antwort →
  // ok, text, ziele); das Ergebnis steht unter der Antwort, mit „Rückgängig“ (Dienst auftrag, aktion erledigt_zurueck).
  // Angelegte Aufgaben merkt sich peBs Familienaufgaben (ab 1.13.0, Feld „verweis“ = Schlüssel des Eintrags,
  // Dienst verweise): Unter dem Eintrag steht dann auf jedem Gerät „Als Aufgabe angelegt: …“ mit Link, erledigte mit
  // „erledigt“, gelöschte nicht mehr (bei älteren Fassungen nur auf dem Gerät, das sie angelegt hat).
  // Karte: PebsWeitergeben.knoepfe(this, { id, titel, text, quelle, tags, aufgabe, notiz, kopieren, betreff, frist,
  // geplant, fragen, dom }[, { klasse, kompakt }]) gibt die Leiste als HTML zurück – id = fester Schlüssel des Eintrags
  // (sonst der Titel), quelle = Name der Integration, aufgabe = Titel der Aufgabe (sonst titel), notiz = Notiz der Aufgabe
  // (sonst Titel, Text und Herkunft), kopieren = nur dieser Text beim Kopieren, frist bzw. geplant = Frist bzw. Termin der
  // Aufgabe (JJJJ-MM-TT; vergangene Daten bleiben leer), fragen: false = ohne „Claude fragen“ (z. B. wo die Karte eigene
  // Rückfragen hat), dom: true bzw. ein CSS-Selektor = den Text erst beim Tippen aus dem umgebenden Bereich lesen (was
  // dort zu sehen ist, ohne Knöpfe und Eingabefelder) – für Abschnitte, deren Text sich schwer zusammensetzen lässt.
  // Klicks und Eingaben fängt der Baustein selbst an this.shadowRoot ab, in der Erfassungsphase – so klappt ein
  // umgebender Klick-Bereich nichts auf oder zu. PebsWeitergeben.text(...teile) setzt Zeilen ohne leere Teile zusammen.
  class PebsWeitergeben {
    static knoepfe(karte, e, opt = {}) {
      if (!karte || !e || !(e.titel || e.text)) return "";
      const k = PebsWeitergeben.schluessel(e);
      PebsWeitergeben.ablegen(karte, k, e);
      PebsWeitergeben.binden(karte);
      if (!PebsWeitergeben.karten) PebsWeitergeben.karten = new Set();
      PebsWeitergeben.karten.add(karte);
      PebsWeitergeben.verweiseLaden(karte);
      const esc = PebsWeitergeben.esc;
      const knopf = (art, icon, text, hinweis) => `<button type="button" class="pebs-wg-knopf" data-pebs-wg="${art}" data-pebs-wg-k="${k}" title="${esc(hinweis)}"><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
      const fragen = PebsWeitergeben.fragenDa(karte, e);
      if (fragen) PebsWeitergeben.fragenLaden(karte, e.quelle);
      const klassen = ["pebs-wg", opt.klasse || "", opt.kompakt ? "pebs-wg-kompakt" : ""].filter(Boolean).join(" ");
      return `<div class="${esc(klassen)}" data-pebs-wg-leiste="${k}">`
        + knopf("kopieren", "mdi:content-copy", "Kopieren", "Text in die Zwischenablage kopieren")
        + knopf("teilen", "mdi:share-variant", "Teilen", "An eine App senden, z. B. WhatsApp oder E-Mail")
        + (PebsWeitergeben.aufgabenDa(karte) ? knopf("aufgabe", "mdi:clipboard-plus-outline", "Als Aufgabe", "Als Aufgabe in peBs Familienaufgaben anlegen – das Formular öffnet sich vorausgefüllt") : "")
        + (fragen ? knopf("fragen", "mdi:chat-question-outline", "Claude fragen", "Frage zu diesem Eintrag an Claude – die Antwort erscheint hier") : "")
        + `<div class="pebs-wg-unten" data-pebs-wg-unten="${k}">${PebsWeitergeben.untenHtml(karte, k, e)}</div></div>`;
    }

    // Zeilen zusammensetzen: leere Teile fallen weg, Listen werden aufgelöst
    static text(...teile) {
      return teile.flat(3).map((t) => (t === null || t === undefined || t === false ? "" : String(t).trim())).filter(Boolean).join("\n");
    }

    static schluessel(e) {
      const s = `${e.quelle || ""}|${e.id || e.titel || e.text || ""}`;
      let h = 0x811c9dc5;
      for (let i = 0; i < s.length; i += 1) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 0x01000193) >>> 0;
      }
      return `w${h.toString(36)}`;
    }

    static ablegen(karte, k, e) {
      if (!karte.__pebsWg) karte.__pebsWg = new Map();
      const m = karte.__pebsWg;
      m.delete(k);
      m.set(k, e);
      if (m.size > 800) [...m.keys()].slice(0, 400).forEach((alt) => m.delete(alt));
    }

    static binden(karte) {
      const w = karte.shadowRoot;
      if (!w || typeof w.addEventListener !== "function") return;
      if (!w.__pebsWgBlatt) {
        try {
          w.__pebsWgBlatt = new CSSStyleSheet();
          w.__pebsWgBlatt.replaceSync(PebsWeitergeben.STIL);
        } catch (x) {
          w.__pebsWgBlatt = "ohne"; // ältere Browser: ohne eigenen Stil
        }
      }
      // Setzt eine Karte ihre Stile später neu, den eigenen wieder dazunehmen
      if (w.__pebsWgBlatt !== "ohne" && Array.isArray(w.adoptedStyleSheets) && !w.adoptedStyleSheets.includes(w.__pebsWgBlatt)) {
        try {
          w.adoptedStyleSheets = [...w.adoptedStyleSheets, w.__pebsWgBlatt];
        } catch (x) {
          /* ohne eigenen Stil */
        }
      }
      if (w.__pebsWgAn) return;
      w.__pebsWgAn = true;
      w.addEventListener("click", (ev) => {
        const el = ev.target && ev.target.closest ? ev.target.closest("[data-pebs-wg]") : null;
        if (el) {
          ev.preventDefault();
          ev.stopPropagation();
          PebsWeitergeben.klick(karte, el);
        } else if (ev.target && ev.target.closest && ev.target.closest(".pebs-wg-form")) {
          ev.stopPropagation(); // Tipp ins Frage-Feld: nichts auf- oder zuklappen
        }
      }, true);
      // Eingaben im Frage-Feld merken (übersteht das Neuzeichnen der Karte) und nicht an die Karte weitergeben
      const eingabe = (ev) => {
        const el = ev.target;
        if (!el || !el.dataset || !el.dataset.pebsWgFeld) return;
        ev.stopPropagation();
        const f = karte.__pebsWgFrage;
        if (f) f[el.dataset.pebsWgFeld] = el.value;
        PebsWeitergeben.schreibmarke(karte, el);
      };
      w.addEventListener("input", eingabe, true);
      w.addEventListener("change", eingabe, true);
      w.addEventListener("keydown", (ev) => {
        if (ev.target && ev.target.dataset && ev.target.dataset.pebsWgFeld) ev.stopPropagation();
      }, true);
      ["focusin", "keyup", "pointerup"].forEach((art) => w.addEventListener(art, (ev) => PebsWeitergeben.schreibmarke(karte, ev.target), true));
      // Verlässt man das Frage-Feld selbst (es ist danach noch da), bleibt es beim Neuzeichnen unausgewählt
      w.addEventListener("focusout", (ev) => {
        const el = ev.target;
        if (!el || !el.dataset || el.dataset.pebsWgFeld !== "text") return;
        setTimeout(() => {
          const f = karte.__pebsWgFrage;
          if (f && el.isConnected && w.activeElement !== el) f.tippt = 0;
        }, 0);
      }, true);
      // Zeichnet die Karte neu, während im Frage-Feld getippt wird: Feld wieder auswählen, Schreibmarke an dieselbe Stelle
      if (!w.__pebsWgBeobachter && typeof MutationObserver === "function") {
        w.__pebsWgBeobachter = new MutationObserver(() => {
          const f = karte.__pebsWgFrage;
          if (!f || !f.tippt || Date.now() - f.tippt > 300000) return;
          const feld = w.querySelector(`[data-pebs-wg-unten="${f.k}"] textarea`);
          if (!feld || w.activeElement === feld || (w.activeElement && w.activeElement !== feld)) return;
          const pos = Math.min(typeof f.pos === "number" ? f.pos : feld.value.length, feld.value.length);
          try {
            feld.focus({ preventScroll: true }); // löst „focusin“ aus und würde die Stelle überschreiben – daher vorher gemerkt
            feld.setSelectionRange(pos, pos);
            f.pos = pos;
          } catch (x) {
            /* Feld nicht auswählbar */
          }
        });
        w.__pebsWgBeobachter.observe(w, { childList: true, subtree: true });
      }
    }

    // Merkt, dass im Frage-Feld getippt wird, und wo die Schreibmarke steht
    static schreibmarke(karte, el) {
      if (!el || !el.dataset || el.dataset.pebsWgFeld !== "text") return;
      const f = karte.__pebsWgFrage;
      if (!f) return;
      f.tippt = Date.now();
      if (typeof el.selectionStart === "number") f.pos = el.selectionStart;
    }

    static async klick(karte, el) {
      const art = el.dataset.pebsWg;
      if (art === "oeffnen") {
        PebsWeitergeben.navigieren(el.getAttribute("href"));
        return;
      }
      if (el.disabled) return;
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      if (art === "frage-weg") {
        await PebsWeitergeben.frageWeg(karte, el);
        return;
      }
      if (art === "erledigt-zurueck") {
        await PebsWeitergeben.erledigtZurueck(karte, el);
        return;
      }
      if (!e) return;
      if (e.dom) {
        e.text = PebsWeitergeben.bereichText(el, e);
        if (e.text.startsWith(`${e.titel}\n`)) e.text = e.text.slice(e.titel.length + 1);
      }
      if (art === "kopieren") {
        const ok = await PebsWeitergeben.kopieren(PebsWeitergeben.kopierText(e));
        PebsWeitergeben.meldung(karte, el, ok ? "Kopiert" : "Kopieren ging nicht", ok);
      } else if (art === "teilen") {
        await PebsWeitergeben.teilen(karte, el, e);
      } else if (art === "aufgabe") {
        await PebsWeitergeben.alsAufgabe(karte, el, e, k);
      } else if (art === "fragen") {
        PebsWeitergeben.fragenFormular(karte, k);
      } else if (art === "antworten") {
        PebsWeitergeben.fragenFormular(karte, k, el.dataset.pebsWgQ || "");
      } else if (art === "fragen-zu") {
        karte.__pebsWgFrage = null;
        PebsWeitergeben.aktualisieren(karte, k);
      } else if (art === "senden") {
        await PebsWeitergeben.fragenSenden(karte, el, e, k);
      }
    }

    // Sichtbarer Text des Bereichs um die Leiste (ohne Knöpfe, Felder, Symbole und Erklärungen)
    static bereichText(el, e) {
      const leiste = el && el.closest ? el.closest("[data-pebs-wg-leiste]") : null;
      if (!leiste) return e.text || "";
      const wurzel = (typeof e.dom === "string" && leiste.closest(e.dom)) || leiste.parentElement;
      return PebsWeitergeben.domText(wurzel);
    }

    static domText(wurzel) {
      if (!wurzel) return "";
      const BLOCK = /^(DIV|P|LI|TR|H[1-6]|SECTION|TABLE|THEAD|TBODY|UL|OL|DL|DT|DD|DETAILS|SUMMARY|FIGURE|ARTICLE|HEADER|FOOTER|BLOCKQUOTE|PRE|HA-CARD)$/;
      const WEG = /^(BUTTON|SELECT|OPTION|INPUT|TEXTAREA|SCRIPT|STYLE|SVG|HA-ICON|DATALIST|TEMPLATE|CANVAS|IMG)$/;
      // Anzeigeart laut Stil: Ausgeblendetes fällt weg; Kästchen in der Zeile (Chips, Marken) bekommen Abstand
      const anzeige = (n) => {
        try {
          return typeof getComputedStyle === "function" && n.isConnected ? getComputedStyle(n).display || "" : "";
        } catch (_) {
          return "";
        }
      };
      let aus = "";
      const gehe = (n) => {
        if (n.nodeType === 3) {
          aus += n.nodeValue.replace(/\s+/g, " ");
          return;
        }
        if (n.nodeType !== 1) return;
        const t = String(n.tagName).toUpperCase();
        const kl = n.classList;
        if (WEG.test(t) || (kl && (kl.contains("pebs-wg") || kl.contains("pebs-hilfe") || kl.contains("pebs-mk-zettel")))) return;
        if (t === "BR") {
          aus += "\n";
          return;
        }
        const d = n === wurzel ? "" : anzeige(n);
        if (d === "none") return;
        const block = BLOCK.test(t);
        const kaestchen = !block && d !== "" && d !== "inline" && d !== "contents" && !/^table-/.test(d);
        if (block) aus += "\n";
        else if (kaestchen) aus += " ";
        if (t === "DETAILS" && !n.open) {
          const kopf = [...n.children].find((c) => String(c.tagName).toUpperCase() === "SUMMARY");
          if (kopf) gehe(kopf);
          aus += "\n";
          return;
        }
        n.childNodes.forEach(gehe);
        if (t === "TH") aus += ": ";
        else if (t === "TD") aus += "  ";
        if (block) aus += "\n";
        else if (kaestchen) aus += " ";
      };
      gehe(wurzel);
      return aus.split("\n").map((z) => z.replace(/[ \t]+/g, " ").trim()).filter(Boolean).join("\n");
    }

    static kopierText(e) {
      if (e.kopieren !== undefined && e.kopieren !== null) return String(e.kopieren);
      return [e.titel, e.text].map((x) => String(x || "").trim()).filter(Boolean).join("\n\n");
    }

    static teilText(e) {
      const teile = [e.titel, e.text].map((x) => String(x || "").trim()).filter(Boolean);
      if (e.quelle) teile.push(`– aus ${e.quelle} (Home Assistant)`);
      return teile.join("\n\n");
    }

    static kuerzen(t, n) {
      const x = String(t || "").trim();
      return x.length <= n ? x : `${x.slice(0, n - 1).trimEnd()}…`;
    }

    // Zwischenablage – ohne HTTPS (lokale Adresse, VPN) gibt es navigator.clipboard nicht, dann über ein Textfeld
    static async kopieren(text) {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (x) {
        /* weiter mit dem alten Weg */
      }
      const feld = document.createElement("textarea");
      feld.value = text;
      feld.setAttribute("readonly", "");
      feld.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
      document.body.appendChild(feld);
      feld.select();
      try {
        feld.setSelectionRange(0, text.length);
      } catch (x) {
        /* nicht überall nötig */
      }
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (x) {
        ok = false;
      }
      feld.remove();
      return ok;
    }

    // Android-App von Home Assistant (WebView mit der Schnittstelle „externalApp“)
    static androidApp() {
      const ua = (typeof navigator !== "undefined" && navigator.userAgent) || "";
      return !!window.externalApp || (/Android/i.test(ua) && /Home ?Assistant\//i.test(ua));
    }

    // Die WebView der Android-App kennt navigator.share nicht – dort öffnet ein intent:-Link die Auswahl „Teilen mit …“
    static async teilen(karte, el, e) {
      const titel = e.betreff || e.titel || "";
      const text = PebsWeitergeben.teilText(e);
      if (PebsWeitergeben.androidApp()) {
        const k = encodeURIComponent;
        window.location.href = `intent:#Intent;action=android.intent.action.SEND;type=text/plain;S.android.intent.extra.SUBJECT=${k(titel)};S.android.intent.extra.TEXT=${k(text)};end`;
        return;
      }
      if (navigator.share) {
        try {
          await navigator.share({ title: titel, text });
          return;
        } catch (err) {
          if (err && err.name === "AbortError") return; // Auswahl geschlossen
        }
      }
      const ok = await PebsWeitergeben.kopieren(text);
      PebsWeitergeben.meldung(karte, el, ok ? "Kopiert – in der App einfügen" : "Teilen geht hier nicht", ok);
    }

    static aufgabenDa(karte) {
      const h = karte && karte._hass;
      return !!((h && h.services && h.services.familienaufgaben)
        || (typeof customElements !== "undefined" && customElements.get(PebsWeitergeben.FA_KARTE)));
    }

    // Sprunglink zur Aufgabe auf der Seite mit der Karte von peBs Familienaufgaben (Option „Link“ der Integration)
    static faLink(hass, id) {
      const st = (hass && hass.states) || {};
      let s = st["sensor.familienaufgaben"];
      if (!s) {
        const n = Object.keys(st).find((x) => x.startsWith("sensor.familienaufgaben") && "in_planung" in ((st[x] && st[x].attributes) || {}));
        s = n ? st[n] : null;
      }
      const basis = (s && s.attributes && s.attributes.link) || "/familienaufgaben";
      return `${basis}${basis.includes("?") ? "&" : "?"}aufgabe=${encodeURIComponent(id)}`;
    }

    // Formular von peBs Familienaufgaben vorausgefüllt über dieser Seite (ab Familienaufgaben 1.10.0); ältere Fassungen
    // legen nach Rückfrage direkt an. Abbrechen, Schließen oder die Zurück-Taste legen nichts an.
    static async alsAufgabe(karte, el, e, k) {
      const hass = karte._hass;
      const vorlage = {
        titel: PebsWeitergeben.kuerzen(String(e.aufgabe || e.titel || e.text || "").replace(/\s+/g, " "), 120),
        notiz: PebsWeitergeben.kuerzen(e.notiz || PebsWeitergeben.teilText(e), 5000),
        tags: Array.isArray(e.tags) ? e.tags : e.tags ? [e.tags] : [],
        quelle: e.quelle || "",
        verweis: k,
      };
      const tag = (x) => (/^\d{4}-\d{2}-\d{2}$/.test(String(x || "")) ? String(x) : "");
      if (tag(e.frist)) vorlage.frist = tag(e.frist);
      if (tag(e.geplant)) vorlage.geplant = tag(e.geplant);
      const K = typeof customElements !== "undefined" ? customElements.get(PebsWeitergeben.FA_KARTE) : null;
      let r = null;
      el.disabled = true;
      try {
        if (K && typeof K.neueAufgabe === "function") {
          r = await K.neueAufgabe(hass, vorlage); // null = abgebrochen
        } else if (hass && hass.services && hass.services.familienaufgaben && hass.services.familienaufgaben.speichern) {
          // eslint-disable-next-line no-alert
          if (!confirm(`Aufgabe „${vorlage.titel}“ in peBs Familienaufgaben anlegen?`)) return;
          const aufgabe = { titel: vorlage.titel, notiz: vorlage.notiz, tags: vorlage.tags, verweis: k };
          if (vorlage.frist && vorlage.frist >= PebsWeitergeben.heute()) aufgabe.frist = vorlage.frist;
          if (vorlage.geplant && vorlage.geplant >= PebsWeitergeben.heute()) aufgabe.geplant = vorlage.geplant;
          const w = await hass.callWS({ type: "call_service", domain: "familienaufgaben", service: "speichern", service_data: { aufgabe }, return_response: true });
          const a = (w && w.response) || {};
          if (!a.ok || !a.aufgabe) throw new Error(a.fehler || "Speichern ging nicht.");
          r = { id: a.aufgabe.id, titel: a.aufgabe.titel };
          PebsWeitergeben.meldung(karte, el, "Aufgabe angelegt", true);
        } else {
          PebsWeitergeben.meldung(karte, el, "peBs Familienaufgaben fehlt", false);
        }
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
      if (r && r.id) {
        const mitVerweis = !!(hass && hass.services && hass.services.familienaufgaben && hass.services.familienaufgaben.verweise);
        PebsWeitergeben.merken(k, { id: r.id, titel: r.titel || vorlage.titel, link: r.link || PebsWeitergeben.faLink(hass, r.id), verweis: mitVerweis });
        PebsWeitergeben.aktualisieren(karte, k);
        PebsWeitergeben.verweiseLaden(karte, true);
      }
    }

    static heute() {
      const d = new Date();
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    // Angelegte Aufgaben aus peBs Familienaufgaben (ab 1.13.0): Verweis → { id, titel, status, link } – für alle Karten
    // der Seite zusammen, höchstens einmal je Minute (sofort = nach dem Anlegen); ohne den Dienst bleibt es beim Gerät
    static async verweiseLaden(karte, sofort = false) {
      const hass = karte && karte._hass;
      if (!hass || !hass.services || !hass.services.familienaufgaben || !hass.services.familienaufgaben.verweise) return;
      if (typeof hass.callWS !== "function") return;
      const s = PebsWeitergeben.server || (PebsWeitergeben.server = { zeit: 0, laeuft: null, liste: null });
      if (s.laeuft) {
        if (!sofort) return;
        await s.laeuft;
      }
      if (!sofort && Date.now() - s.zeit < 60000) return;
      const start = Date.now();
      s.zeit = start;
      s.laeuft = (async () => {
        try {
          const w = await hass.callWS({ type: "call_service", domain: "familienaufgaben", service: "verweise", service_data: {}, return_response: true });
          const v = w && w.response && w.response.verweise;
          if (v && typeof v === "object") {
            s.liste = v;
            s.stand = start;
          }
        } catch (x) {
          /* ohne Liste: nur, was dieses Gerät sich gemerkt hat */
        }
      })();
      await s.laeuft;
      s.laeuft = null;
      for (const kk of [...(PebsWeitergeben.karten || [])]) {
        if (!kk.isConnected) PebsWeitergeben.karten.delete(kk);
        else if (kk.shadowRoot && typeof kk.shadowRoot.querySelectorAll === "function") {
          kk.shadowRoot.querySelectorAll("[data-pebs-wg-unten]").forEach((u) => PebsWeitergeben.angelegtZeigen(kk, u.dataset.pebsWgUnten));
        }
      }
    }

    // Aufgabe zu einem Eintrag: aus peBs Familienaufgaben (jedes Gerät), sonst was sich dieses Gerät gemerkt hat
    static angelegt(k) {
      const liste = PebsWeitergeben.server && PebsWeitergeben.server.liste;
      const a = liste && liste[k];
      if (a && a.id) return { id: a.id, titel: a.titel, link: a.link, erledigt: a.status === "erledigt" };
      const g = PebsWeitergeben.gemerkt()[k] || null;
      // mit Verweis angelegt, laut der Liste (geholt nach dem Anlegen) aber nicht mehr da: inzwischen gelöscht
      if (g && (g.verweis || g.server) && liste && (PebsWeitergeben.server.stand || 0) > (g.zeit || 0)) return null;
      return g;
    }

    static angelegtHtml(k) {
      const a = PebsWeitergeben.angelegt(k);
      if (!a || !a.link) return "";
      const esc = PebsWeitergeben.esc;
      return `<span class="pebs-wg-angelegt"><ha-icon icon="mdi:clipboard-check-outline"></ha-icon><span>Als Aufgabe angelegt: <a href="${esc(a.link)}" data-pebs-wg="oeffnen" title="In peBs Familienaufgaben öffnen">${esc(a.titel || "öffnen")}</a>${a.erledigt ? " · erledigt" : ""}</span></span>`;
    }

    // Nur den Hinweis „Als Aufgabe angelegt“ unter einer Leiste erneuern (das Frage-Feld bleibt, wie es ist)
    static angelegtZeigen(karte, k) {
      const w = karte.shadowRoot;
      if (!w || typeof w.querySelectorAll !== "function") return;
      const neu = PebsWeitergeben.angelegtHtml(k);
      w.querySelectorAll(`[data-pebs-wg-unten="${k}"]`).forEach((u) => {
        const alt = u.querySelector(".pebs-wg-angelegt");
        if ((alt ? alt.outerHTML : "") === neu) return;
        if (alt) alt.remove();
        if (neu) u.insertAdjacentHTML("afterbegin", neu);
      });
    }

    // Angelegte Aufgaben je Eintrag auf diesem Gerät (Browser bzw. App) – peBs Familienaufgaben gleicht den Speicher ab,
    // daher nach 20 Sekunden neu lesen
    static gemerkt() {
      if (!PebsWeitergeben.liste || Date.now() - (PebsWeitergeben.listeZeit || 0) > 20000) {
        PebsWeitergeben.listeZeit = Date.now();
        let d = {};
        try {
          d = JSON.parse(window.localStorage.getItem(PebsWeitergeben.SPEICHER) || "{}") || {};
        } catch (x) {
          d = {};
        }
        PebsWeitergeben.liste = d && typeof d === "object" ? d : {};
      }
      return PebsWeitergeben.liste;
    }

    static merken(k, a) {
      PebsWeitergeben.liste = null; // andere Karten haben vielleicht inzwischen etwas gemerkt
      const d = PebsWeitergeben.gemerkt();
      d[k] = { ...a, zeit: Date.now() };
      const alle = Object.entries(d);
      if (alle.length > 300) alle.sort((x, y) => (x[1].zeit || 0) - (y[1].zeit || 0)).slice(0, alle.length - 300).forEach(([n]) => delete d[n]);
      try {
        window.localStorage.setItem(PebsWeitergeben.SPEICHER, JSON.stringify(d));
      } catch (x) {
        /* ohne Speicher nur bis zum Neuladen */
      }
    }

    // Unter den Knöpfen: angelegte Aufgabe, Hinweis nach dem Senden, Frage-Feld, Fragen mit Antworten
    static untenHtml(karte, k, e) {
      const esc = PebsWeitergeben.esc;
      let html = PebsWeitergeben.angelegtHtml(k);
      if (!e || e.fragen === false) return html;
      const h = PebsWeitergeben.hinweise.get(k);
      if (h && Date.now() - h.zeit < 120000) html += `<div class="pebs-wg-klein">${esc(h.text)}</div>`;
      const f = karte.__pebsWgFrage;
      if (f && f.k === k && !f.auf) html += PebsWeitergeben.formularHtml(f, k, e); // „Antworten“: unter der Antwort
      return html + PebsWeitergeben.fragenHtml(karte, k, e);
    }

    // Nach einer Änderung nur die Teile unter den Knöpfen neu zeichnen (die Karte selbst bleibt, wie sie ist)
    static aktualisieren(karte, k) {
      const w = karte.shadowRoot;
      if (!w || typeof w.querySelectorAll !== "function") return;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      w.querySelectorAll(`[data-pebs-wg-unten="${k}"]`).forEach((u) => {
        u.innerHTML = PebsWeitergeben.untenHtml(karte, k, e);
      });
    }

    // ---- Claude fragen (über den peBs Assistenten)

    static fragenDa(karte, e) {
      if (!e || e.fragen === false || !e.quelle) return false;
      const h = karte && karte._hass;
      if (!(h && h.services && h.services.pebs_assistent && h.services.pebs_assistent.frage)) return false;
      const c = PebsWeitergeben.fragenCache.get(e.quelle);
      return !(c && c.darf === false);
    }

    static fragenLaden(karte, herkunft, jetzt = false) {
      const hass = karte && karte._hass;
      if (!hass || typeof hass.callWS !== "function") return Promise.resolve();
      let c = PebsWeitergeben.fragenCache.get(herkunft);
      if (!c) {
        c = { zeit: 0, liste: [], darf: true, laedt: null, karten: new Set() };
        PebsWeitergeben.fragenCache.set(herkunft, c);
      }
      c.karten.add(karte);
      if (c.laedt) return c.laedt;
      if (!jetzt && Date.now() - c.zeit < 120000) return Promise.resolve();
      c.laedt = hass.callWS({ type: "pebs_assistent/fragen", herkunft }).then((r) => {
        c.liste = (r && r.fragen) || [];
        c.sofort = !!(r && r.sofort);
        c.naechster = (r && r.naechster_lauf) || "";
        c.darf = true;
      }).catch((err) => {
        if (err && (err.code === "unauthorized" || /unauthori/i.test(String(err.message || err.code || "")))) c.darf = false;
      }).finally(() => {
        c.zeit = Date.now();
        c.laedt = null;
        [...c.karten].forEach((kt) => {
          if (kt.isConnected === false) {
            c.karten.delete(kt);
            return;
          }
          (kt.__pebsWg ? [...kt.__pebsWg.entries()] : []).forEach(([k, e]) => {
            if (e.quelle === herkunft) PebsWeitergeben.aktualisieren(kt, k);
          });
        });
        // Offene Fragen: in einer Minute wieder nachsehen
        clearTimeout(c.uhr);
        if (c.karten.size && c.liste.some((f) => (f.auftraege || []).some((x) => PebsWeitergeben.OFFEN.includes(x.status)))) {
          c.uhr = setTimeout(() => {
            const kt = [...c.karten].find((x) => x.isConnected !== false);
            if (kt) PebsWeitergeben.fragenLaden(kt, herkunft, true);
          }, 60000);
        }
      });
      return c.laedt;
    }

    // auf = Kennung der Antwort von Claude, auf die man antwortet („Antworten“) – das Feld steht dann unter ihr
    static fragenFormular(karte, k, auf = "") {
      const alt = karte.__pebsWgFrage;
      karte.__pebsWgFrage = alt && alt.k === k && (alt.auf || "") === auf ? null : { k, text: "", wann: "sofort", auf };
      if (alt && alt.k !== k) PebsWeitergeben.aktualisieren(karte, alt.k);
      PebsWeitergeben.aktualisieren(karte, k);
      if (karte.__pebsWgFrage) {
        const feld = karte.shadowRoot && karte.shadowRoot.querySelector(`[data-pebs-wg-unten="${k}"] textarea`);
        if (feld) feld.focus();
      }
    }

    static formularHtml(f, k, e) {
      const esc = PebsWeitergeben.esc;
      const c = PebsWeitergeben.fragenCache.get(e.quelle) || {};
      const optionen = [["sofort", c.sofort === false ? "Sofort (ohne Token: beim nächsten Lauf)" : "Sofort"], ["stunden:1", "In 1 Stunde"],
        ["stunden:3", "In 3 Stunden"], ["morgen", "Morgen früh"], ["lauf", "Mit dem nächsten Lauf"]];
      const platz = f.auf ? "Deine Antwort – z. B. „Passt so, ist für mich in Ordnung“"
        : "Frage an Claude zu diesem Eintrag – z. B. „Was ist das?“ oder „Was soll ich tun?“";
      const abhaken = e.erledigen ? " Schreibst du, dass die Sache für dich erledigt oder in Ordnung ist, hakt Claude den Eintrag selbst ab – mit „Rückgängig“ darunter." : "";
      return `<div class="pebs-wg-form${f.auf ? " pebs-wg-antwort" : ""}"><textarea data-pebs-wg-feld="text" rows="2" placeholder="${esc(platz)}">${esc(f.text || "")}</textarea>`
        + `<div class="pebs-wg-zeile"><select data-pebs-wg-feld="wann">${optionen.map(([w, t]) => `<option value="${w}"${w === f.wann ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`
        + `<button type="button" class="pebs-wg-knopf" data-pebs-wg="senden" data-pebs-wg-k="${k}"><ha-icon icon="mdi:send"></ha-icon><span>Senden</span></button>`
        + `<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="fragen-zu" data-pebs-wg-k="${k}"><span>Abbrechen</span></button></div>`
        + `<div class="pebs-wg-klein">${f.auf ? "Claude sieht dazu seine Antwort darüber und den Text dieses Eintrags." : "Claude bekommt dazu den Text dieses Eintrags (wie bei „Kopieren“) und kann in peBs Kontoauszüge und Paperless nachsehen – nur lesend."}${abhaken} Beantwortet wird über die Claude-Aufgabe des peBs Assistenten.</div></div>`;
    }

    static async fragenSenden(karte, el, e, k) {
      const f = karte.__pebsWgFrage || {};
      const feld = karte.shadowRoot && karte.shadowRoot.querySelector(`[data-pebs-wg-unten="${k}"] textarea`);
      const text = String((feld && feld.value) || f.text || "").trim();
      if (!text) {
        PebsWeitergeben.meldung(karte, el, "Bitte eine Frage eingeben", false);
        return;
      }
      const [wann, stunden] = String(f.wann || "sofort").split(":");
      if (e.dom) e.text = PebsWeitergeben.bereichText(el, e);
      el.disabled = true;
      try {
        const r = await karte._hass.callWS({
          type: "call_service", domain: "pebs_assistent", service: "frage", return_response: true,
          service_data: {
            herkunft: e.quelle, schluessel: k, titel: PebsWeitergeben.kuerzen(e.titel || "", 160),
            kontext: PebsWeitergeben.kuerzen([e.titel, e.text].filter(Boolean).join("\n\n"), 4000), text, wann,
            ...(stunden ? { stunden: Number(stunden) } : {}), pfad: `${window.location.pathname}${window.location.search}`.slice(0, 300),
            ...(f.auf ? { antwort_auf: f.auf } : {}), ...(e.erledigen ? { erledigen: e.erledigen } : {}),
            ...(PebsWeitergeben.reiterVon(karte) ? { reiter: PebsWeitergeben.reiterVon(karte) } : {}),
          },
        });
        const a = (r && r.response) || {};
        if (!a.ok) throw new Error(a.fehler || "Senden ging nicht.");
        karte.__pebsWgFrage = null;
        PebsWeitergeben.hinweise.set(k, { text: a.hinweis || "Gesendet.", zeit: Date.now() });
        PebsWeitergeben.aktualisieren(karte, k);
        await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
    }

    // ---- Fragen an Claude zählen (orange Zahl am Eintrag, am Bereich und am Reiter)

    static reiterVon(karte) {
      try {
        const r = karte && typeof karte.pebsReiter === "function" ? karte.pebsReiter() : "";
        const t = String(r || "").trim();
        return /^[^\s<>"'`\\/?#&]{1,40}$/.test(t) ? t : "";
      } catch (x) {
        return "";
      }
    }

    static claudeWerte(karte) {
      const h = karte && karte._hass;
      const st = h && h.states && h.states[PebsWeitergeben.CLAUDE_SENSOR];
      return (st && st.attributes) || {};
    }

    static claudeOffen(karte, ...eintraege) {
      const s = PebsWeitergeben.claudeWerte(karte).claude_schluessel;
      if (!s || typeof s !== "object") return 0;
      return eintraege.flat(4).filter(Boolean).reduce((n, e) => {
        const k = typeof e === "string" ? e : PebsWeitergeben.schluessel(e);
        return n + (Number(s[k]) || 0);
      }, 0);
    }

    static claudeAnzahl(karte, quelle, ...ids) {
      return PebsWeitergeben.claudeOffen(karte, ids.flat(4).filter((id) => id !== undefined && id !== null && id !== "").map((id) => ({ id: String(id), quelle })));
    }

    static claudeJeReiter(karte, quelle, reiter = [], rest = reiter[0]) {
      const r = PebsWeitergeben.claudeWerte(karte).claude_reiter;
      const q = r && typeof r === "object" && r[quelle] && typeof r[quelle] === "object" ? r[quelle] : {};
      const aus = {};
      reiter.forEach((x) => { aus[x] = 0; });
      Object.entries(q).forEach(([x, n]) => {
        const ziel = Object.prototype.hasOwnProperty.call(aus, x) ? x : rest;
        if (ziel !== undefined) aus[ziel] = (aus[ziel] || 0) + (Number(n) || 0);
      });
      return aus;
    }

    static claudeReiter(karte, quelle, reiter) {
      const r = PebsWeitergeben.claudeWerte(karte).claude_reiter;
      const q = r && typeof r === "object" ? r[quelle] : null;
      if (!q || typeof q !== "object") return 0;
      if (reiter === undefined || reiter === null) return Object.values(q).reduce((n, x) => n + (Number(x) || 0), 0);
      return Number(q[String(reiter)]) || 0;
    }

    static claudeZahl(karte, n, opt = {}) {
      const z = Number(n) || 0;
      if (z <= 0) return "";
      if (karte) PebsWeitergeben.binden(karte);
      const titel = opt.titel || `${z === 1 ? "1 Frage" : `${z} Fragen`} an Claude – offen oder die Antwort noch nicht gesehen`;
      return `<span class="pebs-claude-zahl" title="${PebsWeitergeben.esc(titel)}"><ha-icon icon="mdi:chat-question-outline"></ha-icon>${z > 99 ? "99+" : z}</span>`;
    }

    static claudeNeu(karte, hass) {
      const st = hass && hass.states && hass.states[PebsWeitergeben.CLAUDE_SENSOR];
      if (!karte || karte.__pebsClaudeObj === st) return false;
      karte.__pebsClaudeObj = st;
      const a = (st && st.attributes) || {};
      const stand = JSON.stringify([a.claude_schluessel || null, a.claude_reiter || null]);
      const erst = karte.__pebsClaudeStand === undefined;
      if (karte.__pebsClaudeStand === stand) return false;
      karte.__pebsClaudeStand = stand;
      return !erst;
    }

    static zeitText(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      const heute = new Date();
      const uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
      if (d.toDateString() === heute.toDateString()) return `heute ${uhr}`;
      const morgen = new Date(heute.getTime() + 86400000);
      if (d.toDateString() === morgen.toDateString()) return `morgen ${uhr}`;
      return `${d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} ${uhr}`;
    }

    static fragenHtml(karte, k, e) {
      const c = PebsWeitergeben.fragenCache.get(e.quelle);
      const f = c && (c.liste || []).find((x) => x.schluessel === k);
      if (!f || !(f.auftraege || []).length) return "";
      const esc = PebsWeitergeben.esc;
      const zt = PebsWeitergeben.zeitText;
      const lauf = `beim nächsten Lauf${c.naechster ? ` (${zt(c.naechster)})` : ""}`;
      const liste = f.auftraege.slice(-5);
      const offenesFeld = karte.__pebsWgFrage && karte.__pebsWgFrage.k === k ? karte.__pebsWgFrage : null;
      return liste.map((x, i) => {
        const stand = {
          geplant: `geplant für ${zt(x.faellig)}`,
          faellig: x.wann === "lauf" || !c.sofort ? `kommt ${lauf} dran` : "Claude wird gestartet …",
          laeuft: `Claude arbeitet daran${x.gestartet ? ` (seit ${zt(x.gestartet)})` : ""}`,
          beantwortet: `beantwortet ${zt(x.beantwortet)}`,
          abgebrochen: "abgebrochen",
          fehler: x.fehler || "nicht beantwortet",
        }[x.status] || x.status;
        const neu = x.status === "beantwortet" && (!x.gelesen || PebsWeitergeben.neuGezeigt.has(x.id));
        if (x.status === "beantwortet" && !x.gelesen && !PebsWeitergeben.neuGezeigt.has(x.id)) {
          PebsWeitergeben.neuGezeigt.add(x.id);
          karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", service_data: { aktion: "gelesen", auftrag: x.id } }).catch(() => {});
        }
        const offen = PebsWeitergeben.OFFEN.includes(x.status);
        let html = `<div class="pebs-wg-auftrag${neu ? " pebs-wg-neu" : ""}"><div class="pebs-wg-q"><ha-icon icon="mdi:account-question-outline"></ha-icon><div><div class="pebs-wg-text">${esc(x.text)}</div><div class="pebs-wg-klein">${esc(stand)}${neu ? " · <b>neu</b>" : ""}</div></div></div>`;
        if (x.antwort) {
          const quellen = (x.quellen || []).map((q) => q.titel || (q.paperless_id ? `Paperless #${q.paperless_id}` : "")).filter(Boolean);
          const wg = PebsWeitergeben.knoepfe(karte, {
            id: `antwort:${x.id}`, titel: `Antwort von Claude: ${e.titel || ""}`, fragen: false, quelle: e.quelle, tags: e.tags,
            aufgabe: `${e.titel || ""}: ${String(x.text || "").split("\n")[0]}`, kopieren: x.antwort,
            text: [`Frage (${zt(x.erstellt)}):\n${x.text}`, `Antwort von Claude (${zt(x.beantwortet)}):\n${x.antwort}`, x.erledigt && x.erledigt.ok && !x.erledigt.zurueck ? `Von Claude abgehakt: ${x.erledigt.text}` : "", quellen.length ? `Quellen:\n${quellen.map((q) => `• ${q}`).join("\n")}` : "", `Zum Eintrag:\n${e.text || ""}`].filter(Boolean).join("\n\n"),
          }, { kompakt: true });
          html += `<div class="pebs-wg-a"><ha-icon icon="mdi:robot-outline"></ha-icon><div><div class="pebs-wg-text">${esc(x.antwort)}</div>${quellen.length ? `<div class="pebs-wg-klein">Quellen: ${esc(quellen.join(" · "))}</div>` : ""}${PebsWeitergeben.erledigtHtml(k, x)}${wg}</div></div>`;
        }
        // „Antworten“ nur unter der letzten Antwort – das Feld öffnet sich direkt darunter
        const antworten = i === liste.length - 1 && x.status === "beantwortet" ? `<button type="button" class="pebs-wg-knopf" data-pebs-wg="antworten" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" title="Claude auf diese Antwort antworten – direkt hier"><ha-icon icon="mdi:reply-outline"></ha-icon><span>Antworten</span></button>` : "";
        html += `<div class="pebs-wg-zeile">${antworten}<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="frage-weg" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" data-pebs-wg-aktion="${offen ? "abbrechen" : "entfernen"}"><span>${offen ? "Abbrechen" : "Entfernen"}</span></button></div>`;
        if (offenesFeld && offenesFeld.auf === x.id) html += PebsWeitergeben.formularHtml(offenesFeld, k, e);
        return `${html}</div>`;
      }).join("");
    }

    static async frageWeg(karte, el) {
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      el.disabled = true;
      try {
        await karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", return_response: true, service_data: { aktion: el.dataset.pebsWgAktion, auftrag: el.dataset.pebsWgQ } });
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      }
      if (e) await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
    }

    // Ab Assistent 1.68.0: Claude hat den Eintrag abgehakt (bzw. es ging nicht, bzw. es ist zurückgenommen)
    static erledigtHtml(k, x) {
      const r = x && x.erledigt;
      if (!r || !r.text) return "";
      const esc = PebsWeitergeben.esc;
      const zt = PebsWeitergeben.zeitText;
      if (r.zurueck) return `<div class="pebs-wg-erl pebs-wg-erl-zurueck"><ha-icon icon="mdi:undo-variant"></ha-icon><span>${esc(r.zurueck_text || "Abhaken zurückgenommen")} · ${esc(zt(r.zurueck))}</span></div>`;
      if (!r.ok) return `<div class="pebs-wg-erl pebs-wg-erl-fehler"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span>Nicht abgehakt: ${esc(r.text)}</span></div>`;
      return `<div class="pebs-wg-erl"><ha-icon icon="mdi:check-circle-outline"></ha-icon><span>${esc(String(r.text).replace(/\.\s*$/, ""))} – von Claude${r.zeit ? `, ${esc(zt(r.zeit))}` : ""}</span>`
        + `<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="erledigt-zurueck" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" title="Den Eintrag wieder öffnen"><ha-icon icon="mdi:undo-variant"></ha-icon><span>Rückgängig</span></button></div>`;
    }

    static async erledigtZurueck(karte, el) {
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      el.disabled = true;
      try {
        const r = await karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", return_response: true, service_data: { aktion: "erledigt_zurueck", auftrag: el.dataset.pebsWgQ } });
        const a = (r && r.response) || {};
        if (!a.ok) throw new Error(a.fehler || "Zurücknehmen ging nicht.");
        PebsWeitergeben.hinweise.set(k, { text: a.text || "Zurückgenommen.", zeit: Date.now() });
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
      if (e) await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
    }

    // Kurze Rückmeldung am Knopf (ist er inzwischen neu gezeichnet, am neuen)
    static meldung(karte, el, text, ok = true) {
      const w = karte.shadowRoot;
      if (el && !el.isConnected && w && typeof w.querySelector === "function") {
        el = w.querySelector(`[data-pebs-wg="${el.dataset.pebsWg}"][data-pebs-wg-k="${el.dataset.pebsWgK}"]`) || el;
      }
      if (!el || !el.isConnected) return;
      if (el.__pebsWgVorher === undefined) el.__pebsWgVorher = el.innerHTML;
      el.innerHTML = `<ha-icon icon="${ok ? "mdi:check" : "mdi:alert-circle-outline"}"></ha-icon><span>${PebsWeitergeben.esc(text)}</span>`;
      el.classList.toggle("pebs-wg-ok", !!ok);
      el.classList.toggle("pebs-wg-fehler", !ok);
      clearTimeout(el.__pebsWgUhr);
      el.__pebsWgUhr = setTimeout(() => {
        el.innerHTML = el.__pebsWgVorher;
        el.__pebsWgVorher = undefined;
        el.classList.remove("pebs-wg-ok", "pebs-wg-fehler");
      }, 2500);
    }

    static navigieren(pfad) {
      if (!pfad) return;
      if (/^https?:/i.test(pfad)) {
        window.open(pfad, "_blank", "noopener");
        return;
      }
      window.history.pushState(null, "", pfad);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }

    static esc(s) {
      return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }
  }
  PebsWeitergeben.FA_KARTE = "familienaufgaben-karte";
  PebsWeitergeben.SPEICHER = "pebs-weitergeben-aufgaben";
  PebsWeitergeben.OFFEN = ["geplant", "faellig", "laeuft"];
  PebsWeitergeben.liste = null;
  PebsWeitergeben.fragenCache = new Map(); // Herkunft → { zeit, liste, darf, sofort, naechster, laedt, karten, uhr }
  PebsWeitergeben.hinweise = new Map(); // Schlüssel → Hinweis nach dem Senden
  PebsWeitergeben.neuGezeigt = new Set(); // Antworten, die beim Zeigen neu waren (bleiben bis zum Neuladen markiert)
  PebsWeitergeben.CLAUDE_SENSOR = "sensor.pebs_assistent_in_arbeit"; // Zahlen der Fragen an Claude (Assistent ab 1.97.0)
  PebsWeitergeben.STIL = `.pebs-claude-zahl { display:inline-flex; align-items:center; justify-content:center; gap:2px; box-sizing:border-box;
      min-width:20px; height:20px; padding:0 6px 0 4px; margin-inline-start:6px; border-radius:10px; font-size:12px; font-weight:600; line-height:1;
      letter-spacing:0; vertical-align:middle; flex:none; white-space:nowrap; background:var(--accent-color, #ff9800); color:var(--text-accent-color, #fff); }
    .pebs-claude-zahl ha-icon { --mdc-icon-size:13px; width:13px; height:13px; display:inline-flex; flex:none; margin:0; color:inherit; }
    .pebs-wg { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:8px 0 2px; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf { all:unset; box-sizing:border-box; display:inline-flex; align-items:center; gap:5px; min-height:30px;
      padding:4px 12px; margin:0; border-radius:16px; border:1px solid var(--divider-color, #ddd); font:inherit; font-size:.85rem; line-height:1.2;
      white-space:nowrap; color:var(--primary-color, #03a9f4); background:transparent; cursor:pointer; -webkit-user-select:none; user-select:none; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:0; color:inherit; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf:hover { background:rgba(var(--rgb-primary-color, 3, 169, 244), .08); }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf[disabled] { opacity:.55; cursor:progress; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-ok { color:var(--success-color, #43a047); border-color:currentColor; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-fehler { color:var(--error-color, #db4437); border-color:currentColor; white-space:normal; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-leise { color:var(--secondary-text-color, #727272); }
    .pebs-wg.pebs-wg-kompakt { margin:6px 0 0; gap:4px; }
    .pebs-wg.pebs-wg-kompakt .pebs-wg-knopf.pebs-wg-knopf { min-height:26px; padding:2px 9px; font-size:.78rem; }
    .pebs-wg.pebs-wg-kompakt .pebs-wg-knopf.pebs-wg-knopf ha-icon { --mdc-icon-size:16px; width:16px; height:16px; }
    .pebs-wg .pebs-wg-unten { flex-basis:100%; min-width:0; display:flex; flex-direction:column; gap:6px; }
    .pebs-wg .pebs-wg-unten:empty { display:none; }
    .pebs-wg .pebs-wg-angelegt { display:flex; align-items:center; gap:6px; font-size:.82rem; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-angelegt ha-icon { --mdc-icon-size:16px; width:16px; height:16px; display:inline-flex; flex:none; margin:0; color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-angelegt a { color:var(--primary-color, #03a9f4); cursor:pointer; text-decoration:none; }
    .pebs-wg .pebs-wg-klein { font-size:.78rem; line-height:1.35; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-form { display:flex; flex-direction:column; gap:6px; padding:8px; border:1px solid var(--divider-color, #ddd); border-radius:10px; }
    .pebs-wg .pebs-wg-form textarea { box-sizing:border-box; width:100%; min-height:54px; resize:vertical; margin:0; font:inherit; font-size:.9rem;
      padding:6px 8px; border-radius:8px; border:1px solid var(--divider-color, #ddd); background:var(--card-background-color, #fff); color:var(--primary-text-color, #212121); }
    .pebs-wg .pebs-wg-form select { box-sizing:border-box; max-width:100%; margin:0; font:inherit; font-size:.85rem; padding:4px 6px; border-radius:8px;
      border:1px solid var(--divider-color, #ddd); background:var(--card-background-color, #fff); color:var(--primary-text-color, #212121); }
    .pebs-wg .pebs-wg-zeile { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
    .pebs-wg .pebs-wg-auftrag { border:1px solid var(--divider-color, #ddd); border-radius:10px; padding:6px 10px; font-size:.88rem; line-height:1.4; }
    .pebs-wg .pebs-wg-auftrag.pebs-wg-neu { border-color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-q, .pebs-wg .pebs-wg-a { display:flex; align-items:flex-start; gap:8px; }
    .pebs-wg .pebs-wg-q > div, .pebs-wg .pebs-wg-a > div { min-width:0; flex:1; }
    .pebs-wg .pebs-wg-a { margin-top:6px; padding-top:6px; border-top:1px dashed var(--divider-color, #ddd); }
    .pebs-wg .pebs-wg-q > ha-icon, .pebs-wg .pebs-wg-a > ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:1px 0 0; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-a > ha-icon { color:var(--primary-color, #03a9f4); }
    .pebs-wg .pebs-wg-text { white-space:pre-line; overflow-wrap:anywhere; }
    .pebs-wg .pebs-wg-auftrag .pebs-wg-zeile { margin-top:4px; }
    .pebs-wg .pebs-wg-auftrag .pebs-wg-form.pebs-wg-antwort { margin-top:6px; }
    .pebs-wg .pebs-wg-erl { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin-top:6px; padding:4px 8px; border-radius:8px;
      font-size:.85rem; line-height:1.35; background:rgba(67, 160, 71, .1); }
    .pebs-wg .pebs-wg-erl > span { flex:1; min-width:160px; overflow-wrap:anywhere; }
    .pebs-wg .pebs-wg-erl > ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:0; color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-fehler { background:rgba(219, 68, 55, .08); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-fehler > ha-icon { color:var(--error-color, #db4437); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-zurueck { background:transparent; padding-left:0; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-zurueck > ha-icon { color:inherit; }
    @media print { .pebs-wg { display:none !important; } }`;
  // ------------------------------------------------------------------ Ende „Weitergeben“

  // ------------------------------------------------------------------ Auf- und Zuklappen (gleich in allen peBs-Karten)
  // Jeder aufklappbare Bereich (<details>) zeigt rechts in seiner Überschrift einen Doppelpfeil als Markierung: nach unten =
  // lässt sich aufklappen, nach oben = ist offen. Die ganze Zeile der Überschrift reagiert auf Tipp und Klick, ein Tipp auf
  // eine offene Überschrift klappt den Bereich wieder zu. Ist ein Bereich offen, steht an seinem Ende die Zeile „Zuklappen“
  // mit Doppelpfeil nach oben – auch sie reagiert auf ganzer Breite. Danach rollt die Überschrift wieder ins Bild, falls sie
  // nach oben hinausgeschoben war. Am Aufbau der Karte ändert sich nichts: Pfeil und Zeile unten sind reine Gestaltung
  // (::after), der Tipp auf die Zeile unten wird an der Wurzel abgefangen; die Karte erfährt das Zuklappen wie gewohnt über
  // „toggle“. Ausnehmen: <details data-pebs-klapp="aus"> (z. B. Menüs, die nur wie ein Aufklapp-Bereich gebaut sind).
  // Einbinden: PebsKlappen.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsKlappen {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let k = PebsKlappen.gebunden.get(wurzel);
      if (!k) {
        k = new PebsKlappen(wurzel);
        PebsKlappen.gebunden.set(wurzel, k);
      }
      return k;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsKlappen.stil());
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), blatt];
      } catch (e) {
        return; // ältere Browser oder Tests ohne echtes DOM: ohne Pfeil und ohne Zeile unten
      }
      if (typeof wurzel.addEventListener !== "function") return;
      wurzel.addEventListener("click", (e) => this.klick(e));
    }

    // Ein Klick, der den Bereich selbst trifft (nicht seinen Inhalt), und zwar in der Zeile ganz unten
    klick(e) {
      const d = e.target;
      if (!d || d.localName !== "details" || !d.open || d.getAttribute("data-pebs-klapp") === "aus") return;
      if (!PebsKlappen.inZeileUnten(d, e.clientY)) return;
      e.preventDefault();
      d.open = false;
      const kopf = d.querySelector(":scope > summary") || d;
      const zeigen = () => {
        const r = kopf.getBoundingClientRect();
        const hoehe = window.innerHeight || document.documentElement.clientHeight;
        if (r.top < 64 || r.bottom > hoehe) kopf.scrollIntoView({ block: "center", behavior: "auto" });
      };
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(zeigen);
      else zeigen();
    }

    static inZeileUnten(d, y) {
      const r = d.getBoundingClientRect();
      let hoehe = 40, rand = 0;
      try {
        const zeile = getComputedStyle(d, "::after"), eigen = getComputedStyle(d);
        const px = (v) => parseFloat(v) || 0;
        hoehe = (px(zeile.height) || 20) + px(zeile.paddingTop) + px(zeile.paddingBottom) + px(zeile.borderTopWidth);
        rand = px(eigen.paddingBottom) + px(eigen.borderBottomWidth);
      } catch (e) {
        /* dann mit den üblichen Maßen */
      }
      return y >= r.bottom - rand - hoehe - 1 && y <= r.bottom;
    }

    static pfeil(pfad) {
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="#8a8a8a" d="${pfad}"/></svg>`;
      return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
    }

    static stil() {
      const K = `details:not([data-pebs-klapp="aus"])`;
      const runter = PebsKlappen.pfeil("M16.59,5.59L18,7L12,13L6,7L7.41,5.59L12,10.17L16.59,5.59M16.59,11.59L18,13L12,19L6,13L7.41,11.59L12,16.17L16.59,11.59Z");
      const hoch = PebsKlappen.pfeil("M7.41,18.41L6,17L12,11L18,17L16.59,18.41L12,13.83L7.41,18.41M7.41,12.41L6,11L12,5L18,11L16.59,12.41L12,7.83L7.41,12.41Z");
      return `
        ${K} > summary { cursor: pointer; list-style: none; position: relative; box-sizing: border-box; padding-right: 30px;
          min-height: 28px; -webkit-tap-highlight-color: transparent; }
        ${K} > summary::-webkit-details-marker { display: none; }
        ${K} > summary::marker { content: ""; }
        ${K} > summary::after { content: ""; position: absolute; right: 4px; top: 50%; width: 22px; height: 22px;
          margin: -11px 0 0; padding: 0; border: 0; transform: none; background: ${runter} center / 22px 22px no-repeat; }
        ${K}[open] > summary::after { background-image: ${hoch}; }
        ${K}[open]::after { content: "Zuklappen"; display: block; box-sizing: content-box; height: 20px; line-height: 20px;
          margin: 8px 0 0; padding: 10px 30px 10px 4px; border-top: 1px solid var(--divider-color, rgba(127, 127, 127, 0.3));
          color: var(--secondary-text-color, #727272); font-size: 13px; font-weight: 400; text-align: left; cursor: pointer;
          background: ${hoch} right 4px center / 22px 22px no-repeat; -webkit-tap-highlight-color: transparent; }
      `;
    }
  }
  PebsKlappen.gebunden = new WeakMap();
  // ------------------------------------------------------------------ Ende „Auf- und Zuklappen“

  // ------------------------------------------------------------------ Fragezeichen und Zahnrad (gleich in allen peBs-Karten)
  // Über der Karte steht rechts außen eine schmale Zeile mit zwei Zeichen: Fragezeichen = Erklärungen (grün umrandet),
  // Zahnrad = Einstellungen (blau umrandet). Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten); der Bereich
  // geht direkt darunter auf und schiebt die Karte nach unten. Oben und unten hat er je eine Zeile in der Rahmenfarbe mit
  // Pfeil nach oben, die auf ganzer Breite schließt. Die Erklärungen sind nach Abschnitten gegliedert (Balken über die
  // ganze Breite): „Zu den Einstellungen“ (nur solange sie offen sind), „Zum Reiter …“ (nur der gerade offene), „Allgemein“.
  // Muster: peBs FRITZ!Box-Infos 1.14.0 (Wünsche des Nutzers vom 30.12.2026); Stand des Bausteins: 30.12.2026.
  //
  // Einbinden (Karten, die alles neu zeichnen – shadowRoot.innerHTML = …):
  //   direkt nach dem Zeichnen, vor dem Anbinden der Klicks:
  //     PebsLeiste.zeichnen(this, { hilfe: () => [[titel, html], …], einst: () => html, geaendert: bool, neu: () => this._render() });
  //   hilfe  – Abschnitte der Erklärungen; leere fallen weg. Fehlt hilfe, gibt es kein Fragezeichen.
  //   einst  – eigene Einstellungen der Karte als HTML (wird in den blauen Bereich gesetzt). Fehlt einst, zeigt die Karte
  //            das Zahnrad nur, wenn „peBs Menü-Zahlen“ Schalter für sie hat (es fragt dann pebsEinstellungenPlatz() ab).
  //   einstHilfe – Erklärung zu den Einstellungen (HTML), steht bei offenen Einstellungen als erster Abschnitt.
  //   geaendert – oranger Punkt am Zahnrad (nicht gespeicherte Änderungen).
  //   schonen – true: Erklärungen und Einstellungen nur bei Änderung neu setzen, die Einstellungen nie, während darin
  //            getippt wird (für Karten, die nur Teile neu zeichnen und ihre Klicks an der Wurzel abfangen).
  //   neu    – zeichnet die Karte neu, wenn ein Bereich auf- oder zugeht. Fehlt neu (Karten, die ihr Gerüst nur einmal bauen),
  //            zeichnet nur der Baustein seine Zeile und Bereiche neu.
  //   In der Karte außerdem: pebsEinstellungenPlatz() { return PebsLeiste.platz(this); }
  // Der Baustein hält seine Zeile und die beiden Bereiche in einem eigenen Knoten und setzt ihn nach jedem Zeichnen wieder
  // an den Anfang – so überleben die Schalter von „peBs Menü-Zahlen“ das Neuzeichnen. Offen/zu merkt er sich selbst:
  // PebsLeiste.offen(karte, "einst" | "hilfe") und PebsLeiste.oeffnen(karte, name, auf = true, zeichnen = true).
  class PebsLeiste {
    static stand(karte) {
      return (karte._pl ||= { hilfe: false, einst: false, mz: 0, knoten: null, opt: {}, gebunden: false });
    }

    static offen(karte, name) { return !!PebsLeiste.stand(karte)[name === "hilfe" ? "hilfe" : "einst"]; }

    static oeffnen(karte, name, auf = true, zeichnen = true) {
      const p = PebsLeiste.stand(karte), n = name === "hilfe" ? "hilfe" : "einst";
      if (p[n] === !!auf) return;
      p[n] = !!auf;
      if (!zeichnen) return;
      if (typeof p.opt.neu === "function") p.opt.neu(); else PebsLeiste.zeichnen(karte, p.opt); // ohne „neu“ zeichnet nur der Baustein neu
    }

    // Für „peBs Menü-Zahlen“ (ab 2.14.0): Platz für seine Schalter, solange die Einstellungen offen sind
    static platz(karte) {
      const p = PebsLeiste.stand(karte), neu = !PebsLeiste.mzDa(p);
      p.mz = Date.now();
      if (neu && p.knoten) PebsLeiste.leiste(karte); // jetzt ist bekannt, dass es Schalter gibt: Zahnrad zeigen
      return p.einst && p.knoten ? p.knoten.querySelector("#pl-mz") : null;
    }

    static mzDa(p) { return Date.now() - p.mz < 20000; }

    static esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

    static bauen(karte) {
      const p = PebsLeiste.stand(karte);
      if (p.knoten) return p.knoten;
      const k = p.knoten = document.createElement("div");
      k.id = "pl";
      const zu = (name, icon, text) => `<div id="pl-${name}" class="pl pl-${name}" hidden><button type="button" class="pl-zu" data-pl="${name}-zu" title="${text} schließen"><ha-icon icon="${icon}"></ha-icon><span>${text}</span><i class="pl-version"></i><b>▴</b></button><div id="pl-${name}-inhalt" class="pl-inhalt"></div>${name === "einst" ? `<div id="pl-mz" class="pl-inhalt pl-mz"></div>` : ""}<button type="button" class="pl-zu unten" data-pl="${name}-zu" data-unten="1" title="${text} schließen"><b>▴</b>${text} schließen</button></div>`;
      k.innerHTML = `<style>${PebsLeiste.stil()}</style><div id="pl-leiste"></div>${zu("hilfe", "mdi:help-circle-outline", "Erklärungen")}${zu("einst", "mdi:cog-outline", "Einstellungen")}`;
      return k;
    }

    static binden(karte) {
      const p = PebsLeiste.stand(karte), w = karte.shadowRoot;
      if (p.gebunden || !w || typeof w.addEventListener !== "function") return;
      p.gebunden = true;
      w.addEventListener("click", (ev) => {
        const el = (ev.composedPath?.() || []).find((x) => x?.dataset?.pl);
        if (!el || !p.knoten?.contains(el)) return;
        ev.stopPropagation();
        const a = el.dataset.pl;
        if (a === "hilfe") PebsLeiste.oeffnen(karte, "hilfe", !p.hilfe);
        else if (a === "einst") PebsLeiste.oeffnen(karte, "einst", !p.einst);
        else if (a === "hilfe-zu" || a === "einst-zu") {
          PebsLeiste.oeffnen(karte, a.startsWith("hilfe") ? "hilfe" : "einst", false);
          // unten geschlossen: die Zeile mit den Zeichen wieder ins Bild holen (nur so weit wie nötig)
          if (el.dataset.unten) {
            const z = p.knoten.querySelector("#pl-leiste");
            if (typeof PebsPosition !== "undefined" && PebsPosition.zeigen) PebsPosition.zeigen(z);
          }
        }
      }, true);
    }

    static leiste(karte) {
      const p = PebsLeiste.stand(karte), o = p.opt, ziel = p.knoten.querySelector("#pl-leiste");
      const mitHilfe = typeof o.hilfe === "function", mitEinst = typeof o.einst === "function" || PebsLeiste.mzDa(p);
      if (!mitEinst && p.einst) p.einst = false;
      const html = !mitHilfe && !mitEinst ? "" : `<div class="pl-leiste">${mitHilfe ? `<button type="button" class="pl-knopf pl-k-hilfe${p.hilfe ? " an" : ""}" data-pl="hilfe" aria-expanded="${p.hilfe}" aria-label="Erklärungen" title="Erklärungen zu dem, was gerade offen ist"><ha-icon icon="mdi:help-circle-outline"></ha-icon></button>` : ""}${mitEinst ? `<button type="button" class="pl-knopf pl-k-einst${p.einst ? " an" : ""}" data-pl="einst" aria-expanded="${p.einst}" aria-label="Einstellungen" title="Einstellungen${o.geaendert ? " – nicht gespeicherte Änderungen" : ""}"><ha-icon icon="mdi:cog-outline"></ha-icon>${o.geaendert ? `<span class="pl-punkt">•</span>` : ""}</button>` : ""}</div>`;
      if (p.leisteHtml !== html) { ziel.innerHTML = html; p.leisteHtml = html; }
    }

    static zeichnen(karte, opt = {}) {
      const w = karte.shadowRoot;
      if (!w || typeof document === "undefined" || typeof w.insertBefore !== "function") return; // Tests ohne echtes DOM: ohne Zeile
      const p = PebsLeiste.stand(karte);
      p.opt = opt;
      const k = PebsLeiste.bauen(karte);
      PebsLeiste.binden(karte);
      if (w.firstChild !== k) w.insertBefore(k, w.firstChild);
      // Versionsnummer der Karte rechts in der Kopfzeile beider Bereiche (opt.version), statt unten in den Erklärungen
      k.querySelectorAll(".pl-version").forEach((v) => { const nr = opt.version || karte.pebsVersion; const s = nr ? `Version ${nr}` : ""; if (v.textContent !== s) v.textContent = s; });
      PebsLeiste.leiste(karte);
      const teil = (titel, html) => (html ? `<div class="pl-teil"><div class="pl-titel">${titel}</div>${html}</div>` : "");
      const hilfe = k.querySelector("#pl-hilfe"), einst = k.querySelector("#pl-einst");
      // zuerst die Einstellungen: Ihre Erklärung („Zu den Einstellungen“) kann dabei erst entstehen
      einst.hidden = !p.einst;
      const eigen = p.einst && typeof opt.einst === "function" ? opt.einst() || "" : "";
      const ziel = k.querySelector("#pl-einst-inhalt");
      // schonen: Bereich nur bei Änderung neu setzen und nie, während darin getippt wird (Karten, die nur Teile neu zeichnen)
      const aktiv = w.activeElement, tippt = opt.schonen && aktiv && ziel.contains(aktiv) && /^(INPUT|TEXTAREA|SELECT)$/.test(aktiv.tagName);
      if (!(opt.schonen && (tippt || p.einstHtml === eigen))) { ziel.innerHTML = eigen; p.einstHtml = eigen; }
      ziel.hidden = !eigen;
      const hilfeAuf = p.hilfe && typeof opt.hilfe === "function";
      hilfe.hidden = !hilfeAuf;
      const hilfeHtml = hilfeAuf
        ? (p.einst && opt.einstHilfe ? teil("Zu den Einstellungen", typeof opt.einstHilfe === "function" ? opt.einstHilfe() : opt.einstHilfe) : "")
          + (opt.hilfe() || []).filter(Boolean).map(([t, h]) => teil(t, h)).join("")
        : "";
      // schonen: Aufgeklapptes bleibt offen, solange sich der Text nicht ändert
      if (!(opt.schonen && p.hilfeHtml === hilfeHtml)) { k.querySelector("#pl-hilfe-inhalt").innerHTML = hilfeHtml; p.hilfeHtml = hilfeHtml; }
    }

    static stil() {
      const grund = "var(--card-background-color, var(--ha-card-background, #fff))";
      return `
        #pl { display: block; color: var(--primary-text-color); font-size: 14px; }
        .pl-leiste { display: flex; justify-content: flex-end; align-items: center; gap: 2px; min-height: 32px; padding: 0 8px; }
        .pl-knopf { position: relative; flex: none; display: flex; align-items: center; justify-content: center; width: 40px; height: 32px; padding: 0; border: 0; border-radius: 8px; background: none; color: var(--secondary-text-color); cursor: pointer; --mdc-icon-size: 20px; }
        .pl-knopf:hover, .pl-knopf:focus-visible { color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 10%, transparent); outline: none; }
        .pl-knopf.pl-k-einst.an { color: #1976d2; } .pl-knopf.pl-k-hilfe.an { color: var(--success-color, #43a047); }
        .pl-punkt { position: absolute; top: -2px; right: 4px; font-size: 20px; line-height: 1; color: var(--accent-color, #ff9800); }
        .pl { --pl-farbe: #1976d2; --pl-grund: color-mix(in srgb, var(--primary-text-color) 7%, ${grund}); --pl-kopf: color-mix(in srgb, var(--primary-text-color) 28%, ${grund});
          margin: 0 8px 8px; border: 2px solid var(--pl-farbe); border-radius: 12px; overflow: hidden; background: var(--pl-grund); color: var(--primary-text-color); }
        .pl[hidden], .pl-inhalt[hidden] { display: none; }
        .pl-hilfe { --pl-farbe: var(--success-color, #43a047); --pl-grund: color-mix(in srgb, var(--success-color, #43a047) 9%, ${grund}); --pl-kopf: color-mix(in srgb, var(--success-color, #43a047) 46%, ${grund}); }
        .pl-zu { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 26px; margin: 0; padding: 2px 12px; border: 0; border-radius: 0; background: var(--pl-farbe); font: inherit; font-size: 13px; font-weight: 600; color: #fff; cursor: pointer; text-align: left; --mdc-icon-size: 16px; }
        .pl-zu span { flex: 1; min-width: 0; } .pl-zu .pl-version { flex: none; font-style: normal; font-weight: 400; font-size: 12px; opacity: .9; } .pl-zu b { flex: none; font-size: 13px; padding: 0 6px; }
        .pl-zu.unten { justify-content: center; font-weight: 500; } .pl-zu.unten b { padding: 0 6px 0 0; }
        .pl-inhalt { padding: 6px 12px 8px; } .pl-mz:empty { display: none; } .pl-inhalt:not([hidden]) + .pl-mz { border-top: 1px solid var(--divider-color); }
        .pl-titel { margin: 10px -12px 4px; padding: 6px 12px; background: var(--pl-kopf); font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: var(--primary-text-color); }
        .pl-hilfe .pl-inhalt { padding-top: 0; } .pl-hilfe .pl-teil:first-child > .pl-titel { margin-top: 0; }
        .pl-einst #pl-einst-inhalt h3, .pl-einst #pl-einst-inhalt h4 { margin: 14px -12px 8px; padding: 6px 12px; background: var(--pl-kopf); font-size: 13.5px; font-weight: 700; display: flex; align-items: center; gap: 6px; }
        .pl-einst #pl-einst-inhalt > :first-child > h4:first-child, .pl-einst #pl-einst-inhalt > h4:first-child { margin-top: -6px; }
        /* Einstellungen, die die Karte bisher als eigenen Kasten (.einst) in sich zeigte: ohne dessen Rahmen */
        #pl .pl-einst .einst { border: 0; border-radius: 0; padding: 0; margin: 0; background: none; }
        /* Einstellungen, die die Karte bisher als Fenster (.dialog) zeigte: hier ohne Kasten, Schatten und feste Breite */
        #pl .pl-einst .dialog { position: static; width: auto; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; border-radius: 0; box-shadow: none; background: none; overflow: visible; transform: none; animation: none; }
        /* … oder als Kasten in der Kopfzeile (.panel.settings mit eigener Überschrift .p-title) */
        #pl .pl-einst .panel { max-width: none; margin: 0; padding: 0; border: 0; border-radius: 0; box-shadow: none; background: none; }
        #pl .pl-einst .panel > .p-title:first-child { display: none; }
        /* Erklärungen als Zeilen – gleich, wie die Karte ihre zugeklappten Erklärungen baut (details.pebs-hilfe, .hilfe, .erkl …) */
        #pl .pl-hilfe details { margin: 0; padding: 0; border: 0; border-radius: 0; background: none; box-shadow: none; }
        #pl .pl-hilfe details + details { border-top: 1px solid color-mix(in srgb, var(--pl-farbe) 18%, transparent); }
        #pl .pl-hilfe details > summary { display: flex; align-items: center; gap: 6px; margin: 0; padding: 8px 0; font-size: 14px; font-weight: 400; color: var(--primary-text-color); cursor: pointer; list-style: none; }
        #pl .pl-hilfe details > summary::-webkit-details-marker { display: none; }
        #pl .pl-hilfe details > summary ha-icon { --mdc-icon-size: 18px; flex: none; color: var(--secondary-text-color); transform: none; }
        #pl .pl-hilfe details > summary .pebs-hilfe-pfeil, #pl .pl-hilfe details > summary .pfeil, #pl .pl-hilfe details > summary ha-icon[icon^="mdi:chevron"] { display: none; }
        #pl .pl-hilfe details > :not(summary) { font-size: 13.5px; line-height: 1.45; color: var(--primary-text-color); }
        #pl .pl-hilfe details ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
        #pl .pl-hilfe details p { margin: 6px 0 0; }
        /* Aufklappbare Zeilen hinterlegt: zugeklappt grau, aufgeklappt oben und unten in der Farbe des Bereichs (hellgrün bzw. hellblau) */
        .pl { --pl-zeile: color-mix(in srgb, var(--primary-text-color) 9%, var(--pl-grund)); --pl-zeile-offen: color-mix(in srgb, var(--pl-farbe) 26%, var(--pl-grund)); }
        #pl .pl details > summary { background-color: var(--pl-zeile); }
        #pl .pl details[open] > summary, #pl .pl details[open]::after { background-color: var(--pl-zeile-offen); }
        #pl .pl details[open]::after { border-top: 0; color: var(--primary-text-color); }
        #pl .pl-hilfe details > summary { margin: 0 -12px; padding: 4px 42px 4px 12px; min-height: 0; }
        #pl .pl-hilfe details > summary::after { right: 12px; }
        #pl .pl-hilfe details[open]::after { margin: 10px -12px 0; padding: 2px 42px 2px 12px; background-position: right 12px center; }
        #pl .pl-einst details[open]::after { padding-top: 2px; padding-bottom: 2px; }
        /* Keine feinen Trennlinien zwischen den Abschnitten der Einstellungen: Die Überschriften-Balken trennen schon */
        #pl .pl-einst #pl-einst-inhalt section { border-top: 0; border-bottom: 0; margin: 0; padding: 0; }
        /* Kein Leerraum vor den Überschriften-Balken: oben direkt unter der Kopfzeile, dazwischen nur 6 px Luft zum Inhalt davor */
        #pl .pl-einst .pl-inhalt { padding-top: 0; }
        #pl .pl-einst #pl-einst-inhalt h3, #pl .pl-einst #pl-einst-inhalt h4 { margin-top: 6px; }
        #pl .pl-einst #pl-einst-inhalt > :first-child > h3:first-child, #pl .pl-einst #pl-einst-inhalt > :first-child > h4:first-child, #pl .pl-einst #pl-einst-inhalt > h3:first-child, #pl .pl-einst #pl-einst-inhalt > h4:first-child { margin-top: 0; }
        #pl .pl-einst #pl-einst-inhalt section > :last-child { margin-bottom: 0; }
        #pl .pl-einst #pl-einst-inhalt hr { display: none; }
        #pl .pl-hilfe details > :not(summary) { margin-top: 8px; }
        @media print { #pl { display: none; } }
      `;
    }
  }
  // ------------------------------------------------------------------ Ende „Fragezeichen und Zahnrad“

  class PebsOrdnerstrukturKarte extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      PebsPosition.anbinden(this.shadowRoot);
      this._mk = new PebsMarkieren(this.shadowRoot);
      PebsLeeren.anbinden(this.shadowRoot); // ✕ zum Leeren in allen Eingabe- und Suchfeldern
      PebsAz.anbinden(this.shadowRoot); // Auswahllisten von A bis Z
      PebsAktualisieren.anbinden(this.shadowRoot); // animierte Aktualisieren-Knöpfe
      PebsKlappen.anbinden(this.shadowRoot); // Doppelpfeil und „Zuklappen“ an jeder aufklappbaren Zeile
      this._d = null;
      this._fehler = null;
      this._meldung = null;
      this._tab = null;
      this._offen = new Set(["s1", "s2", "s3"]);
      this._zu = new Set();
      this._edit = {};
      this._editStand = {};
      this._sel = {};
      this._selStand = {};
      this._umb = {};
      this._umbStand = {};
      this._suche = { drive: "", gemeinsam: "", gmail: "" };
      this._suche3 = { drive: "", gemeinsam: "", gmail: "" };
      this._bestaetigt = {};
      this._frage = null;
      this._protokolle = {};
      this._laufFilter = "alle";
      this._umbenennen = null;
      this._neuerOrdner = null;
      this._seiten = {};
      this.shadowRoot.addEventListener("click", (e) => this._klick(e));
      this.shadowRoot.addEventListener("change", (e) => this._aenderung(e));
      this.shadowRoot.addEventListener("keydown", (e) => this._taste(e));
      this.shadowRoot.addEventListener("input", (e) => this._eingabe(e));
      this.shadowRoot.addEventListener("toggle", (e) => {
        const d = e.target;
        if (d?.tagName === "DETAILS" && d.dataset?.k) { if (d.open) this._offen.add(d.dataset.k); else this._offen.delete(d.dataset.k); }
      }, true);
    }

    static getStubConfig() { return {}; }
    setConfig(config) {
      this._config = config || {};
      if (this._config.ziel && !ZIELE_ALLE.includes(this._config.ziel)) throw new Error("ziel: drive, gemeinsam oder gmail");
    }
    getCardSize() { return 12; }
    getGridOptions() { return { columns: 12, min_columns: 6 }; }

    // Reiter für die Fragen an Claude (Baustein „Weitergeben“ schickt ihn mit)
    pebsReiter() { return this._tab || ""; }

    set hass(hass) {
      const erst = !this._hass;
      this._hass = hass;
      if (PebsWeitergeben.claudeNeu(this, hass) && !erst && this._d) this._render();
      if (erst) { this._laden(); this._abonnieren(); }
    }

    connectedCallback() { if (this._hass && !this._abo) this._abonnieren(); }
    disconnectedCallback() {
      if (this._abo) { Promise.resolve(this._abo).then((ab) => ab && ab()).catch(() => {}); this._abo = null; }
    }

    // ------------------------------------------------------------ Daten
    _abonnieren() {
      if (this._abo || !this._hass?.connection?.subscribeMessage) return;
      this._abo = this._hass.connection.subscribeMessage((ev) => {
        if (ev?.art === "fortschritt") this._jobsZeigen(ev.jobs || {});
        else this._ladenBald();
      }, { type: `${DOMAIN}/abonnieren` }).catch(() => null);
    }

    _ladenBald() { clearTimeout(this._lt); this._lt = setTimeout(() => this._laden(), 250); }

    async _laden() {
      if (!this._hass) return;
      try {
        this._d = await this._hass.callWS({ type: `${DOMAIN}/daten` });
        this._fehler = null;
      } catch (e) {
        this._fehler = e?.code === "unauthorized" ? "Nur für Administratoren." : (e?.message || String(e));
      }
      this._uebernehmen();
      this._render();
    }

    _uebernehmen() {
      for (const [z, zd] of Object.entries(this._d?.ziele || {})) {
        const v = zd.vorschlag;
        const stand = v ? `${v.erstellt}|${v.angenommen || ""}` : "";
        if (stand !== this._editStand[z]) {
          this._editStand[z] = stand;
          this._edit[z] = kopie(v?.ordner || []);
        }
        const auswahl = JSON.stringify(zd.auswahl || []);
        if (auswahl !== this._selStand[z] && !this._speichernGeplant?.[z]) {
          this._selStand[z] = auswahl;
          const optionen = new Set(this._strukturPfade(z));
          this._sel[z] = new Map((zd.auswahl || []).map((a) => [a.quelle, { ziel: a.ziel, art: a.art, eigen: !!a.ziel && !optionen.has(a.ziel) }]));
        }
        const umbau = JSON.stringify(zd.umbau || []);
        if (umbau !== this._umbStand[z] && !this._umbGeplant?.[z]) {
          this._umbStand[z] = umbau;
          this._umb[z] = new Map((zd.umbau || []).map((a) => [a.quelle, this._umbEintrag(a.quelle, a.ziel)]));
        }
      }
    }

    // Anzeigename eines Ziels: „Meine Dateien“, der zweite Drive-Ordner (z. B. „Familie“) oder „Gmail“
    _name(z) { return this._d?.ziele?.[z]?.name || ZIEL_NAMEN[z] || z; }

    // Auftrag „umbenennen oder verschieben“ in der Karte: neuer Name und Ort ("" = bleibt im selben Ordner, "/" = oberste Ebene)
    _umbEintrag(quelle, ziel) {
      const ort = elternVon(ziel);
      return { name: blatt(ziel), ort: ort.toLowerCase() === elternVon(quelle).toLowerCase() ? "" : (ort || "/") };
    }

    _umbZiel(z, quelle, e) {
      const s = (n) => { const x = sauber(n); return z === "gmail" ? x.replace(/\[/g, "(").replace(/\]/g, ")") : x; };
      const name = s(e?.name) || blatt(quelle);
      const roh = String(e?.ort ?? "").trim();
      let ort;
      if (!roh) ort = elternVon(quelle);
      else if (roh === "/") ort = "";
      else ort = roh.split("/").map(s).filter(Boolean).join("/");
      return ort ? `${ort}/${name}` : name;
    }

    _pfadKarte(z) {
      return new Map((this._d?.ziele?.[z]?.bestand?.alle || []).map((o) => [o.pfad.toLowerCase(), o.pfad]));
    }

    _umbStatus(z, quelle, ziel, pfade) {
      const q = quelle.toLowerCase();
      const t = ziel.toLowerCase();
      const wort = z === "gmail" ? "Label" : "Ordner";
      if (!ziel) return { art: "fehler", text: "Name fehlt", gueltig: false };
      if (ziel === quelle) return { art: "gleich", text: "unverändert", gueltig: false };
      if (t.split("/").some((x) => x === "_duplikate" || /^[#@.]/.test(x))) return { art: "fehler", text: "Name nicht erlaubt", gueltig: false };
      if (z === "gmail" && /^(inbox|\[gmail\]|\[google mail\])/.test(t)) return { art: "fehler", text: "Systemordner von Gmail", gueltig: false };
      if (t === q) return { art: "umbenennen", text: "nur Groß-/Kleinschreibung", gueltig: true };
      if (t.startsWith(`${q}/`)) return { art: "fehler", text: `liegt im ${wort} selbst`, gueltig: false };
      if (pfade.has(t)) return { art: "zusammenfuehren", text: `gibt es schon – wird zusammengeführt`, gueltig: true };
      const neu = [];
      let p = elternVon(ziel);
      while (p && !pfade.has(p.toLowerCase())) { neu.unshift(p); p = elternVon(p); }
      const art = elternVon(t) === elternVon(q) ? "umbenennen" : blatt(t) === blatt(q) ? "verschieben" : "beides";
      return { art, text: UMBAU_TEXT[art] + (neu.length ? ` · „${neu[neu.length - 1]}“ wird angelegt` : ""), gueltig: true };
    }

    _umbauListe(z) {
      const pfade = this._pfadKarte(z);
      const aus = [];
      for (const [quelle, e] of (this._umb[z] || new Map())) {
        const ziel = this._umbZiel(z, quelle, e);
        if (this._umbStatus(z, quelle, ziel, pfade).gueltig) aus.push({ quelle, ziel });
      }
      return aus;
    }

    _umbauSpeichern(z, sofort = false) {
      this._umbGeplant = this._umbGeplant || {};
      this._umbGeplant[z] = true;
      this._ut = this._ut || {};
      clearTimeout(this._ut[z]);
      const los = async () => {
        const auftraege = this._umbauListe(z);
        this._umbStand[z] = JSON.stringify(auftraege);
        this._umbGeplant[z] = false;
        await this._dienst("umbau_setzen", { ziel: z, auftraege });
      };
      if (sofort) return los();
      this._ut[z] = setTimeout(los, 700);
      return Promise.resolve();
    }

    async _dienst(service, daten, meldung) {
      try {
        await this._hass.callService(DOMAIN, service, daten);
        if (meldung) this._melden(meldung);
        return true;
      } catch (e) {
        this._melden(e?.message || String(e), true);
        return false;
      }
    }

    _melden(text, fehler = false) {
      this._meldung = { text, fehler };
      clearTimeout(this._mt);
      this._mt = setTimeout(() => { this._meldung = null; this._render(); }, fehler ? 12000 : 5000);
      this._render();
    }

    _auswahlSpeichern(z, sofort = false) {
      this._speichernGeplant = this._speichernGeplant || {};
      this._speichernGeplant[z] = true;
      clearTimeout(this._st?.[z]);
      this._st = this._st || {};
      const los = async () => {
        const auswahl = [...(this._sel[z] || new Map()).entries()].map(([quelle, v]) => ({ quelle, ziel: v.art === "bleibt" ? null : v.ziel || null, art: v.art }));
        this._selStand[z] = JSON.stringify(auswahl);
        this._speichernGeplant[z] = false;
        await this._dienst("auswahl_setzen", { ziel: z, auswahl });
      };
      if (sofort) return los();
      this._st[z] = setTimeout(los, 700);
      return Promise.resolve();
    }

    // Festgelegte Ziele einzelner Dateien (z. B. von Claude) für eine Quelle verwerfen – der Rest der Auswahl bleibt
    async _festeWeg(z, quelle) {
      clearTimeout(this._st?.[z]);
      if (this._speichernGeplant) this._speichernGeplant[z] = false;
      const auswahl = [...(this._sel[z] || new Map()).entries()].map(([q, v]) => ({ quelle: q, ziel: v.art === "bleibt" ? null : v.ziel || null, art: v.art, ...(q === quelle ? { dateien: {} } : {}) }));
      this._selStand[z] = JSON.stringify(auswahl.map(({ dateien, ...x }) => x));
      await this._dienst("auswahl_setzen", { ziel: z, auswahl }, "Feste Ziele verworfen");
    }

    // ------------------------------------------------------------ Fortschritt ohne Neuzeichnen
    _jobsZeigen(jobs) {
      if (!this._d) return;
      let neu = false;
      for (const [z, zd] of Object.entries(this._d.ziele || {})) {
        const job = jobs[z] || null;
        if (!!job !== !!zd.job) neu = true;
        zd.job = job;
      }
      if (neu) { this._render(); return; }
      for (const [z, zd] of Object.entries(this._d.ziele || {})) {
        const box = this.shadowRoot.querySelector(`.banner.job[data-ziel="${z}"]`);
        if (!box || !zd.job) continue;
        const j = zd.job;
        const proz = j.gesamt ? Math.round((100 * j.fertig) / j.gesamt) : null;
        box.querySelector(".schritt").textContent = this._schrittText(j);
        const balken = box.querySelector(".balken");
        balken.classList.toggle("unbestimmt", proz === null);
        balken.firstElementChild.style.width = `${proz ?? 30}%`;
      }
    }

    _schrittText(j) {
      const teile = [j.schritt || "…"];
      if (j.gesamt) teile.push(`${zahl(j.fertig)} von ${zahl(j.gesamt)}`);
      return teile.join(" · ");
    }

    // ------------------------------------------------------------ Ereignisse
    _klick(e) {
      // Aufklapp-Blöcke: neuen Zustand gleich merken (das toggle-Ereignis kommt erst danach – zu spät, falls die Karte vorher neu zeichnet)
      const klappe = e.target.closest?.("summary")?.parentElement;
      if (klappe?.tagName === "DETAILS" && klappe.dataset?.k) { if (klappe.open) this._offen.delete(klappe.dataset.k); else this._offen.add(klappe.dataset.k); }
      const el = e.target.closest("[data-a]");
      if (!el) return;
      const a = el.dataset.a;
      const z = el.dataset.z;
      if (el.tagName === "INPUT" || el.tagName === "SELECT") return;
      e.preventDefault();
      if (a === "tab") { this._tab = el.dataset.t; this._render(); }
      else if (a === "auf") { const k = el.dataset.k; this._offen.has(k) ? this._offen.delete(k) : this._offen.add(k); this._render(); }
      else if (a === "ueberlegen") this._dienst("ueberlegen", { ziel: z }, `${this._name(z)}: Struktur wird überlegt …`);
      else if (a === "einlesen") {
        // Animierter Knopf: ⟳ dreht sich, bis das Einlesen im Hintergrund fertig ist, danach ✓ bzw. Grund
        PebsAktualisieren.anbinden(this.shadowRoot).aktualisieren(el, async () => {
          if (!(await this._dienst("einlesen", { ziel: z }, `${this._name(z)} wird neu eingelesen …`))) return false;
          const bis = Date.now() + 30 * 60e3;
          let gesehen = false;
          for (let i = 0; Date.now() < bis && this.isConnected; i++) {
            await new Promise((r) => setTimeout(r, 1000));
            if (this._d?.ziele?.[z]?.job) gesehen = true;
            else if (gesehen || i >= 10) break;
          }
          await new Promise((r) => setTimeout(r, 800)); // ein Fehler kommt mit den neuen Daten
          return this._d?.ziele?.[z]?.fehler || true;
        });
      }
      else if (a === "anlegen") this._anlegen(z);
      else if (a === "zuruecksetzen") { this._editStand[z] = null; this._uebernehmen(); this._render(); }
      else if (a === "umbenennen") { this._umbenennen = { z, i: Number(el.dataset.i) }; this._neuerOrdner = null; this._render(); this._fokus(); }
      else if (a === "unterordner") { this._neuerOrdner = { z, eltern: el.dataset.p || "" }; this._umbenennen = null; this._zu.delete(`v:${z}:${el.dataset.p || ""}`); this._render(); this._fokus(); }
      else if (a === "zuklappen") { const k = el.dataset.k; this._zu.has(k) ? this._zu.delete(k) : this._zu.add(k); this._render(); }
      else if (a === "entfernen") { this._entfernen(z, Number(el.dataset.i)); }
      else if (a === "alle_sicheren") this._alleSicheren(z);
      else if (a === "auswahl_leeren") { this._sel[z] = new Map(); this._auswahlSpeichern(z); this._render(); }
      else if (a === "feste_weg") this._festeWeg(z, el.dataset.p);
      else if (a === "vorschau") this._vorschau(z);
      else if (a === "aufloesen") this._aufloesen(z);
      else if (a === "vorschau_umbau") this._vorschauUmbau(z);
      else if (a === "umbauen") this._umbauen(z);
      else if (a === "vorschau_wechsel") this._vorschauWechsel(z);
      else if (a === "vorschau_leer") this._vorschauLeer(z);
      else if (a === "leer_entfernen") this._leerEntfernen(z);
      else if (a === "wechseln") this._wechseln(z);
      else if (a === "umb_leeren") { this._umb[z] = new Map(); this._umbauSpeichern(z); this._render(); }
      else if (a === "umb_alle") this._umbAlle(z);
      else if (a === "abbrechen") this._dienst("abbrechen", { ziel: z }, "Wird nach dem aktuellen Schritt angehalten …");
      else if (a === "frage") { this._frage = { art: el.dataset.f, id: el.dataset.id }; this._render(); }
      else if (a === "frage_nein") { this._frage = null; this._render(); }
      else if (a === "rueckgaengig") { this._frage = null; this._dienst("rueckgaengig", { lauf: el.dataset.id }, "Rückgängig machen läuft …"); }
      else if (a === "duplikate") { this._frage = null; this._dienst("duplikate_loeschen", { lauf: el.dataset.id }, "Duplikate werden gelöscht …"); }
      else if (a === "protokoll") this._protokollLaden(el.dataset.id);
      else if (a === "lauffilter") { this._laufFilter = el.dataset.f; this._render(); }
      else if (a === "mehr") { const k = el.dataset.k; this._seiten[k] = (this._seiten[k] || 1) + 1; this._render(); }
    }

    _aenderung(e) {
      const el = e.target;
      const a = el.dataset?.a;
      const z = el.dataset?.z;
      if (!a) return;
      if (a === "wahl") this._wahl(z, Number(el.dataset.i), el.checked);
      else if (a === "waehlen") this._waehlen(z, el.dataset.p, el.checked);
      else if (a === "art" || a === "zielwahl" || a === "zielpfad") {
        const m = this._sel[z] || new Map();
        const v = m.get(el.dataset.p);
        if (!v) return;
        if (a === "art") v.art = el.value;
        else if (a === "zielwahl" && el.value === "__eigen__") { v.eigen = true; }
        else if (a === "zielwahl") { v.eigen = false; v.ziel = el.value || null; }
        else {
          const pfad = String(el.value || "").split("/").map(sauber).filter(Boolean).join("/");
          if (pfad) v.ziel = z === "gmail" ? pfad.replace(/\[/g, "(").replace(/\]/g, ")") : pfad;
        }
        if (["zusammen", "unterordner"].includes(v.art) && !v.ziel) v.ziel = this._knotenVon(z).karte.get(el.dataset.p)?.vorschlag?.ziel || this._strukturPfade(z)[0] || null;
        if (v.eigen && a === "zielwahl" && !v.ziel) { this._render(); this._fokusFeld(`input[data-a="zielpfad"][data-p="${window.CSS.escape(el.dataset.p)}"]`); return; }
        this._auswahlSpeichern(z);
        this._render();
        if (a === "zielwahl" && v.eigen) this._fokusFeld(`input[data-a="zielpfad"][data-p="${window.CSS.escape(el.dataset.p)}"]`);
      } else if (a === "umb_waehlen") {
        const m = this._umb[z] || (this._umb[z] = new Map());
        if (el.checked) m.set(el.dataset.p, { name: blatt(el.dataset.p), ort: "" }); else m.delete(el.dataset.p);
        this._umbauSpeichern(z);
        this._render();
        if (el.checked) this._fokusFeld(`input[data-a="umb_name"][data-p="${window.CSS.escape(el.dataset.p)}"]`);
      } else if (a === "umb_name" || a === "umb_ort") {
        const e = (this._umb[z] || new Map()).get(el.dataset.p);
        if (!e) return;
        if (a === "umb_name") e.name = el.value; else e.ort = el.value;
        this._umbauSpeichern(z);
        this._render();
      } else if (a === "bestaetigt") { this._bestaetigt[z] = el.checked; this._render(); }
    }

    _fokusFeld(selektor) {
      setTimeout(() => { const f = this.shadowRoot.querySelector(selektor); if (f) { f.focus(); if (f.select) f.select(); } }, 30);
    }

    _umbAlle(z) {
      const feld = this.shadowRoot.querySelector(`input[data-a="umb_ort_alle"][data-z="${z}"]`);
      const ort = String(feld?.value || "").trim();
      const m = this._umb[z] || new Map();
      if (!m.size) return;
      for (const e of m.values()) e.ort = ort;
      this._umbauSpeichern(z);
      this._melden(ort ? `Ort „${ort}“ für ${mz(m.size, "Eintrag", "Einträge")} übernommen.` : "Alle bleiben an ihrem Ort.");
    }

    _eingabe(e) {
      const el = e.target;
      const art = el.dataset?.a;
      if (art === "suche" || art === "suche3") {
        (art === "suche" ? this._suche : this._suche3)[el.dataset.z] = el.value;
        clearTimeout(this._such);
        this._such = setTimeout(() => this._render(), 250); // das Suchfeld bleibt dabei stehen
      }
    }

    _taste(e) {
      const el = e.target;
      const a = el.dataset?.a;
      if (a === "umb_ort_alle" && e.key === "Enter") { e.preventDefault(); this._umbAlle(el.dataset.z); return; }
      if (["zielpfad", "umb_name", "umb_ort"].includes(a)) {
        if (e.key === "Enter") { e.preventDefault(); el.blur(); }
        else if (e.key === "Escape") { el.value = el.defaultValue; el.blur(); }
        return;
      }
      if (a !== "namefeld") return;
      if (e.key === "Enter") { e.preventDefault(); this._nameUebernehmen(el); }
      else if (e.key === "Escape") { el.blur(); this._umbenennen = null; this._neuerOrdner = null; this._render(); }
    }

    _fokus() { setTimeout(() => { const f = this.shadowRoot.querySelector('input[data-a="namefeld"]'); if (f) { f.focus(); f.select(); } }, 30); }

    // ------------------------------------------------------------ Vorschlag bearbeiten
    _wahl(z, i, an) {
      const liste = this._edit[z];
      const e = liste[i];
      if (!e) return;
      e.wahl = an;
      if (!an) { for (const x of liste) if (x.pfad.startsWith(`${e.pfad}/`)) x.wahl = false; }
      else { for (const x of liste) if (e.pfad.startsWith(`${x.pfad}/`)) x.wahl = true; }
      this._render();
    }

    _nameUebernehmen(el) {
      const z = el.dataset.z;
      el.blur();
      const name = sauber(el.value);
      const liste = this._edit[z];
      if (!name) { this._umbenennen = null; this._neuerOrdner = null; this._render(); return; }
      if (this._umbenennen) {
        const e = liste[this._umbenennen.i];
        const alt = e.pfad;
        const neu = elternVon(alt) ? `${elternVon(alt)}/${name}` : name;
        if (neu !== alt && liste.some((x) => x.pfad.toLowerCase() === neu.toLowerCase())) { this._melden(`„${neu}“ gibt es schon.`, true); return; }
        for (const x of liste) {
          if (x.pfad === alt) x.pfad = neu;
          else if (x.pfad.startsWith(`${alt}/`)) x.pfad = neu + x.pfad.slice(alt.length);
        }
        this._umbenennen = null;
      } else if (this._neuerOrdner) {
        const eltern = this._neuerOrdner.eltern;
        const pfad = eltern ? `${eltern}/${name}` : name;
        if (liste.some((x) => x.pfad.toLowerCase() === pfad.toLowerCase())) { this._melden(`„${pfad}“ gibt es schon.`, true); return; }
        const ob = liste.find((x) => x.pfad === eltern);
        liste.push({ pfad, kat: ob?.kat ?? null, unter: null, wahl: true, anzahl: 0, grund: "selbst ergänzt", beispiele: [], eigen: true });
        if (ob) ob.wahl = true;
        this._neuerOrdner = null;
      }
      liste.sort((a, b) => a.pfad.localeCompare(b.pfad, "de"));
      this._render();
    }

    _entfernen(z, i) {
      const liste = this._edit[z];
      const e = liste[i];
      if (!e) return;
      this._edit[z] = liste.filter((x) => x !== e && !x.pfad.startsWith(`${e.pfad}/`));
      this._render();
    }

    async _anlegen(z) {
      const liste = this._edit[z] || [];
      if (!liste.some((e) => e.wahl)) { this._melden("Es ist kein Ordner angehakt.", true); return; }
      await this._dienst("anlegen", { ziel: z, ordner: liste.map((e) => ({ pfad: e.pfad, kat: e.kat ?? null, unter: e.unter ?? null, wahl: !!e.wahl, anzahl: e.anzahl || 0, grund: e.grund || "", beispiele: e.beispiele || [] })) },
        `${this._name(z)}: Struktur wird angelegt …`);
    }

    // ------------------------------------------------------------ Auswahl
    _strukturPfade(z) {
      const s = this._d?.ziele?.[z]?.struktur?.ordner || [];
      return s.map((e) => e.pfad).sort((a, b) => a.localeCompare(b, "de"));
    }

    _knotenVon(z) {
      const liste = this._d?.ziele?.[z]?.bestand?.ordner || [];
      const karte = new Map(liste.map((k) => [k.pfad, k]));
      return { liste, karte };
    }

    _gewaehlterVorfahr(z, pfad) {
      const m = this._sel[z] || new Map();
      if (z === "gmail") return null; // Unterlabels gehen in Gmail nicht mit
      let p = elternVon(pfad);
      while (p) {
        const v = m.get(p);
        if (v) return v.art === "bleibt" ? null : { pfad: p, ...v }; // unter „so lassen“ bleibt ohnehin alles
        p = elternVon(p);
      }
      return null;
    }

    _waehlen(z, pfad, an) {
      const m = this._sel[z] || (this._sel[z] = new Map());
      if (an) {
        const k = this._knotenVon(z).karte.get(pfad);
        const v = k?.vorschlag || {};
        // unter einem gewählten Oberordner hakt man meist an, damit etwas bleibt
        const art = this._gewaehlterVorfahr(z, pfad) ? "bleibt" : v.ziel ? v.art : "je_datei";
        m.set(pfad, { ziel: v.ziel || null, art });
      } else {
        m.delete(pfad);
      }
      this._auswahlSpeichern(z);
      this._render();
    }

    _alleSicheren(z) {
      const m = this._sel[z] || (this._sel[z] = new Map());
      let n = 0;
      for (const k of this._knotenVon(z).liste) {
        if (k.eltern || k.pfad === "." || !k.vorschlag?.ziel || k.vorschlag.sicherheit !== "sicher" || k.genutzt_von?.length || k.dienst) continue;
        if (!m.has(k.pfad)) { m.set(k.pfad, { ziel: k.vorschlag.ziel, art: k.vorschlag.art }); n++; }
      }
      this._auswahlSpeichern(z);
      this._melden(n ? `${mz(n, "Ordner", "Ordner")} mit sicherer Empfehlung angehakt.` : "Keine weiteren Ordner mit sicherer Empfehlung.");
    }

    async _vorschau(z) {
      clearTimeout(this._st?.[z]);
      await this._auswahlSpeichern(z, true);
      this._bestaetigt[z] = false;
      this._offen.add("s2");
      await this._dienst("vorschau", { ziel: z }, "Vorschau wird berechnet …");
    }

    async _aufloesen(z) {
      if (!this._bestaetigt[z]) return;
      this._bestaetigt[z] = false;
      await this._dienst("aufloesen", { ziel: z }, `${this._name(z)}: Auflösen läuft …`);
    }

    async _vorschauUmbau(z) {
      clearTimeout(this._ut?.[z]);
      await this._umbauSpeichern(z, true);
      this._bestaetigt[z] = false;
      this._offen.add("s3");
      await this._dienst("vorschau", { ziel: z, modus: "umbau" }, "Vorschau wird berechnet …");
    }

    async _umbauen(z) {
      if (!this._bestaetigt[z]) return;
      this._bestaetigt[z] = false;
      await this._dienst("umbauen", { ziel: z }, `${this._name(z)}: Umbenennen/Verschieben läuft …`);
    }

    async _vorschauWechsel(z) {
      this._bestaetigt[z] = false;
      this._offen.add("s2");
      await this._dienst("vorschau", { ziel: z, modus: "wechsel" }, "Vorschau wird berechnet …");
    }

    async _wechseln(z) {
      if (!this._bestaetigt[z]) return;
      this._bestaetigt[z] = false;
      const nach = this._d?.ziele?.[z]?.andere_name || "den anderen Bereich";
      await this._dienst("wechseln", { ziel: z }, `${this._name(z)}: Verschieben nach „${nach}“ läuft …`);
    }

    async _vorschauLeer(z) {
      this._bestaetigt[z] = false;
      this._offen.add("s2");
      await this._dienst("vorschau", { ziel: z, modus: "leer" }, "Leere Ordner werden gesucht …");
    }

    async _leerEntfernen(z) {
      if (!this._bestaetigt[z]) return;
      this._bestaetigt[z] = false;
      await this._dienst("leere_entfernen", { ziel: z }, `${this._name(z)}: leere Ordner werden gelöscht …`);
    }

    // Kästchen „Leere Ordner“: suchen (Vorschau), prüfen, löschen
    _leerHtml(z, zd) {
      if (z === "gmail") return "";
      const v = zd.vorschau && zd.vorschau.modus === "leer" ? this._vorschauHtml(z, zd) : "";
      return `<div class="box"><div class="boxkopf"><ha-icon icon="mdi:folder-remove-outline"></ha-icon>Leere Ordner</div>
        <div class="leise">Sucht Ordner ohne eine einzige Datei – auch nicht in Unterordnern. Der Eingang bleibt; leere Ordner der Struktur werden mit gelöscht und ausgetragen, damit die anderen peBs-Integrationen dort nicht mehr nachsehen.</div>
        <div class="knoepfe"><button class="knopf" data-a="vorschau_leer" data-z="${z}" ${zd.job ? "disabled" : ""}><ha-icon icon="mdi:magnify"></ha-icon>Leere Ordner suchen</button></div>
        ${v}</div>`;
    }

    // Kästchen „In den anderen Bereich“: Einträge (von Claude im Chat gesetzt), Vorschau und Ausführen
    _wechselHtml(z, zd) {
      if (z === "gmail" || !zd.andere) return "";
      const liste = zd.wechsel || [];
      const v = zd.vorschau && zd.vorschau.modus === "wechsel" ? this._vorschauHtml(z, zd) : "";
      if (!liste.length && !v) return "";
      const job = !!zd.job;
      const zeilen = liste.slice(0, 50).map((e) => `<li><ha-icon icon="mdi:arrow-right" class="grau"></ha-icon><span style="flex:1">${esc(e.quelle)} <span class="leise">→ ${esc(e.ziel)}</span></span></li>`).join("");
      return `<div class="box"><div class="boxkopf"><ha-icon icon="mdi:folder-arrow-right-outline"></ha-icon>In den anderen Bereich: nach „${esc(zd.andere_name)}“</div>
        <div class="leise">${mz(liste.length, "Eintrag", "Einträge")}, eingetragen von Claude im Chat. Die Vorschau ändert noch nichts. Schon vorhandene Dateien (gleicher Inhalt) kommen hier in den Ordner „_Duplikate“, leer gewordene Ordner werden entfernt, Ordner der Struktur bleiben stehen.</div>
        ${liste.length ? `<details class="mehr" data-k="d:${z}:wechsel" ${this._offen.has(`d:${z}:wechsel`) ? "open" : ""}><summary><ha-icon icon="mdi:chevron-right"></ha-icon>Einträge – ${zahl(liste.length)}</summary><div><ul class="liste">${zeilen}</ul>${liste.length > 50 ? `<div class="leise">… und ${zahl(liste.length - 50)} weitere.</div>` : ""}</div></details>` : ""}
        <div class="knoepfe"><button class="knopf haupt" data-a="vorschau_wechsel" data-z="${z}" ${job || !liste.length ? "disabled" : ""}><ha-icon icon="mdi:clipboard-search-outline"></ha-icon>Vorschau berechnen${liste.length ? ` (${zahl(liste.length)})` : ""}</button></div>
        ${v}</div>`;
    }

    async _protokollLaden(id) {
      try {
        this._protokolle[id] = { laedt: true };
        this._render();
        this._protokolle[id] = await this._hass.callWS({ type: `${DOMAIN}/lauf`, lauf: id });
      } catch (e) {
        this._protokolle[id] = { fehler: e?.message || String(e) };
      }
      this._render();
    }

    // ------------------------------------------------------------ Zeichnen
    // ab 1.19.0: Platz für die Schalter von „peBs Menü-Zahlen“ im Einstellungsbereich hinter dem Zahnrad
    pebsEinstellungenPlatz() { return PebsLeiste.platz(this); }
    get pebsVersion() { return VERSION; } // steht rechts in der Kopfzeile des grünen und des blauen Bereichs

    _render() {
      if (this._mk.halten(() => this._render())) return;
      const fokus = this.shadowRoot.activeElement;
      if (fokus && EINGABEN.includes(fokus.dataset?.a)) return; // nicht beim Tippen stören
      const ziele = Object.keys(this._d?.ziele || {}).filter((z) => !this._config?.ziel || z === this._config.ziel);
      if (!this._tab || (this._tab !== "laeufe" && !ziele.includes(this._tab))) this._tab = ziele[0] || "laeufe";
      const laeufe = (this._d?.laeufe || []).filter((l) => !this._config?.ziel || l.ziel === this._config.ziel);
      const laufend = laeufe.filter((l) => l.status === "laeuft").length;
      const titel = this._config?.titel || "Ordnerstruktur";
      this._plTeile = { reiter: [], allg: [] };
      let inhalt;
      if (this._fehler) inhalt = `<div class="banner fehler"><div class="zeile"><ha-icon icon="mdi:alert-circle-outline"></ha-icon>${esc(this._fehler)}</div></div>`;
      else if (!this._d) inhalt = `<div class="leise">Lädt …</div>`;
      else if (!ziele.length) inhalt = `<div class="leise">Weder Synology Drive noch Gmail eingerichtet – in den Einstellungen der Integration eine WebDAV-Verbindung oder ein IMAP-Postfach wählen.</div>`;
      else inhalt = this._tab === "laeufe" ? this._laeufeHtml(laeufe) : this._zielHtml(this._tab);
      const cz = PebsWeitergeben.claudeJeReiter(this, HERKUNFT, [...ziele, "laeufe"]); // Fragen an Claude je Reiter (ältere ohne Reiter beim ersten)
      const reiter = [...ziele.map((z) => `<button class="${this._tab === z ? "an" : ""}" data-a="tab" data-t="${z}"><ha-icon icon="${ZIEL_ICON[z] || ZIEL_ICON.drive}"></ha-icon>${this._name(z)}${PebsWeitergeben.claudeZahl(this, cz[z])}${this._d?.ziele?.[z]?.job ? ' <ha-icon icon="mdi:progress-clock"></ha-icon>' : ""}</button>`),
        `<button class="${this._tab === "laeufe" ? "an" : ""}" data-a="tab" data-t="laeufe"><ha-icon icon="mdi:format-list-checks"></ha-icon>Läufe <span class="zahl">${zahl(laeufe.length)}${laufend ? " · läuft" : ""}</span>${PebsWeitergeben.claudeZahl(this, cz.laeufe)}</button>`].join("");
      const meldung = (this._meldung ? `<div class="banner ${this._meldung.fehler ? "fehler" : "hinweis"}"><div class="zeile"><ha-icon icon="${this._meldung.fehler ? "mdi:alert-circle-outline" : "mdi:information-outline"}"></ha-icon>${esc(this._meldung.text)}</div></div>` : "")
        + (this._d?.version && this._d.version !== VERSION ? `<div class="banner hinweis"><div class="zeile"><ha-icon icon="mdi:update"></ha-icon>Karte ${esc(VERSION)}, Integration ${esc(this._d.version)} – bitte Home Assistant neu starten bzw. die Seite neu laden.</div></div>` : "");
      const scroll = window.scrollY;
      const fd = fokus?.dataset || {};
      const sel = ["suche", "suche3"].includes(fd.a) ? `input[data-a="${fd.a}"][data-z="${fd.z}"]` : "";
      const marke = sel ? [fokus.selectionStart, fokus.selectionEnd] : null;
      PebsFeld.einsetzen(this.shadowRoot, `<style>${CSS}</style><ha-card>
        <div class="kopf"><ha-icon icon="mdi:folder-sync-outline"></ha-icon><div class="titel">${esc(titel)}</div><span class="version">v${VERSION}</span></div>
        <div class="reiter">${reiter}</div>${meldung}${inhalt}</ha-card>`, sel);
      const hilfe = this._plTeile;
      this._plTeile = null;
      if (!hilfe.allg.length && ziele[0] && this._d && !this._fehler) hilfe.allg.push(this._hilfeAllgemein(ziele[0])); // Reiter „Läufe“: „Allgemein“ trotzdem zeigen
      PebsLeiste.zeichnen(this, hilfe.reiter.length || hilfe.allg.length ? {
        hilfe: () => [[`Zum Reiter „${this._tab === "laeufe" ? "Läufe" : esc(this._name(this._tab))}“`, hilfe.reiter.join("")], ["Allgemein", hilfe.allg.join("")]],
        neu: () => this._render(),
      } : {});
      if (sel) PebsFeld.setzen(this.shadowRoot, this.shadowRoot.querySelector(sel), marke[0], marke[1]);
      if (Math.abs(window.scrollY - scroll) > 2) window.scrollTo(0, scroll);
    }

    // Weitergeben (Kopieren, Teilen, Als Aufgabe, Claude fragen)
    _wg(e, kompakt = false) {
      return PebsWeitergeben.knoepfe(this, { quelle: HERKUNFT, tags: ["Ordnung"], ...e }, { kompakt });
    }

    // Aufklappbarer Block, der beim Neuzeichnen offen bzw. zu bleibt
    _klappe(key, klasse, summary, inhalt) {
      return `<details class="${klasse}" data-k="${key}" ${this._offen.has(key) ? "open" : ""}><summary>${summary}</summary>${inhalt}</details>`;
    }

    /* Kleines Fragezeichen am Abschnitt (ab 1.20.0, Wunsch des Nutzers vom 31.12.2026, gleich in allen peBs-Karten mit
       Abschnitts-Erklärungen): Die Erklärung eines einzelnen Abschnitts steht nicht oben hinter dem großen Fragezeichen,
       sondern hinter einem kleinen grünen Fragezeichen rechts in der Überschrift des Abschnitts. Liefert { knopf, text }:
       knopf gehört in die Überschrift, text direkt darunter. Tippen öffnet und schließt ohne Neuzeichnen; was offen ist,
       bleibt beim Neuzeichnen offen (_hkOffen). */
    _hilfeK(key, titel, punkte, nachsatz = "") {
      const liste = (punkte || []).filter(Boolean);
      if (!liste.length && !nachsatz) return { knopf: "", text: "" };
      if (!this._hkOffen) {
        this._hkOffen = new Set();
        (this.shadowRoot || this).addEventListener("click", (ev) => {
          const b = ev.target && ev.target.closest ? ev.target.closest("[data-hk]") : null;
          if (!b) return;
          ev.preventDefault();
          ev.stopPropagation();
          const k = b.dataset.hk, auf = !this._hkOffen.has(k), wurzel = this.shadowRoot || this;
          if (auf) this._hkOffen.add(k); else this._hkOffen.delete(k);
          wurzel.querySelectorAll(".hk-knopf").forEach((x) => {
            if (x.dataset.hk !== k) return;
            x.classList.toggle("an", auf);
            x.setAttribute("aria-expanded", String(auf));
            const i = x.querySelector("ha-icon");
            if (i) i.setAttribute("icon", auf ? "mdi:help-circle" : "mdi:help-circle-outline");
          });
          wurzel.querySelectorAll(".hk-text").forEach((x) => { if (x.dataset.hkText === k) x.hidden = !auf; });
        }, true);
      }
      const auf = this._hkOffen.has(String(key));
      const k = String(key).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
      const knopf = `<button type="button" class="hk-knopf${auf ? " an" : ""}" data-hk="${k}" aria-expanded="${auf}" aria-label="Erklärung: ${titel}" title="Erklärung: ${titel}"><ha-icon icon="${auf ? "mdi:help-circle" : "mdi:help-circle-outline"}"></ha-icon></button>`;
      const text = `<div class="hk-text" data-hk-text="${k}"${auf ? "" : " hidden"}><div class="hk-inhalt"><ul>${liste.map((p) => `<li>${p}</li>`).join("")}</ul>${nachsatz ? `<p>${nachsatz}</p>` : ""}</div><button type="button" class="hk-zu" data-hk="${k}"><ha-icon icon="mdi:chevron-up"></ha-icon>Zuklappen</button></div>`;
      return { knopf, text };
    }

    _hilfe(key, titel, punkte, nachsatz = "") {
      const html = this._klappe(`h:${key}`, "hilfe", `<ha-icon icon="mdi:help-circle-outline"></ha-icon>${titel}<ha-icon class="pfeil" icon="mdi:chevron-down"></ha-icon>`,
        `<div class="hilfe-text"><ul>${punkte.map((x) => `<li>${x}</li>`).join("")}</ul>${nachsatz ? `<p>${nachsatz}</p>` : ""}</div>`);
      // ab 1.19.0: Erklärungen stehen hinter dem Fragezeichen über der Karte – beim Zeichnen sammeln statt ausgeben
      if (this._plTeile) { this._plTeile[String(key).startsWith("allgemein") ? "allg" : "reiter"].push(html); return ""; }
      return html;
    }

    _hilfeAllgemein(z) {
      const gmail = z === "gmail";
      const punkte = [
        "<b>Kleines Fragezeichen am Abschnitt (neu in 1.20):</b> Die Erklärung zu einem einzelnen Abschnitt steht jetzt direkt dort – hinter dem kleinen grünen <b>Fragezeichen</b> rechts in seiner Überschrift (bei „1 · Neue Struktur“, „2 · Vorhandenes auflösen“ und „3 · … umbenennen oder verschieben“, sobald der Abschnitt aufgeklappt ist). Tippen öffnet sie grün umrandet direkt darunter, ein zweiter Tipp oder „Zuklappen“ schließt sie. Das große Fragezeichen über der Karte erklärt weiter die Karte als Ganzes.",
        "<b>Fragezeichen und Zahnrad (neu in 1.19):</b> Alle Erklärungen stehen jetzt hinter dem <b>Fragezeichen</b> rechts über der Karte – immer nur die zu dem, was gerade offen ist, und darunter „Allgemein“. Das <b>Zahnrad</b> daneben öffnet die Einstellungen; bei dieser Karte sind das die Schalter „Im Menü mitzählen“. Nur die beiden Zeichen öffnen. Der Bereich geht direkt darunter auf (Erklärungen grün, Einstellungen blau umrandet) und lässt sich oben und unten über die Zeile mit dem Pfeil schließen.",
        "<b>Auf- und Zuklappen (neu in 1.19):</b> Jede aufklappbare Zeile zeigt rechts einen Doppelpfeil und reagiert auf ganzer Breite. Ist sie offen, steht an ihrem Ende die Zeile „Zuklappen“; ein Tipp auf die offene Überschrift schließt sie ebenfalls. Neu in 1.19.1: Aufklappbare Zeilen sind hinterlegt (zugeklappt grau, offen hellgrün bzw. in den Einstellungen hellblau) und schmaler, in den Einstellungen gibt es keine Trennlinien und Leerräume mehr vor den Überschriften, und die Versionsnummer steht rechts in der Kopfzeile neben dem Pfeil.",
        "<b>Ohne dein OK ändert sich nichts.</b> Einlesen, Überlegen und Vorschau lesen nur. Geändert wird erst mit „OK – Struktur anlegen“, „Jetzt auflösen“ oder „Jetzt umbenennen/verschieben“.",
        "Die Karte hat drei getrennte Punkte: <b>1</b> neue Struktur überlegen und anlegen, <b>2</b> vorhandene " + (gmail ? "Labels" : "Ordner") + " darin auflösen, <b>3</b> einzelne " + (gmail ? "Labels" : "Ordner") + " umbenennen oder verschieben – auch ganz ohne neue Struktur.",
      ];
      if (gmail) {
        punkte.push(
          "Mails werden zwischen Labels umsortiert, nicht kopiert, und bleiben immer in „Alle Nachrichten“.",
          "Doppelte Mails (gleiche Message-ID) kommen in den Papierkorb – Gmail leert ihn nach 30 Tagen. Leere alte Labels werden gelöscht.",
          "<b>Gmail-Filter</b>, die ein altes Label setzen, danach auf das neue Label umstellen – sonst legt Gmail das alte Label bei neuen Mails wieder an.",
        );
      } else {
        punkte.push(
          "Es wird verschoben, nicht kopiert, und nichts überschrieben: Gleiche Namen mit anderem Inhalt bekommen „ (2)“ angehängt.",
          "<b>Duplikate</b> (gleicher Inhalt, per Prüfsumme erkannt) kommen in den Ordner „_Duplikate/&lt;Datum Uhrzeit&gt;“. Endgültig gelöscht werden sie erst, wenn du es unter „Läufe“ willst.",
          "Gelöscht werden nur alte Ordner, die danach leer sind – Systemreste wie .DS_Store oder Thumbs.db zählen nicht.",
          "<b>„genutzt von …“</b>: Eine andere Integration hat den Ordner in ihren Einstellungen – nach dem Verschieben dort den neuen Pfad eintragen. <b>„Dienstordner?“</b>: Der Name klingt nach einem Ordner, den ein Dienst nutzt (Paperless, Docker, Immich …) – den besser so lassen.",
          "<b>Zwei Drive-Bereiche (neu in 1.8):</b> „Meine Dateien“ (dein eigener Drive-Ordner) und ein zweiter Ordner, z. B. ein gemeinsamer Ordner der Familie, haben je einen eigenen Reiter – mit eigener Struktur, eigener Auswahl, eigener Vorschau und eigenen Läufen. Verschoben wird immer nur innerhalb eines Bereichs. Den zweiten Ordner trägst du in den Einstellungen der Integration ein (leer = aus).",
          "<b>Ablageorte für die anderen peBs-Integrationen (neu in 1.8):</b> Assistent, Kontoauszüge, Versicherungen, Krankenkasse sowie Strom & Wasser fragen hier nach, wo der Eingang und die Ordner zu ihrem Thema liegen – in beiden Bereichen (z. B. „02 Versicherungen“). Grundlage ist die angelegte Struktur. <b>Neu in 1.9:</b> Hat ein Bereich noch keine (z. B. ein gemeinsamer Ordner vor dem Aufräumen), nennt sie dort die vorhandenen Ordner, die sie einem Thema sicher oder wahrscheinlich zuordnet (Stand des letzten Einlesens) – so lesen die anderen Integrationen den Bereich schon vorher mit; Ordner mit unklarem Inhalt bleiben außen vor. Benennst oder verschiebst du einen ihrer Ordner unter Punkt 3, ziehen sie von selbst mit, auch beim Rückgängigmachen. Ordner, die du außerhalb von Home Assistant umbenennst, findet sie erst nach neuem Anlegen bzw. Einlesen.",
        );
      }
      punkte.push(
        "Jeder Lauf steht unter „Läufe“ und lässt sich dort rückgängig machen.",
        "<b>Markieren und kopieren:</b> Texte und Zahlen lange antippen (Handy, Tablet) oder mit der Maus ziehen bzw. doppelt klicken – dann wie gewohnt kopieren. Solange etwas markiert ist, aktualisiert sich die Karte nicht, damit die Markierung bleibt; danach holt sie es nach.",
        "<b>Auswahllisten von A bis Z (neu in 1.18):</b> Auswahllisten mit Namen – zum Beispiel Personen, Kategorien, Konten oder Gruppen – sind alphabetisch sortiert, ebenso die Vorschläge, die beim Tippen in einem Feld erscheinen. Umlaute stehen bei ihrem Grundbuchstaben (Ä bei A), Groß- und Kleinschreibung spielt keine Rolle. Einträge wie „alle“, „automatisch“ oder „bitte wählen“ bleiben oben, ein Eintrag zum Neuanlegen bleibt unten. Listen mit eigener Reihenfolge – Zeiträume, Jahre, Sortierung, Zustand, Einheiten – bleiben, wie sie sind.",
        "<b>✕ zum Leeren:</b> Steht in einem Such- oder Eingabefeld etwas, zeigt es rechts ein ✕ – in Suchfeldern immer, in den anderen Feldern, während du darin schreibst (am Rechner auch beim Darüberfahren). Ein Tipp darauf leert das Feld; ein Suchfeld leert sich, ohne dass die Tastatur aufgeht. Strg+Z holt den Text gleich danach zurück. Datum und Uhrzeit haben kein ✕.",
        "<b>Fragen an Claude als orange Zahl (neu in 1.17):</b> Fragst du Claude unter einem Vorschlag, einer Vorschau oder einem Lauf, steht eine orange Zahl mit Sprechblase am Reiter, an dem du gefragt hast, an der Vorschau bzw. am Lauf und am Knopf „Claude fragen“ – vom Absenden, bis du die Antwort gesehen hast. Links im Menü zählt sie unter „Fragen an Claude“ (peBs Menü-Zahlen, ausgeschaltet grau).",
        "<b>Zuletzt aktualisiert (neu in 1.16):</b> Beim ⟳ steht immer mit Datum und Uhrzeit, wann die Daten zuletzt geholt wurden. Drückst du darauf, dreht es sich, bis es fertig ist – danach steht dort die neue Zeit.",
        "<b>Einlesen:</b> Drückst du „Vorhandenes einlesen“ bzw. „Neu einlesen“, dreht sich das ⟳ und ein Lichtstreifen läuft über den Knopf („Wird eingelesen …“), bis das Einlesen im Hintergrund fertig ist. Danach steht dort kurz „Eingelesen“ mit ✓ (grün) – klappt es nicht, „Nicht eingelesen“ (rot) mit dem Grund. Läuft das Einlesen schon, dreht sich der Knopf ebenfalls.",
        `<b>Weitergeben und fragen:</b> Unter dem Vorschlag bzw. der angelegten Struktur, den Empfehlungen für Vorhandenes, jeder Vorschau und jedem aufgeklappten Lauf stehen <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b>. Teilen schickt den Text an eine App (in der Android-App von Home Assistant „Teilen mit …“, dort „Nur einmal“ wählen), Als Aufgabe öffnet das Formular von peBs Familienaufgaben vorausgefüllt (Tag #Ordnung, danach steht dort „Als Aufgabe angelegt: …“ mit Link – auf jedem Gerät, erledigte mit „erledigt“ dahinter), Claude fragen schickt die Frage samt Text an den peBs Assistenten – die Antwort steht darunter. Claude antwortet dort nur; geändert wird weiter nichts ohne dein OK. Dabei gehen ${gmail ? "Labelnamen" : "Ordnernamen"} an Claude – nur, wenn du fragst. Unter der letzten Antwort von Claude steht <b>Antworten</b> (neu in 1.15): Das Feld öffnet sich genau dort, und Claude sieht beim Antworten seine Antwort davor.`,
        "<b>Ansicht bleibt stehen (neu in 1.14):</b> Was du antippst, bleibt an seiner Stelle auf dem Bildschirm – auch wenn die Karte neu zeichnet oder kurz lädt. Verschwindet es (etwa weil es erledigt ist), rückt das Nächste an seinen Platz. Aufgeklapptes rollt nur so weit ins Bild, dass sein Anfang zu sehen ist – nie mehr von selbst ganz nach oben. Sobald du selbst rollst, hält die Karte nichts mehr fest.",
        "Nach einem Update der Integration die Seite bzw. die App einmal neu laden. Oben rechts steht die Version der Karte.",
      );
      return this._hilfe(`allgemein:${z}`, "Wichtig zu wissen", punkte);
    }

    _hilfePunkt1(z) {
      const gmail = z === "gmail";
      return this._hilfeK(`p1:${z}`, "1 · Neue Struktur – so funktioniert's", [
        `„Struktur neu überlegen“ liest ${gmail ? "alle Labels und eine Stichprobe der neuesten Mails (Absender, Betreff)" : "alle Ordner und Dateinamen"} und schlägt daraus eine Struktur vor – direkt in Home Assistant, ohne KI-Dienst und ohne Kosten.`,
        `Hauptbereiche für den Haushalt kommen immer, ${gmail ? "Unterlabels" : "Unterordner"} und weitere Bereiche nur, wenn dein Bestand dafür spricht – Steuern zum Beispiel nach Jahren.`,
        `Häkchen weg = wird nicht angelegt. Stift = umbenennen. Plus = ${gmail ? "Unterlabel" : "Unterordner"} ergänzen. „Änderungen verwerfen“ holt den ursprünglichen Vorschlag zurück.`,
        `„OK – Struktur anlegen“ legt nur die ${gmail ? "Labels" : "Ordner"} an, verschoben wird dabei nichts. Was es schon gibt, bleibt, wie es ist. Rückgängig machen löscht die angelegten wieder, solange sie leer sind.`,
        "Ein neuer Vorschlag ändert an der angelegten Struktur nichts, bis du wieder OK gibst.",
        "Soll der Vorschlag anders aussehen, sag es Claude im Chat – Claude kann ihn überarbeitet eintragen (Dienst „vorschlag_setzen“).",
        "Unter dem Vorschlag bzw. der angelegten Struktur: <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b> – z. B. „Passt das zu meinen Ordnern?“ an Claude (Claude antwortet nur, eingetragen wird nichts).",
      ]);
    }

    _hilfePunkt2(z) {
      const gmail = z === "gmail";
      if (gmail) {
        return this._hilfeK(`p2:${z}`, "2 · Vorhandenes auflösen – so funktioniert's", [
          "Hier stehen alle Labels außerhalb der neuen Struktur, jedes mit Empfehlung (sicher, wahrscheinlich oder unklar) und Begründung. Anhaken, was aufgelöst werden soll – Art und Ziel lassen sich ändern.",
          "<b>Inhalt übernehmen</b>: Die Mails bekommen das Ziel-Label statt des alten.",
          "<b>Als Unterordner</b>: Das Label wandert mit seinem Namen unter das Ziel.",
          "<b>Jede Mail einzeln</b>: Jede Mail wird nach Absender und Betreff eingeordnet; Unklares kommt nach „Sonstiges/&lt;Label&gt;“.",
          "<b>So lassen – nichts ändern</b>: Das Label bleibt, wie und wo es ist.",
          "<b>Ziel</b>: ein Label der neuen Struktur oder „Anderes oder neues Label …“ – Namen eintippen, vorhandene Labels werden vorgeschlagen. Gibt es das Label noch nicht, wird es angelegt.",
          "Unterlabels bleiben, solange du sie nicht selbst anhakst. Zugeklappte Labels zeigen, wie viel darin angehakt ist.",
          "„Alle sicheren Empfehlungen anhaken“ hakt nur oberste Labels mit sicherer Empfehlung an.",
          "<b>Vorschau berechnen</b> liest die Auswahl frisch ein, sucht doppelte Mails und zeigt, was passiert. Sie gilt eine Stunde und nur für genau diese Auswahl. Erst nach dem Häkchen „Ich habe die Vorschau geprüft“ geht „Jetzt auflösen“.",
          "Unter der Liste (Empfehlungen der obersten Labels) und unter der Vorschau: <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b>.",
        ]);
      }
      return this._hilfeK(`p2:${z}`, "2 · Vorhandenes auflösen – so funktioniert's", [
        "Hier stehen alle Ordner außerhalb der neuen Struktur, jeder mit Empfehlung (sicher, wahrscheinlich oder unklar) und Begründung. Anhaken, was aufgelöst werden soll – Art und Ziel lassen sich ändern.",
        "<b>Inhalt übernehmen</b>: Der Inhalt kommt direkt ins Ziel. Was eindeutig in einen Unterordner des Ziels gehört, landet dort.",
        "<b>Als Unterordner</b>: Der Ordner wandert mit seinem Namen ins Ziel, zum Beispiel „AXA“ → „02 Versicherungen/AXA“.",
        "<b>Jede Datei einzeln</b>: Jede Datei und jeder Unterordner wird für sich eingeordnet; Unklares kommt nach „00 Eingang/_Unsortiert/&lt;Ordnername&gt;“. Nicht für Programmordner (etwa portable Programme) – die würden zerlegt.",
        "<b>Warum „_Unsortiert“?</b> „00 Eingang“ ist der Import-Ordner von peBs Assistent (in dem Bereich, den du dort eingestellt hast): Was du dort hineinlegst, importiert er und gibt es weiter (Finanzguru-Exporte an Kontoauszüge, Belege nach Paperless …). Ordner mit „_“ vorne lässt er liegen – so landet Unklares im Eingang, ohne als neues Dokument importiert zu werden. Im anderen Bereich ist „00 Eingang/_Unsortiert“ einfach der Platz für Unklares.",
        "<b>So lassen – nichts ändern</b>: Der Ordner bleibt, wie und wo er ist, auch wenn du seinen Oberordner auflöst. Hakst du einen Unterordner eines schon gewählten Ordners an, steht er gleich auf „so lassen“.",
        "<b>Ziel</b>: ein Ordner der neuen Struktur oder „Anderer oder neuer Ordner …“ – Pfad eintippen, zum Beispiel „06 Technik/Programme“. Beim Tippen werden vorhandene Ordner vorgeschlagen; gibt es den Ordner noch nicht, wird er angelegt.",
        "Unterordner gehen mit, wenn du den Oberordner wählst. Zugeklappte Ordner zeigen, wie viel darin angehakt ist.",
        "„Alle sicheren Empfehlungen anhaken“ hakt nur oberste Ordner mit sicherer Empfehlung an.",
        "<b>Vorschau berechnen</b> liest die Auswahl frisch ein, prüft auf Duplikate und zeigt, was passiert. Sie gilt eine Stunde und nur für genau diese Auswahl. Erst nach dem Häkchen „Ich habe die Vorschau geprüft“ geht „Jetzt auflösen“.",
        "<b>Leere Ordner entfernen (neu in 1.11):</b> Unter „Vorhandenes auflösen“ sucht „Leere Ordner suchen“ alle Ordner ohne eine einzige Datei (auch nicht in Unterordnern). Du prüfst die Liste, setzt den Haken und löschst sie. Der Eingang und der Import-Ordner von peBs Assistent bleiben immer; leere Ordner der Struktur werden mit gelöscht und aus der Struktur ausgetragen – die anderen peBs-Integrationen sehen dort dann nicht mehr nach. Der Lauf lässt sich rückgängig machen (die Ordner entstehen neu und werden wieder eingetragen). Ab 1.12 lässt sich die Suche auf bestimmte Ordner beschränken (Dienst „vorschau“ mit Modus „leer“ und „ordner“ – z. B. wenn Claude im Chat nur die durch einen Umzug leer gewordenen Ordner entfernt); die Vorschau zeigt dann „nur in: …“.",
        "<b>Einzelne Dateien löschen (neu in 1.13):</b> Nur über Claude im Chat und nur nach deinem ausdrücklichen OK – etwa für ungeschützte Passwort-Listen oder Bildschirmfotos mit Passwörtern (Dienst „dateien_loeschen“). Gelöscht werden nur Dateien, nie Ordner, und nur, was beim letzten Einlesen als Datei da war. Gelöschtes landet im Papierkorb der NAS, wenn er für den Ordner eingeschaltet ist; „Rückgängig“ gibt es dafür nicht. Der Lauf steht in den Läufen.",
        "<b>peBs Assistent bleibt aktuell (neu in 1.11):</b> Nach jedem Lauf, der Dateien verschiebt (Auflösen, Umbenennen/Verschieben, in den anderen Bereich, Rückgängig), meldet die Integration die neuen Wege an peBs Assistent (Dienst „pfade_umziehen“). Seine Dokumente zeigen dann auf den neuen Ort; bei Duplikaten auf die Datei, die behalten wurde.",
        "<b>In den anderen Bereich verschieben (neu in 1.10):</b> Claude kann im Chat Dateien und Ordner eintragen, die in den anderen Drive-Bereich wandern sollen – z. B. Haushaltsdokumente aus „Meine Dateien“ in den gemeinsamen Ordner (Dienst „wechsel_setzen“). Das Kästchen „In den anderen Bereich“ unter „Vorhandenes auflösen“ zeigt die Einträge; du berechnest die Vorschau, prüfst sie und startest „Jetzt … verschieben“ selbst. Schon vorhandene Dateien (gleicher Inhalt) kommen in den Ordner „_Duplikate“ des Bereichs, aus dem verschoben wird, leer gewordene Ordner werden entfernt, Ordner der Struktur bleiben stehen. Der Lauf steht in den Läufen und lässt sich rückgängig machen.",
        "<b>Von Claude einordnen lassen (neu in 1.8):</b> Sag Claude im Chat, dass es einordnen soll. Claude liest Ordner- und Dateinamen über Home Assistant (Dienste „daten“ und „dateien“), setzt je Ordner Art und Ziel und für einzelne Dateien ein festes Ziel – zu erkennen an „… mit festem Ziel“. Feste Ziele gelten vor der Empfehlung, auch wenn der Ordner sonst als Ganzes wandert. Du prüfst die Vorschau und startest „Jetzt auflösen“ selbst. „Feste Ziele verwerfen“ nimmt sie für einen Ordner wieder heraus; änderst du Art oder Ziel, bleiben sie.",
        "Unter der Liste (Empfehlungen der obersten Ordner) und unter der Vorschau: <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b>.",
      ]);
    }

    _hilfePunkt3(z) {
      const gmail = z === "gmail";
      const [wort, worte] = gmail ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      return this._hilfeK(`p3:${z}`, `3 · ${worte} umbenennen oder verschieben – so funktioniert's`, [
        `Unabhängig von der neuen Struktur: einen oder mehrere ${worte} anhaken und einen neuen Namen und/oder Ort eintragen. Ort leer heißt „bleibt, wo ${gmail ? "es" : "er"} ist“, „/“ heißt „oberste Ebene“. Beim Tippen werden vorhandene ${worte} vorgeschlagen.`,
        `Unter jedem angehakten ${wort} steht, was passiert: umbenennen, verschieben, beides oder zusammenführen – und ob ${gmail ? "ein Label" : "ein Ordner"} neu angelegt wird.`,
        `Mit „Für alle übernehmen“ bekommen alle angehakten ${worte} auf einmal denselben Ort.`,
        gmail
          ? "Fehlende Oberlabels werden angelegt. Gibt es das Ziel schon, werden beide Labels zusammengelegt; doppelte Mails kommen in den Papierkorb."
          : "Fehlende Oberordner werden angelegt. Gibt es das Ziel schon, werden beide Ordner zusammengelegt; doppelte Dateien kommen in den Ordner „_Duplikate“, gleiche Namen mit anderem Inhalt bekommen „ (2)“.",
        gmail
          ? "Ein Label wird mit seinen Unterlabels umbenannt; die Mails behalten es unter dem neuen Namen. Gmail-Filter mit dem alten Namen danach prüfen."
          : "Ein Ordner wandert immer mit allem, was darin ist. Verschoben wird, nicht kopiert.",
        `Unter der Vorschau: <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b>.`,
        `Punkt 3 hat eine eigene Vorschau und den Knopf „Jetzt umbenennen/verschieben“. Jeder Lauf erscheint unter „Läufe“ und lässt sich rückgängig machen.${gmail ? "" : " Nutzt eine andere Integration einen Ordner, den du verschiebst, steht das in der Vorschau – dort danach den neuen Pfad eintragen."}`,
      ]);
    }

    _hilfeLaeufe() {
      return this._hilfe("laeufe", "So funktioniert's", [
        "Hier steht jeder Lauf – Struktur überlegt, angelegt, aufgelöst, umbenannt/verschoben, rückgängig gemacht, Duplikate gelöscht – mit Ergebnis und Protokoll. Antippen klappt ihn auf.",
        "<b>Rückgängig machen</b> dreht einen Lauf anhand seines Protokolls zurück, auch einen abgebrochenen: Verschobenes wandert zurück, aufgelöste Ordner bzw. Labels entstehen neu, aussortierte Duplikate kommen zurück, angelegte leere Ordner verschwinden.",
        "Gab es danach weitere Läufe, am besten die neueren zuerst zurückdrehen – sonst kann etwas im Weg sein; das steht dann im Protokoll.",
        "<b>Duplikate endgültig löschen</b> (Drive) löscht den Duplikate-Ordner eines Laufs; er landet im Papierkorb der NAS, falls der eingeschaltet ist. Danach kommen diese Duplikate auch mit „Rückgängig“ nicht mehr zurück.",
        "Gmail: Doppelte Mails liegen 30 Tage im Gmail-Papierkorb.",
        "Oben lässt sich die Liste auf Drive oder Gmail beschränken.",
        "Unter jedem aufgeklappten Lauf: <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b> – z. B. das Ergebnis teilen oder als Aufgabe „Gmail-Filter umstellen“ anlegen.",
      ]);
    }

    _abschnitt(key, icon, titel, zusatz, inhalt, hk = null) {
      const offen = this._offen.has(key);
      if (hk && offen) inhalt = hk.text + inhalt; // kleines Fragezeichen (ab 1.20.0): nur am offenen Abschnitt
      return `<div class="abschnitt"><div class="ueberschrift" data-a="auf" data-k="${key}"><ha-icon icon="${icon}"></ha-icon><span class="t">${titel}</span>${zusatz ? `<span class="zusatz">${zusatz}</span>` : ""}${hk && offen ? hk.knopf : ""}<ha-icon class="pfeil" icon="${offen ? ICON_AUF : ICON_ZU}"></ha-icon></div>${offen ? `<div class="inhalt">${inhalt}</div>` : ""}</div>`;
    }

    _jobHtml(z, job) {
      const proz = job.gesamt ? Math.round((100 * job.fertig) / job.gesamt) : null;
      return `<div class="banner job" data-ziel="${z}"><div class="zeile"><ha-icon icon="mdi:progress-clock" style="color:var(--primary-color)"></ha-icon><b>${esc(job.titel)}</b><span class="leise">seit ${esc(zeit(job.start))}</span><span style="flex:1"></span><button class="knopf klein gefahr" data-a="abbrechen" data-z="${z}"><ha-icon icon="mdi:stop-circle-outline"></ha-icon>Abbrechen</button></div>
        <div class="leise schritt">${esc(this._schrittText(job))}</div><div class="balken${proz === null ? " unbestimmt" : ""}"><div style="width:${proz ?? 30}%"></div></div></div>`;
    }

    _zielHtml(z) {
      const zd = this._d.ziele[z];
      const teile = [];
      teile.push(`<div class="leise">${esc(zd.konto || "")}${zd.wurzel ? ` · Ordner ${esc(zd.wurzel)}` : ""}</div>`);
      teile.push(this._hilfeAllgemein(z));
      if (zd.job) teile.push(this._jobHtml(z, zd.job));
      if (zd.fehler) teile.push(`<div class="banner fehler"><div class="zeile"><ha-icon icon="mdi:alert-circle-outline"></ha-icon>${esc(zd.fehler)}</div></div>`);
      const v = zd.vorschlag;
      const s = zd.struktur;
      const gmail = z === "gmail";
      const offenerVorschlag = v && !v.angenommen;
      const n = (this._edit[z] || []).filter((e) => e.wahl).length;
      const [eins, viele] = gmail ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      teile.push(this._abschnitt("s1", "mdi:file-tree-outline", "1 · Neue Struktur",
        offenerVorschlag ? `Vorschlag · ${mz(n, eins, viele)} angehakt` : s ? `angelegt am ${zeit(s.angelegt)}` : "noch nichts überlegt",
        this._vorschlagHtml(z, zd), this._hilfePunkt1(z)));
      const sel = [...(this._sel[z] || new Map()).values()];
      const aktiv = sel.filter((x) => x.art !== "bleibt").length;
      const bleibt = sel.length - aktiv;
      const vorschau = zd.vorschau ? (zd.vorschau.modus || "aufloesen") : null;
      teile.push(this._abschnitt("s2", "mdi:folder-move-outline", "2 · Vorhandenes auflösen",
        s ? `${mz(aktiv, eins, viele)} ausgewählt${bleibt ? ` · ${zahl(bleibt)} bleibt` : ""}${vorschau === "aufloesen" ? " · Vorschau da" : ""}` : "erst nach dem Anlegen",
        this._bestandHtml(z, zd), this._hilfePunkt2(z)));
      const auftraege = this._umbauListe(z).length;
      teile.push(this._abschnitt("s3", "mdi:folder-swap-outline", `3 · ${gmail ? "Labels" : "Ordner"} umbenennen oder verschieben`,
        `${auftraege ? mz(auftraege, "Auftrag", "Aufträge") : "unabhängig von der neuen Struktur"}${vorschau === "umbau" ? " · Vorschau da" : ""}`,
        this._umbauHtml(z, zd), this._hilfePunkt3(z)));
      const pfade = [...new Set([...(zd.bestand?.alle || []).map((o) => o.pfad), ...this._strukturPfade(z)])].sort((a, b) => a.localeCompare(b, "de")).slice(0, 3000);
      teile.push(`<datalist id="ordner-${z}">${pfade.map((x) => `<option value="${esc(x)}"></option>`).join("")}</datalist>`);
      return teile.join("");
    }

    _baumHtml(z, liste, bearbeiten) {
      const wort = z === "gmail" ? "Mails" : "Dateien";
      const zeilen = [];
      const sichtbar = (pfad) => {
        let p = elternVon(pfad);
        while (p) { if (this._zu.has(`v:${z}:${p}`)) return false; p = elternVon(p); }
        return true;
      };
      liste.forEach((e, i) => {
        if (!sichtbar(e.pfad)) return;
        const tiefe = e.pfad.split("/").length - 1;
        const kinder = liste.some((x) => x.pfad.startsWith(`${e.pfad}/`));
        const k = `v:${z}:${e.pfad}`;
        const offen = !this._zu.has(k);
        const imUmbenennen = this._umbenennen && this._umbenennen.z === z && this._umbenennen.i === i;
        const name = imUmbenennen ? `<input type="text" data-a="namefeld" data-z="${z}" value="${esc(blatt(e.pfad))}">`
          : `<span>${esc(blatt(e.pfad))}</span>${e.vorhanden ? '<span class="marke">gibt es schon</span>' : bearbeiten ? '<span class="marke neu">neu</span>' : ""}${e.anzahl ? `<span class="marke">${mz(e.anzahl, z === "gmail" ? "Mail" : "Datei", wort)}</span>` : ""}`;
        const werkzeug = bearbeiten && !imUmbenennen ? `<span class="werkzeug"><button title="Umbenennen" data-a="umbenennen" data-z="${z}" data-i="${i}"><ha-icon icon="mdi:pencil-outline"></ha-icon></button><button title="${z === "gmail" ? "Unterlabel" : "Unterordner"} ergänzen" data-a="unterordner" data-z="${z}" data-p="${esc(e.pfad)}"><ha-icon icon="mdi:folder-plus-outline"></ha-icon></button>${e.eigen ? `<button title="Entfernen" data-a="entfernen" data-z="${z}" data-i="${i}"><ha-icon icon="mdi:close"></ha-icon></button>` : ""}</span>` : "";
        zeilen.push(`<div class="knoten${bearbeiten && !e.wahl ? " aus" : ""}">
          <span class="einzug" style="width:${tiefe * 18}px"></span>
          ${kinder ? `<button class="auf${offen ? " offen" : ""}" data-a="zuklappen" data-k="${k}"><ha-icon icon="mdi:chevron-right"></ha-icon></button>` : '<span class="platz"></span>'}
          ${bearbeiten ? `<input type="checkbox" data-a="wahl" data-z="${z}" data-i="${i}" ${e.wahl ? "checked" : ""}>` : ""}
          <div class="mitte"><div class="name"><ha-icon icon="${e.icon || (tiefe ? "mdi:folder-outline" : "mdi:folder")}"></ha-icon>${name}</div>
          ${bearbeiten && e.grund ? `<div class="grund">${esc(e.grund)}</div>` : ""}</div>${werkzeug}</div>`);
        if (this._neuerOrdner && this._neuerOrdner.z === z && this._neuerOrdner.eltern === e.pfad) zeilen.push(this._neuZeile(z, tiefe + 1));
      });
      if (this._neuerOrdner && this._neuerOrdner.z === z && !this._neuerOrdner.eltern) zeilen.push(this._neuZeile(z, 0));
      return `<div class="baum">${zeilen.join("")}</div>`;
    }

    _neuZeile(z, tiefe) {
      return `<div class="knoten"><span class="einzug" style="width:${tiefe * 18}px"></span><span class="platz"></span><div class="mitte"><input type="text" data-a="namefeld" data-z="${z}" placeholder="Name – Eingabe übernimmt, Esc bricht ab"></div></div>`;
    }

    _vorschlagHtml(z, zd) {
      const v = zd.vorschlag;
      const s = zd.struktur;
      const job = !!zd.job;
      const [eins, viele] = z === "gmail" ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      if (!v && !s) {
        return `<div class="leise">Ich lese alle ${z === "gmail" ? "Labels und eine Stichprobe deiner Mails" : "Ordner und Dateinamen"} ein und überlege daraus eine übersichtliche Struktur. Angelegt wird erst nach deinem OK.</div>
          <div class="knoepfe"><button class="knopf haupt" data-a="ueberlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:lightbulb-on-outline"></ha-icon>Struktur neu überlegen</button></div>`;
      }
      if (v && !v.angenommen) {
        const liste = this._edit[z] || [];
        const neu = liste.filter((e) => e.wahl && !e.vorhanden).length;
        const gewaehlt = liste.filter((e) => e.wahl);
        const wg = this._wg({ id: `${z}:vorschlag`, titel: `${this._name(z)}: Vorschlag für die neue Struktur`,
          text: PebsWeitergeben.text(`Vorschlag vom ${zeit(v.erstellt)}: ${mz(gewaehlt.length, eins, viele)}, ${zahl(neu)} davon neu`,
            gewaehlt.map((e) => `${e.pfad}${e.vorhanden ? " (gibt es schon)" : " (neu)"}${e.grund ? ` – ${e.grund}` : ""}`)) });
        return `<div class="leise">Vorschlag vom ${esc(zeit(v.erstellt))}${v.von_hand ? " (von Hand gesetzt)" : ""}: ${mz(liste.filter((e) => e.wahl).length, eins, viele)} angehakt, ${zahl(neu)} davon neu. Häkchen weg = wird nicht angelegt; Stift = umbenennen; Plus = ${z === "gmail" ? "Unterlabel" : "Unterordner"} ergänzen.${s ? " Die bisher angelegte Struktur bleibt, bis du OK gibst." : ""}</div>
          ${this._baumHtml(z, liste, true)}${wg}
          <div class="knoepfe"><button class="knopf klein" data-a="unterordner" data-z="${z}" data-p=""><ha-icon icon="mdi:folder-plus-outline"></ha-icon>${z === "gmail" ? "Label" : "Hauptordner"} ergänzen</button><button class="knopf klein" data-a="zuruecksetzen" data-z="${z}"><ha-icon icon="mdi:restore"></ha-icon>Änderungen verwerfen</button></div>
          <div class="knoepfe"><button class="knopf haupt" data-a="anlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:check-bold"></ha-icon>OK – Struktur anlegen</button><button class="knopf" data-a="ueberlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Neu überlegen</button></div>`;
      }
      const liste = (s?.ordner || []).slice().sort((a, b) => a.pfad.localeCompare(b.pfad, "de"));
      return `<div class="leise">${mz(liste.length, eins, viele)} angelegt am ${esc(zeit(s?.angelegt))}. Ein neuer Vorschlag ändert nichts, bis du wieder OK gibst.</div>
        ${this._klappe(`d:${z}:struktur`, "mehr", '<ha-icon icon="mdi:chevron-right"></ha-icon>Struktur ansehen', `<div>${this._baumHtml(z, liste, false)}</div>`)}
        ${this._wg({ id: `${z}:struktur`, titel: `${this._name(z)}: neue Struktur`, text: PebsWeitergeben.text(`${mz(liste.length, eins, viele)}, angelegt am ${zeit(s?.angelegt)}`, liste.map((e) => e.pfad)) }, true)}
        <div class="knoepfe"><button class="knopf" data-a="ueberlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:lightbulb-on-outline"></ha-icon>Struktur neu überlegen</button></div>`;
    }

    _bestandHtml(z, zd) {
      const s = zd.struktur;
      const b = zd.bestand;
      const job = !!zd.job;
      const gmail = z === "gmail";
      const [eins, viele] = gmail ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      if (!s) return `<div class="leise">Sobald die neue Struktur angelegt ist, siehst du hier alle vorhandenen ${viele} und kannst wählen, welche darin aufgelöst werden – oder so bleiben, wie sie sind. Einzelne ${viele} umbenennen oder verschieben geht schon jetzt unter Punkt 3.</div>`;
      if (!b) return `<div class="knoepfe"><button class="knopf" data-a="einlesen" data-z="${z}" data-pebs-ak${zd.job?.art === "einlesen" ? '="laeuft"' : ""} data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Vorhandenes einlesen</button></div>`;
      const { liste, karte } = this._knotenVon(z);
      const m = this._sel[z] || new Map();
      const kinder = new Map();
      for (const k of liste) { const e = k.eltern && karte.has(k.eltern) ? k.eltern : ""; if (!kinder.has(e)) kinder.set(e, []); kinder.get(e).push(k); }
      for (const l of kinder.values()) l.sort((a, b) => nachName(a.pfad, b.pfad));
      const suche = (this._suche[z] || "").trim().toLowerCase();
      let treffer = null;
      if (suche) {
        treffer = new Set();
        for (const k of liste) {
          if (k.name.toLowerCase().includes(suche)) { let p = k.pfad; while (p) { treffer.add(p); p = karte.get(p)?.eltern || ""; } }
        }
      }
      const optionen = this._strukturPfade(z);
      const pfade = this._pfadKarte(z);
      const zeilen = [];
      const seitenKey = `b:${z}`;
      const max = SEITE * (this._seiten[seitenKey] || 1);
      let gezeigt = 0;
      const artText = (art, name) => ({ zusammen: "Inhalt übernehmen", unterordner: `als Unterordner „${esc(name)}“`, je_datei: gmail ? "jede Mail einzeln" : "jede Datei einzeln", bleibt: "so lassen – nichts ändern" }[art] || art);
      const zeile = (k, tiefe) => {
        if (treffer && !treffer.has(k.pfad)) return;
        if (gezeigt >= max) return;
        gezeigt++;
        const sel = m.get(k.pfad);
        const hatKinder = (kinder.get(k.pfad) || []).length > 0;
        const key = `b:${z}:${k.pfad}`;
        const offen = this._offen.has(key) || !!treffer;
        const v = k.vorschlag || {};
        const meta = gmail ? mz(k.gesamt, "Mail", "Mails") : `${mz(k.gesamt, "Datei", "Dateien")}${k.groesse ? ` · ${groesse(k.groesse)}` : ""}${k.unterordner ? ` · ${mz(k.unterordner, "Unterordner", "Unterordner")}` : ""}`;
        const fest = Object.keys((zd.auswahl || []).find((a) => a.quelle === k.pfad)?.dateien || {}).length;
        const marken = [
          k.genutzt_von?.length ? `<span class="marke warn" title="In den Einstellungen dieser Integration eingetragen">genutzt von ${esc(k.genutzt_von.join(", "))}</span>` : "",
          fest ? `<span class="marke neu" title="Ziel je Datei festgelegt, z. B. von Claude im Chat">${mz(fest, "Datei", "Dateien")} mit festem Ziel</span>` : "",
          k.dienst ? '<span class="marke warn" title="Der Name klingt nach einem Ordner, den ein Dienst nutzt">Dienstordner?</span>' : "",
          sel?.art === "bleibt" ? '<span class="marke">bleibt</span>' : "",
          hatKinder && !offen && darin(m.keys(), k.pfad) ? `<span class="marke neu">${zahl(darin(m.keys(), k.pfad))} darin angehakt</span>` : "",
        ].join("");
        let unten = "";
        if (sel) {
          const arten = k.pfad === "." ? ["je_datei", "bleibt"] : ["zusammen", "unterordner", "je_datei", "bleibt"];
          const artWahl = `<select data-a="art" data-z="${z}" data-p="${esc(k.pfad)}">${arten.map((a) => `<option value="${a}" ${a === sel.art ? "selected" : ""}>${artText(a, k.name)}</option>`).join("")}</select>`;
          const eigen = ["zusammen", "unterordner"].includes(sel.art) && (sel.eigen || (sel.ziel && !optionen.includes(sel.ziel)));
          let zielWahl;
          if (sel.art === "bleibt") zielWahl = `<select disabled><option>${gmail ? "Label bleibt, wie und wo es ist" : "Ordner bleibt, wie und wo er ist"}</option></select>`;
          else if (sel.art === "je_datei") zielWahl = `<select disabled><option>${gmail ? "Ziel je Mail" : "Ziel je Datei"} (Unklares → ${esc(zd.auffang || "Eingang")})</option></select>`;
          else zielWahl = `<select data-pebs-az data-a="zielwahl" data-z="${z}" data-p="${esc(k.pfad)}">${optionen.map((p) => `<option value="${esc(p)}" ${!eigen && p === sel.ziel ? "selected" : ""}>${esc(p)}</option>`).join("")}<option value="__eigen__" ${eigen ? "selected" : ""}>${gmail ? "Anderes oder neues Label …" : "Anderer oder neuer Ordner …"}</option></select>`;
          unten = `<div class="wahl">${artWahl}${zielWahl}</div>`;
          if (fest && sel.art !== "bleibt") unten += `<div class="ziel-text"><ha-icon icon="mdi:pin-outline" class="grau"></ha-icon> ${mz(fest, "Datei hat", "Dateien haben")} ein festes Ziel (z. B. von Claude im Chat eingeordnet) – das gilt vor der Empfehlung, die Vorschau zeigt es. <button class="knopf klein" data-a="feste_weg" data-z="${z}" data-p="${esc(k.pfad)}"><ha-icon icon="mdi:pin-off-outline"></ha-icon>Feste Ziele verwerfen</button></div>`;
          if (eigen) {
            const da = sel.ziel && pfade.has(sel.ziel.toLowerCase());
            unten += `<input class="eigen" type="text" data-a="zielpfad" data-z="${z}" data-p="${esc(k.pfad)}" list="ordner-${z}" value="${esc(sel.ziel || "")}" placeholder="${gmail ? "Label eintippen, z. B. Projekte/Alt" : "Ordner eintippen, z. B. 06 Technik/Programme"} – wird angelegt, wenn es ihn nicht gibt">
              <div class="ziel-text">${sel.ziel ? `→ <b>${esc(sel.art === "unterordner" ? `${sel.ziel}/${k.name}` : sel.ziel)}</b> ${da ? '<span class="marke">gibt es schon</span>' : '<span class="marke neu">wird angelegt</span>'}` : "Ziel eintippen oder aus der Liste wählen"}</div>`;
          }
        } else {
          const vorfahr = this._gewaehlterVorfahr(z, k.pfad);
          if (vorfahr) {
            unten = `<div class="ziel-text">geht mit „${esc(blatt(vorfahr.pfad))}“ (${artText(vorfahr.art, blatt(vorfahr.pfad))}) – anhaken und „so lassen“ wählen, wenn er bleiben soll</div>`;
          } else if (v.ziel) {
            unten = `<div class="ziel-text">Empfehlung: → <b>${esc(v.ziel)}</b> · ${artText(v.art, k.name)} <span class="marke ${v.sicherheit}">${SICHERHEIT[v.sicherheit] || ""}</span>${v.grund ? ` · ${esc(v.grund)}` : ""}</div>`;
          } else {
            unten = `<div class="ziel-text">Empfehlung: ${gmail ? "jede Mail" : "jede Datei"} einzeln einsortieren <span class="marke unklar">unklar</span>${v.grund ? ` · ${esc(v.grund)}` : ""}</div>`;
          }
        }
        zeilen.push(`<div class="knoten">
          <span class="einzug" style="width:${tiefe * 18}px"></span>
          ${hatKinder ? `<button class="auf${offen ? " offen" : ""}" data-a="auf" data-k="${key}"><ha-icon icon="mdi:chevron-right"></ha-icon></button>` : '<span class="platz"></span>'}
          <input type="checkbox" data-a="waehlen" data-z="${z}" data-p="${esc(k.pfad)}" ${sel ? "checked" : ""}>
          <div class="mitte"><div class="name"><ha-icon icon="${k.pfad === "." ? "mdi:file-multiple-outline" : gmail ? "mdi:label-outline" : "mdi:folder-outline"}"></ha-icon><span>${esc(k.name)}</span><span class="marke">${meta}</span>${marken}</div>${unten}</div></div>`);
        if (hatKinder && offen) for (const c of kinder.get(k.pfad)) zeile(c, tiefe + 1);
      };
      for (const k of kinder.get("") || []) zeile(k, 0);
      const anzahlSicher = liste.filter((k) => !k.eltern && k.pfad !== "." && k.vorschlag?.sicherheit === "sicher" && !m.has(k.pfad)).length;
      const empf = liste.filter((k) => !k.eltern || !karte.has(k.eltern)).slice().sort((a, b) => nachName(a.pfad, b.pfad)).slice(0, 150).map((k) => {
        const v = k.vorschlag || {};
        const name = k.pfad === "." ? (gmail ? "Ohne Label" : "Dateien im Hauptordner") : k.pfad;
        const sel = m.get(k.pfad);
        const wahl = sel ? ` – angehakt: ${artText(sel.art, k.name)}${sel.ziel && sel.art !== "bleibt" && sel.art !== "je_datei" ? ` → ${sel.ziel}` : ""}` : "";
        return v.ziel ? `${name}: → ${v.ziel} (${artText(v.art, k.name)}, ${SICHERHEIT[v.sicherheit] || "unklar"})${v.grund ? ` – ${v.grund}` : ""}${wahl}`
          : `${name}: ${gmail ? "jede Mail" : "jede Datei"} einzeln einsortieren (unklar)${v.grund ? ` – ${v.grund}` : ""}${wahl}`;
      });
      const wgEmpf = liste.length ? this._wg({ id: `${z}:empfehlungen`, titel: `${this._name(z)}: Empfehlungen für vorhandene ${viele}`,
        text: PebsWeitergeben.text(`Eingelesen ${zeit(b.stand)} – oberste Ebene:`, empf) }) : "";
      const aktiv = [...m.values()].filter((x) => x.art !== "bleibt").length;
      const vorschau = zd.vorschau && (zd.vorschau.modus || "aufloesen") === "aufloesen" ? this._vorschauHtml(z, zd) : "";
      return `<div class="leise">${gmail ? `${mz(liste.length, "Label", "Labels")} mit ${mz(b.dateien, "Mail", "Mails")}` : `${mz(liste.length, "Ordner", "Ordner")} außerhalb der neuen Struktur, ${mz(b.dateien, "Datei", "Dateien")} insgesamt`} · ${pebsStand(b.stand)}. Anhaken, was aufgelöst werden soll – Art und Ziel sind schon empfohlen und lassen sich ändern.</div>
        <div class="knoepfe"><button class="knopf klein" data-a="einlesen" data-z="${z}" data-pebs-ak${zd.job?.art === "einlesen" ? '="laeuft"' : ""} data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Neu einlesen</button>${anzahlSicher ? `<button class="knopf klein" data-a="alle_sicheren" data-z="${z}"><ha-icon icon="mdi:check-all"></ha-icon>Alle sicheren Empfehlungen anhaken (${zahl(anzahlSicher)})</button>` : ""}${m.size ? `<button class="knopf klein" data-a="auswahl_leeren" data-z="${z}"><ha-icon icon="mdi:close-box-multiple-outline"></ha-icon>Auswahl leeren</button>` : ""}</div>
        ${liste.length > 15 ? `<input type="search" data-a="suche" data-z="${z}" placeholder="${eins} suchen …" value="${esc(this._suche[z] || "")}">` : ""}
        ${liste.length ? `<div class="baum">${zeilen.join("")}</div>` : `<div class="leise">Alles ist schon in der neuen Struktur – nichts mehr aufzulösen.</div>`}${wgEmpf}
        ${gezeigt >= max ? `<div class="knoepfe"><button class="knopf klein" data-a="mehr" data-k="${seitenKey}" data-pebs-weiter>Weitere anzeigen</button></div>` : ""}
        <div class="knoepfe"><button class="knopf haupt" data-a="vorschau" data-z="${z}" ${job || !aktiv ? "disabled" : ""}><ha-icon icon="mdi:clipboard-search-outline"></ha-icon>Vorschau berechnen${aktiv ? ` (${zahl(aktiv)})` : ""}</button></div>
        <div class="leise">Die Vorschau ändert noch nichts. ${gmail ? "Doppelte Mails kommen in den Gmail-Papierkorb (30 Tage)." : "Duplikate kommen in den Ordner „_Duplikate“."} Jeder Lauf lässt sich rückgängig machen.</div>
        ${vorschau}${this._wechselHtml(z, zd)}${this._leerHtml(z, zd)}`;
    }

    _umbauHtml(z, zd) {
      const b = zd.bestand;
      const job = !!zd.job;
      const gmail = z === "gmail";
      const [eins, viele] = gmail ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      const einleitung = `Einzelne oder mehrere ${viele} gezielt umbenennen oder an eine andere Stelle schieben – unabhängig von der neuen Struktur.`;
      if (!b?.alle) return `<div class="leise">${einleitung}</div><div class="knoepfe"><button class="knopf" data-a="einlesen" data-z="${z}" data-pebs-ak${zd.job?.art === "einlesen" ? '="laeuft"' : ""} data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>${viele} einlesen</button></div>`;
      const alle = b.alle;
      const pfade = this._pfadKarte(z);
      const u = this._umb[z] || new Map();
      const kinder = new Map();
      for (const o of alle) { const e = pfade.has(elternVon(o.pfad).toLowerCase()) ? elternVon(o.pfad) : ""; if (!kinder.has(e)) kinder.set(e, []); kinder.get(e).push(o); }
      for (const l of kinder.values()) l.sort((a, b) => nachName(a.pfad, b.pfad));
      const suche = (this._suche3[z] || "").trim().toLowerCase();
      let treffer = null;
      if (suche) {
        treffer = new Set();
        for (const o of alle) {
          if (blatt(o.pfad).toLowerCase().includes(suche) || u.has(o.pfad)) { let p = o.pfad; while (p) { treffer.add(p); p = elternVon(p); } }
        }
      }
      const zeilen = [];
      const seitenKey = `u:${z}`;
      const max = SEITE * (this._seiten[seitenKey] || 1);
      let gezeigt = 0;
      const zeile = (o, tiefe) => {
        if (treffer && !treffer.has(o.pfad)) return;
        if (gezeigt >= max) return;
        gezeigt++;
        const e = u.get(o.pfad);
        const hatKinder = (kinder.get(o.pfad) || []).length > 0;
        const key = `u:${z}:${o.pfad}`;
        const offen = this._offen.has(key) || !!treffer;
        const meta = gmail ? mz(o.gesamt, "Mail", "Mails") : `${mz(o.gesamt, "Datei", "Dateien")}${o.groesse ? ` · ${groesse(o.groesse)}` : ""}${o.unterordner ? ` · ${mz(o.unterordner, "Unterordner", "Unterordner")}` : ""}`;
        let unten = "";
        if (e) {
          const ziel = this._umbZiel(z, o.pfad, e);
          const st = this._umbStatus(z, o.pfad, ziel, pfade);
          unten = `<div class="wahl"><input type="text" data-a="umb_name" data-z="${z}" data-p="${esc(o.pfad)}" value="${esc(e.name)}" placeholder="Neuer Name"><input type="text" data-a="umb_ort" data-z="${z}" data-p="${esc(o.pfad)}" list="ordner-${z}" value="${esc(e.ort)}" placeholder="Ort: leer = bleibt, wo ${gmail ? "es" : "er"} ist · / = oberste Ebene"></div>
            <div class="ziel-text">→ <b>${esc(ziel)}</b> <span class="marke ${st.art}">${esc(st.text)}</span></div>`;
        }
        zeilen.push(`<div class="knoten">
          <span class="einzug" style="width:${tiefe * 18}px"></span>
          ${hatKinder ? `<button class="auf${offen ? " offen" : ""}" data-a="auf" data-k="${key}"><ha-icon icon="mdi:chevron-right"></ha-icon></button>` : '<span class="platz"></span>'}
          <input type="checkbox" data-a="umb_waehlen" data-z="${z}" data-p="${esc(o.pfad)}" ${e ? "checked" : ""}>
          <div class="mitte"><div class="name"><ha-icon icon="${gmail ? "mdi:label-outline" : "mdi:folder-outline"}"></ha-icon><span>${esc(blatt(o.pfad))}</span><span class="marke">${meta}</span>${o.struktur ? '<span class="marke">neue Struktur</span>' : ""}${hatKinder && !offen && darin(u.keys(), o.pfad) ? `<span class="marke neu">${zahl(darin(u.keys(), o.pfad))} darin angehakt</span>` : ""}</div>${unten}</div></div>`);
        if (hatKinder && offen) for (const c of kinder.get(o.pfad)) zeile(c, tiefe + 1);
      };
      for (const o of kinder.get("") || []) zeile(o, 0);
      const gueltig = this._umbauListe(z).length;
      const vorschau = zd.vorschau && zd.vorschau.modus === "umbau" ? this._vorschauHtml(z, zd) : "";
      return `<div class="leise">${einleitung} ${mz(alle.length, eins, viele)} · ${pebsStand(b.stand)}.</div>
        <div class="knoepfe"><button class="knopf klein" data-a="einlesen" data-z="${z}" data-pebs-ak${zd.job?.art === "einlesen" ? '="laeuft"' : ""} data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Neu einlesen</button>${u.size ? `<button class="knopf klein" data-a="umb_leeren" data-z="${z}"><ha-icon icon="mdi:close-box-multiple-outline"></ha-icon>Auswahl leeren</button>` : ""}</div>
        ${alle.length > 15 ? `<input type="search" data-a="suche3" data-z="${z}" placeholder="${eins} suchen …" value="${esc(this._suche3[z] || "")}">` : ""}
        ${alle.length ? `<div class="baum">${zeilen.join("")}</div>` : `<div class="leise">Keine ${viele} gefunden.</div>`}
        ${gezeigt >= max ? `<div class="knoepfe"><button class="knopf klein" data-a="mehr" data-k="${seitenKey}" data-pebs-weiter>Weitere anzeigen</button></div>` : ""}
        ${u.size > 1 ? `<div class="sammel"><input type="text" data-a="umb_ort_alle" data-z="${z}" list="ordner-${z}" placeholder="Ort für alle ${zahl(u.size)} angehakten"><button class="knopf klein" data-a="umb_alle" data-z="${z}"><ha-icon icon="mdi:folder-arrow-right-outline"></ha-icon>Für alle übernehmen</button></div>` : ""}
        <div class="knoepfe"><button class="knopf haupt" data-a="vorschau_umbau" data-z="${z}" ${job || !gueltig ? "disabled" : ""}><ha-icon icon="mdi:clipboard-search-outline"></ha-icon>Vorschau berechnen${gueltig ? ` (${zahl(gueltig)})` : ""}</button></div>
        <div class="leise">Die Vorschau ändert noch nichts. Es wird verschoben, nicht kopiert${gmail ? "; beim Zusammenführen kommen doppelte Mails in den Papierkorb" : "; beim Zusammenführen kommen Duplikate in den Ordner „_Duplikate“"}. Jeder Lauf lässt sich rückgängig machen.</div>
        ${vorschau}`;
    }

    _vorschauHtml(z, zd) {
      const v = zd.vorschau;
      const gmail = z === "gmail";
      const umbau = v.modus === "umbau";
      const wechsel = v.modus === "wechsel";
      const leer = v.modus === "leer";
      const nach = wechsel ? (zd.andere_name || "den anderen Bereich") : "";
      const n = v.zahlen || {};
      if (leer) return this._leerVorschauHtml(z, zd, v, n);
      const [eins, viele] = gmail ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      const chips = [];
      if (umbau) {
        const auftraege = (v.quellen || []).filter((q) => q.art !== "zusammenfuehren").length;
        const zusammen = (v.quellen || []).filter((q) => q.art === "zusammenfuehren").length;
        if (auftraege) chips.push(["mdi:folder-swap-outline", `${mz(auftraege, eins, viele)} umbenennen bzw. verschieben`]);
        if (zusammen) chips.push(["mdi:call-merge", `${mz(zusammen, eins, viele)} zusammenführen`]);
        if (n.dateien) chips.push(["mdi:file-move-outline", gmail ? mz(n.dateien, "Mail verschieben", "Mails verschieben") : `${mz(n.dateien, "Datei", "Dateien")}${n.bytes ? ` (${groesse(n.bytes)})` : ""}`]);
      } else if (wechsel) {
        chips.push(["mdi:folder-arrow-right-outline", `${mz(n.dateien, "Datei", "Dateien")} nach „${esc(nach)}“${n.bytes ? ` (${groesse(n.bytes)})` : ""}`]);
        if (n.ordner_ganz) chips.push(["mdi:folder-move-outline", `${mz(n.ordner_ganz, "Ordner wandert", "Ordner wandern")} als Ganzes`]);
        if (n.aufgeloest) chips.push(["mdi:folder-remove-outline", `${mz(n.aufgeloest, "leerer Ordner", "leere Ordner")} entfernen`]);
      } else {
        chips.push(["mdi:file-move-outline", gmail ? mz(n.dateien, "Mail verschieben", "Mails verschieben") : `${mz(n.dateien, "Datei", "Dateien")} verschieben${n.bytes ? ` (${groesse(n.bytes)})` : ""}`]);
        chips.push(["mdi:folder-remove-outline", `${mz(n.aufgeloest, eins, viele)} auflösen`]);
        if (n.ordner_ganz) chips.push(["mdi:folder-arrow-right-outline", `${mz(n.ordner_ganz, "Ordner wandert", "Ordner wandern")} als Ganzes`]);
      }
      if (n.duplikate || !umbau) chips.push(["mdi:content-duplicate", `${mz(n.duplikate, "Duplikat", "Duplikate")}${n.duplikat_bytes ? ` (${groesse(n.duplikat_bytes)})` : ""}`]);
      if (n.neue_ordner || !umbau) chips.push(["mdi:folder-plus-outline", `${mz(n.neue_ordner, gmail ? "neues Label" : "neuer Ordner", gmail ? "neue Labels" : "neue Ordner")}`]);
      if (n.umbenannt && !(umbau && gmail)) chips.push(["mdi:rename-outline", `${mz(n.umbenannt, "Umbenennung", "Umbenennungen")} (gleicher Name)`]);
      const hinweise = (v.hinweise || []).map((h) => `<li><ha-icon icon="mdi:alert-outline" class="warn"></ha-icon>${esc(h)}</li>`).join("");
      const artNamen = { zusammen: "Inhalt übernehmen", unterordner: "als Unterordner", je_datei: gmail ? "jede Mail einzeln" : "jede Datei einzeln", bleibt: "so lassen",
        umbenennen: "umbenennen", verschieben: "verschieben", zusammenfuehren: "zusammenführen", wechsel: `nach „${nach}“` };
      const quellen = (v.quellen || []).map((q) => q.art === "bleibt"
        ? `<div class="zeile"><ha-icon icon="mdi:lock-outline" class="grau"></ha-icon>${esc(q.quelle)} <span class="marke">bleibt, wie ${gmail ? "es" : "er"} ist</span></div>`
        : `<details class="mehr" data-k="d:${z}:q:${esc(q.quelle)}" ${this._offen.has(`d:${z}:q:${q.quelle}`) ? "open" : ""}><summary><ha-icon icon="mdi:chevron-right"></ha-icon>${esc(q.quelle === "." ? "Dateien im Hauptordner" : q.quelle)} → ${esc(q.ziel || "einzeln")} <span class="marke">${artNamen[q.art] || q.art}</span>${q.dateien ? `<span class="marke">${mz(q.dateien, gmail ? "Mail" : "Datei", gmail ? "Mails" : "Dateien")}</span>` : ""}${q.duplikate ? `<span class="marke warn">${mz(q.duplikate, "Duplikat", "Duplikate")}</span>` : ""}</summary>
        <div><ul class="liste">${(q.ziele || []).map((t) => `<li><ha-icon icon="mdi:arrow-right" class="grau"></ha-icon><span style="flex:1">${esc(t.pfad)}</span><span class="marke">${zahl(t.dateien)}</span></li>`).join("") || `<li class="grau">${umbau && !gmail ? "wandert als Ganzes" : umbau ? "wird umbenannt" : "nichts zu verschieben"}</li>`}</ul></div></details>`).join("");
      const dups = (v.duplikate || []).map((d) => gmail
        ? `<li><ha-icon icon="mdi:email-remove-outline" class="grau"></ha-icon><span>${esc(d.betreff || "(ohne Betreff)")} <span class="leise">– ${esc(d.von || "")}${d.datum ? `, ${esc(zeit(d.datum))}` : ""}</span></span></li>`
        : `<li><ha-icon icon="mdi:file-remove-outline" class="grau"></ha-icon><span>${esc(d.von)} <span class="leise">→ bleibt: ${esc(d.behalten)} (${groesse(d.groesse)})</span></span></li>`).join("");
      const umb = (v.umbenannt || []).map((x) => `<li><ha-icon icon="mdi:rename-outline" class="grau"></ha-icon><span>${esc(x.von)} <span class="leise">→ ${esc(x.nach)}</span></span></li>`).join("");
      const ok = !!this._bestaetigt[z];
      const job = !!zd.job;
      const wgVorschau = this._wg({ id: `${z}:vorschau:${v.erstellt}`, titel: `${this._name(z)}: Vorschau – ${umbau ? "umbenennen/verschieben" : wechsel ? `nach „${nach}“ verschieben` : "auflösen"}`,
        text: PebsWeitergeben.text(`Berechnet ${zeit(v.erstellt)}, gilt bis ${zeit(v.gueltig_bis)}`, chips.map(([, t]) => t).join(" · "),
          (v.hinweise || []).map((h) => `Achtung: ${h}`),
          (v.quellen || []).map((q) => (q.art === "bleibt" ? `${q.quelle}: bleibt, wie ${gmail ? "es" : "er"} ist`
            : `${q.quelle === "." ? "Dateien im Hauptordner" : q.quelle} → ${q.ziel || "einzeln"} (${artNamen[q.art] || q.art}${q.dateien ? `, ${mz(q.dateien, gmail ? "Mail" : "Datei", gmail ? "Mails" : "Dateien")}` : ""}${q.duplikate ? `, ${mz(q.duplikate, "Duplikat", "Duplikate")}` : ""})`))) });
      const bestaetigung = wechsel
        ? `Ich habe die Vorschau geprüft. Dateien wandern nach „${esc(nach)}“, schon vorhandene kommen hier in den Ordner „_Duplikate“, leer gewordene Ordner werden entfernt.`
        : umbau
        ? `Ich habe die Vorschau geprüft. ${gmail ? "Labels werden umbenannt bzw. verschoben; beim Zusammenführen kommen doppelte Mails in den Papierkorb." : "Ordner werden umbenannt bzw. verschoben; beim Zusammenführen kommen Duplikate in den Ordner „_Duplikate“."}`
        : `Ich habe die Vorschau geprüft. ${gmail ? "Labels werden umsortiert, doppelte Mails kommen in den Papierkorb." : "Dateien werden verschoben, Duplikate kommen in den Ordner „_Duplikate“, leere alte Ordner werden gelöscht."}`;
      return `<div class="box"><div class="boxkopf"><ha-icon icon="mdi:clipboard-check-outline"></ha-icon>Vorschau · gilt bis ${esc(zeit(v.gueltig_bis))}${PebsWeitergeben.claudeZahl(this, PebsWeitergeben.claudeAnzahl(this, HERKUNFT, `${z}:vorschau:${v.erstellt}`))}</div>
        <div class="leise">Berechnet ${esc(zeit(v.erstellt))}${v.geprueft ? ` · ${mz(v.geprueft, "Datei", "Dateien")} auf Duplikate geprüft` : ""}.</div>
        <div class="chips">${chips.map(([i, t]) => `<span class="chip"><ha-icon icon="${i}"></ha-icon>${t}</span>`).join("")}</div>
        ${hinweise ? `<ul class="liste">${hinweise}</ul>` : ""}
        <div>${quellen}</div>
        ${dups ? `<details class="mehr" data-k="d:${z}:dups" ${this._offen.has(`d:${z}:dups`) ? "open" : ""}><summary><ha-icon icon="mdi:chevron-right"></ha-icon>${gmail ? "Doppelte Mails (in den Papierkorb)" : `Duplikate (nach „${esc(v.quarantaene)}“)`} – ${zahl(n.duplikate)}</summary><div><ul class="liste">${dups}</ul>${n.duplikate > (v.duplikate || []).length ? `<div class="leise">… und ${zahl(n.duplikate - v.duplikate.length)} weitere (stehen nach dem Lauf im Protokoll).</div>` : ""}</div></details>` : ""}
        ${umb ? `<details class="mehr" data-k="d:${z}:umb" ${this._offen.has(`d:${z}:umb`) ? "open" : ""}><summary><ha-icon icon="mdi:chevron-right"></ha-icon>Umbenannt (gleicher Name, anderer Inhalt) – ${zahl(n.umbenannt)}</summary><div><ul class="liste">${umb}</ul></div></details>` : ""}
        ${wgVorschau}
        <label class="haken"><input type="checkbox" data-a="bestaetigt" data-z="${z}" ${ok ? "checked" : ""}><span>${bestaetigung}</span></label>
        <div class="knoepfe"><button class="knopf haupt" data-a="${wechsel ? "wechseln" : umbau ? "umbauen" : "aufloesen"}" data-z="${z}" ${ok && !job ? "" : "disabled"}><ha-icon icon="${wechsel ? "mdi:folder-arrow-right-outline" : umbau ? "mdi:folder-swap-outline" : "mdi:folder-move-outline"}"></ha-icon>${wechsel ? `Jetzt nach „${esc(nach)}“ verschieben` : umbau ? "Jetzt umbenennen/verschieben" : "Jetzt auflösen"}</button></div></div>`;
    }

    _leerVorschauHtml(z, zd, v, n) {
      const anzahl = n.aufgeloest || 0;
      if (!anzahl) return `<div class="box"><div class="leise"><ha-icon icon="mdi:check-circle-outline" class="gruen"></ha-icon> Keine leeren Ordner gefunden (berechnet ${esc(zeit(v.erstellt))}).</div></div>`;
      const ok = !!this._bestaetigt[z];
      const job = !!zd.job;
      const liste = (v.leere || []).map((p) => `<li><ha-icon icon="mdi:folder-outline" class="grau"></ha-icon><span>${esc(p)}</span></li>`).join("");
      const chips = [["mdi:folder-remove-outline", `${mz(anzahl, "leerer Ordner", "leere Ordner")} löschen`]];
      if (n.oberste && n.oberste !== anzahl) chips.push(["mdi:file-tree-outline", `davon ${mz(n.oberste, "oberster Ordner", "oberste Ordner")}`]);
      if (n.struktur) chips.push(["mdi:sitemap-outline", `${mz(n.struktur, "Ordner der Struktur", "Ordner der Struktur")} (werden ausgetragen)`]);
      if ((v.nur || []).length) chips.push(["mdi:filter-outline", `nur in: ${v.nur.map((x) => esc(x)).join(", ")}`]);
      return `<div class="box"><div class="boxkopf"><ha-icon icon="mdi:clipboard-check-outline"></ha-icon>Vorschau · gilt bis ${esc(zeit(v.gueltig_bis))}</div>
        <div class="leise">Berechnet ${esc(zeit(v.erstellt))}. Gelöscht wird nur, was beim Löschen noch ganz leer ist.</div>
        <div class="chips">${chips.map(([i, t]) => `<span class="chip"><ha-icon icon="${i}"></ha-icon>${t}</span>`).join("")}</div>
        <details class="mehr" data-k="d:${z}:leer" ${this._offen.has(`d:${z}:leer`) ? "open" : ""}><summary><ha-icon icon="mdi:chevron-right"></ha-icon>Leere Ordner – ${zahl(anzahl)}</summary><div><ul class="liste">${liste}</ul>${anzahl > (v.leere || []).length ? `<div class="leise">… und ${zahl(anzahl - v.leere.length)} weitere.</div>` : ""}</div></details>
        <label class="haken"><input type="checkbox" data-a="bestaetigt" data-z="${z}" ${ok ? "checked" : ""}><span>Ich habe die Vorschau geprüft. Die leeren Ordner werden gelöscht, leere Ordner der Struktur ausgetragen; „Rückgängig“ legt sie wieder an.</span></label>
        <div class="knoepfe"><button class="knopf haupt" data-a="leer_entfernen" data-z="${z}" ${ok && !job ? "" : "disabled"}><ha-icon icon="mdi:folder-remove-outline"></ha-icon>Jetzt ${mz(anzahl, "leeren Ordner", "leere Ordner")} löschen</button></div></div>`;
    }

    // ------------------------------------------------------------ Läufe
    _laeufeHtml(laeufe) {
      const ziele = Object.keys(this._d?.ziele || {});
      const filter = ziele.length > 1 && !this._config?.ziel
        ? `<div class="filter">${[["alle", "Alle"], ...ziele.map((z) => [z, this._name(z)])].map(([k, t]) => `<button class="knopf klein${this._laufFilter === k ? " haupt" : ""}" data-a="lauffilter" data-f="${k}">${t}</button>`).join("")}</div>` : "";
      const liste = laeufe.filter((l) => this._laufFilter === "alle" || l.ziel === this._laufFilter);
      if (!liste.length) return `${this._hilfeLaeufe()}${filter}<div class="leise">Noch keine Läufe.</div>`;
      return `${this._hilfeLaeufe()}${filter}<div>${liste.map((l) => this._laufHtml(l)).join("")}</div>`;
    }

    _laufHtml(l) {
      const key = `l:${l.id}`;
      const offen = this._offen.has(key);
      const [stText, stFarbe] = STATUS[l.status] || [l.status, "var(--secondary-text-color)"];
      const kopf = `<div class="lkopf" data-a="auf" data-k="${key}"><ha-icon class="art" icon="${LAUF_ICON[l.art] || "mdi:playlist-check"}"></ha-icon>
        <div class="lmitte"><div class="ltitel">${esc(this._name(l.ziel))} · ${esc(l.titel)}${PebsWeitergeben.claudeZahl(this, PebsWeitergeben.claudeAnzahl(this, HERKUNFT, `lauf:${l.id}`))}<span class="status" style="background:${stFarbe}">${esc(stText)}</span>${l.rueckgaengig === "erledigt" ? '<span class="marke">rückgängig gemacht</span>' : ""}</div>
        <div class="ltext">${esc(zeit(l.ende || l.start))}${l.text ? ` · ${esc(l.text)}` : ""}</div></div><ha-icon class="lpfeil" icon="mdi:chevron-right"></ha-icon></div>`;
      if (!offen) return `<div class="lauf">${kopf}</div>`;
      const job = !!this._d?.ziele?.[l.ziel]?.job;
      const aktionen = [];
      if (l.rueckgaengig === "moeglich") aktionen.push(`<button class="knopf" data-a="frage" data-f="rueckgaengig" data-id="${esc(l.id)}" ${job ? "disabled" : ""}><ha-icon icon="mdi:undo-variant"></ha-icon>Rückgängig machen</button>`);
      if (l.ziel !== "gmail" && l.quarantaene && !l.duplikate_geloescht && (l.zahlen?.duplikate || 0) > 0) aktionen.push(`<button class="knopf gefahr" data-a="frage" data-f="duplikate" data-id="${esc(l.id)}" ${job ? "disabled" : ""}><ha-icon icon="mdi:delete-sweep-outline"></ha-icon>Duplikate endgültig löschen</button>`);
      if (l.eintraege) aktionen.push(`<button class="knopf" data-a="protokoll" data-id="${esc(l.id)}"><ha-icon icon="mdi:text-box-search-outline"></ha-icon>Protokoll</button>`);
      let frage = "";
      if (this._frage && this._frage.id === l.id) {
        frage = this._frage.art === "rueckgaengig"
          ? `<div class="frage"><div><b>Lauf wirklich zurückdrehen?</b> ${l.art === "anlegen" ? "Angelegte Ordner bzw. Labels werden gelöscht, wenn sie leer sind." : l.art === "leer" ? "Die gelöschten leeren Ordner werden wieder angelegt und – waren es Ordner der Struktur – wieder eingetragen." : l.art === "umbau" ? "Umbenanntes und Verschobenes wandert zurück, zusammengeführte Ordner bzw. Labels entstehen neu, aussortierte Duplikate kommen zurück." : "Alles Verschobene wandert zurück, aufgelöste Ordner bzw. Labels entstehen neu, aussortierte Duplikate kommen zurück."}${this._spaetereLaeufe(l) ? " Achtung: Danach gab es weitere Läufe – was diese geändert haben, kann im Weg sein (wird dann im Protokoll gemeldet)." : ""}</div><div class="knoepfe"><button class="knopf haupt gefahr" data-a="rueckgaengig" data-id="${esc(l.id)}"><ha-icon icon="mdi:undo-variant"></ha-icon>Ja, rückgängig machen</button><button class="knopf" data-a="frage_nein">Abbrechen</button></div></div>`
          : `<div class="frage"><div><b>Duplikate endgültig löschen?</b> Der Ordner „${esc(l.quarantaene)}“ mit ${mz(l.zahlen?.duplikate || 0, "Datei", "Dateien")} wird gelöscht (landet im Papierkorb der NAS, falls er eingeschaltet ist). Danach kommen diese Duplikate auch mit „Rückgängig“ nicht mehr zurück.</div><div class="knoepfe"><button class="knopf haupt gefahr" data-a="duplikate" data-id="${esc(l.id)}"><ha-icon icon="mdi:delete-sweep-outline"></ha-icon>Ja, löschen</button><button class="knopf" data-a="frage_nein">Abbrechen</button></div></div>`;
      }
      const z = l.zahlen || {};
      const gmail = l.ziel === "gmail";
      const zchips = [];
      if (z.auftraege) zchips.push(`${mz(z.auftraege, gmail ? "Label" : "Ordner", gmail ? "Labels" : "Ordner")} umbenannt/verschoben`);
      if (z.zusammengefuehrt) zchips.push(`${zahl(z.zusammengefuehrt)} zusammengeführt`);
      if (z.dateien) zchips.push(`${mz(z.dateien, gmail ? "Mail" : "Datei", gmail ? "Mails" : "Dateien")} verschoben`);
      if (z.ordner_ganz) zchips.push(`${mz(z.ordner_ganz, "Ordner", "Ordner")} als Ganzes`);
      if (z.aufgeloest) zchips.push(`${mz(z.aufgeloest, gmail ? "Label" : "Ordner", gmail ? "Labels" : "Ordner")} aufgelöst`);
      if (z.duplikate) zchips.push(`${mz(z.duplikate, "Duplikat", "Duplikate")}${l.duplikate_geloescht ? " (gelöscht)" : ""}`);
      if (z.neue_ordner || z.angelegt) zchips.push(`${zahl(z.neue_ordner || z.angelegt)} neu angelegt`);
      if (z.vorgeschlagen) zchips.push(`${zahl(z.vorgeschlagen)} vorgeschlagen`);
      if (z.zurueck) zchips.push(`${zahl(z.zurueck)} zurück`);
      if (z.fehler) zchips.push(`${mz(z.fehler, "Fehler", "Fehler")}`);
      const auswahl = (l.auswahl || []).map((a) => `<li><ha-icon icon="${a.art === "bleibt" ? "mdi:lock-outline" : "mdi:arrow-right"}" class="grau"></ha-icon>${esc(a.quelle === "." ? "Dateien im Hauptordner" : a.quelle)} ${a.art === "bleibt" ? "bleibt" : `→ ${esc(a.ziel || "einzeln einsortiert")}`}</li>`).join("");
      const p = this._protokolle[l.id];
      let protokoll = "";
      if (p?.laedt) protokoll = '<div class="leise">Protokoll lädt …</div>';
      else if (p?.fehler) protokoll = `<div class="err">${esc(p.fehler)}</div>`;
      else if (p?.eintraege) {
        const k = `p:${l.id}`;
        const max = SEITE * (this._seiten[k] || 1);
        protokoll = `<ul class="liste">${p.eintraege.slice(0, max).map((e) => this._eintragHtml(e, gmail)).join("")}</ul>${p.eintraege.length > max ? `<div class="knoepfe"><button class="knopf klein" data-a="mehr" data-k="${k}" data-pebs-weiter>Weitere anzeigen</button></div>` : ""}${p.gesamt > p.eintraege.length ? `<div class="leise">Gezeigt: ${zahl(p.eintraege.length)} von ${zahl(p.gesamt)} Einträgen.</div>` : ""}`;
      }
      return `<div class="lauf offen">${kopf}<div class="ldetail">
        ${zchips.length ? `<div class="chips">${zchips.map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>` : ""}
        <div class="leise">Start ${esc(zeit(l.start))}${l.ende ? ` · Ende ${esc(zeit(l.ende))}` : ""}${l.von_lauf ? " · bezieht sich auf einen früheren Lauf" : ""}${l.rueckgaengig_lauf ? " · wurde rückgängig gemacht" : ""}</div>
        ${auswahl ? `<ul class="liste">${auswahl}</ul>` : ""}
        ${aktionen.length ? `<div class="knoepfe">${aktionen.join("")}</div>` : ""}${frage}${protokoll}
        ${this._wg({ id: `lauf:${l.id}`, titel: `${this._name(l.ziel)}: ${l.titel} (${zeit(l.ende || l.start)})`,
          text: PebsWeitergeben.text(`${stText}${l.text ? ` – ${l.text}` : ""}`, zchips.join(" · "), `Start ${zeit(l.start)}${l.ende ? ` · Ende ${zeit(l.ende)}` : ""}`,
            (l.auswahl || []).map((a) => `${a.quelle === "." ? "Dateien im Hauptordner" : a.quelle} ${a.art === "bleibt" ? "bleibt" : `→ ${a.ziel || "einzeln einsortiert"}`}`)) }, true)}</div></div>`;
    }

    _spaetereLaeufe(l) {
      return (this._d?.laeufe || []).some((x) => x.ziel === l.ziel && x.id !== l.id && x.start > l.start && AENDERNDE_LAEUFE.includes(x.art) && x.von_lauf !== l.id);
    }

    _eintragHtml(e, gmail) {
      const fehler = e.fehler ? ` <span class="err">– ${esc(e.fehler)}</span>` : "";
      const hinweis = e.hinweis ? ` <span class="leise">– ${esc(e.hinweis)}</span>` : "";
      const icon = e.fehler ? "mdi:close-circle-outline" : e.ok ? "mdi:check-circle-outline" : "mdi:minus-circle-outline";
      const farbe = e.fehler ? "err" : e.ok ? "ok" : "grau";
      let text;
      switch (e.op) {
        case "ordner": text = `Ordner ${e.neu === false ? "gab es schon" : "angelegt"}: ${esc(e.pfad)}`; break;
        case "label": text = `Label ${e.neu === false ? "gab es schon" : "angelegt"}: ${esc(e.label)}`; break;
        case "verschieben": text = gmail ? `${mz(e.mails ?? 0, "Mail", "Mails")}: ${esc(e.von)} → ${esc(e.nach)}${e.fehlend ? ` (${zahl(e.fehlend)} nicht mehr da)` : ""}` : `${e.ordner ? "Ordner" : "Datei"}: ${esc(e.von)} → ${esc(e.nach)}${e.umbenannt ? " (umbenannt)" : ""}`; break;
        case "zurueck": text = `Zurück: ${esc(e.von)} → ${esc(e.nach)}`; break;
        case "duplikat": text = `Duplikat: ${esc(e.von)} → ${esc(e.nach)} <span class="leise">(bleibt: ${esc(e.behalten)})</span>`; break;
        case "aufraeumen": text = e.geloescht ? `Aufgelöst: ${esc(e.pfad)}` : `Bleibt stehen: ${esc(e.pfad)}`; break;
        case "papierkorb": text = `${mz(e.mails ?? 0, "doppelte Mail", "doppelte Mails")} aus „${esc(e.label)}“ in den Papierkorb`; break;
        case "zurueck_aus_papierkorb": text = `${mz(e.mails ?? 0, "Mail", "Mails")} aus dem Papierkorb zurück nach „${esc(e.nach)}“`; break;
        case "label_loeschen": text = e.geloescht ? `Label aufgelöst: ${esc(e.label)}` : `Label bleibt: ${esc(e.label)}`; break;
        case "umbenennen": text = `Label umbenannt: ${esc(e.von)} → ${esc(e.nach)}`; break;
        case "loeschen": text = `Gelöscht: ${esc(e.pfad)}`; break;
        default: text = esc(e.op);
      }
      return `<li><ha-icon icon="${icon}" class="${farbe}"></ha-icon><span>${text}${hinweis}${fehler}</span></li>`;
    }
  }

  customElements.define(TAG, PebsOrdnerstrukturKarte);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: TAG, name: "peBs Ordnerstruktur", description: "Neue Ordnerstruktur für Synology Drive und Gmail überlegen, anlegen, Altes auflösen, einzelne Ordner umbenennen oder verschieben – mit Läufe-Liste und Rückgängig", preview: false });
  console.info(`%c peBs Ordnerstruktur %c ${VERSION} `, "background:#1976d2;color:#fff;border-radius:3px 0 0 3px", "background:#555;color:#fff;border-radius:0 3px 3px 0");
})();
