/*
 * peBs Ordnerstruktur – Karte. Wird von der Integration ausgeliefert und auf allen Dashboards geladen.
 *
 * Je Ziel (Synology Drive, Gmail) drei Schritte, jeweils als Aufklapp-Bereich mit Doppelpfeil rechts:
 *   1 Neue Struktur     Vorschlag ansehen, Häkchen setzen, umbenennen, ergänzen – dann „OK – Struktur anlegen“
 *   2 Vorhandenes       alle vorhandenen Ordner bzw. Labels als Baum; anhaken, was aufgelöst werden soll, Ziel und
 *                       Art (übernehmen, als Unterordner, einzeln einsortieren) stehen schon als Empfehlung da
 *   3 Vorschau          was passiert (Dateien, Duplikate, Umbenennungen, Hinweise) – erst nach Bestätigung auflösen
 * Reiter „Läufe“: jeder Lauf mit Ergebnis, Protokoll, „Rückgängig“ und (Drive) „Duplikate endgültig löschen“.
 * Läuft etwas, zeigt ein Balken den Fortschritt; „Abbrechen“ hält nach dem aktuellen Schritt an.
 *
 * type: custom:pebs-ordnerstruktur-karte
 * ziel: drive          # optional: nur ein Ziel zeigen (drive oder gmail)
 * titel: Ordnerstruktur # optional
 */
(() => {
  const TAG = "pebs-ordnerstruktur-karte";
  const VERSION = "1.0.0";
  if (customElements.get(TAG)) return;

  const DOMAIN = "pebs_ordnerstruktur";
  const ZIEL_NAMEN = { drive: "Synology Drive", gmail: "Gmail" };
  const ZIEL_ICON = { drive: "mdi:folder-network-outline", gmail: "mdi:gmail" };
  const ICON_ZU = "mdi:chevron-double-down";
  const ICON_AUF = "mdi:chevron-double-up";
  const LAUF_ICON = {
    ueberlegen: "mdi:lightbulb-on-outline", anlegen: "mdi:folder-plus-outline", aufloesen: "mdi:folder-move-outline",
    rueckgaengig: "mdi:undo-variant", duplikate_loeschen: "mdi:delete-sweep-outline",
  };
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
  `;

  class PebsOrdnerstrukturKarte extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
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
      this._suche = { drive: "", gmail: "" };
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
    }

    static getStubConfig() { return {}; }
    setConfig(config) {
      this._config = config || {};
      if (this._config.ziel && !["drive", "gmail"].includes(this._config.ziel)) throw new Error("ziel: drive oder gmail");
    }
    getCardSize() { return 12; }
    getGridOptions() { return { columns: 12, min_columns: 6 }; }

    set hass(hass) {
      const erst = !this._hass;
      this._hass = hass;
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
          this._sel[z] = new Map((zd.auswahl || []).map((a) => [a.quelle, { ziel: a.ziel, art: a.art }]));
        }
      }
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
        const auswahl = [...(this._sel[z] || new Map()).entries()].map(([quelle, v]) => ({ quelle, ziel: v.ziel || null, art: v.art }));
        this._selStand[z] = JSON.stringify(auswahl);
        this._speichernGeplant[z] = false;
        await this._dienst("auswahl_setzen", { ziel: z, auswahl });
      };
      if (sofort) return los();
      this._st[z] = setTimeout(los, 700);
      return Promise.resolve();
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
      const el = e.target.closest("[data-a]");
      if (!el) return;
      const a = el.dataset.a;
      const z = el.dataset.z;
      if (el.tagName === "INPUT" || el.tagName === "SELECT") return;
      e.preventDefault();
      if (a === "tab") { this._tab = el.dataset.t; this._render(); }
      else if (a === "auf") { const k = el.dataset.k; this._offen.has(k) ? this._offen.delete(k) : this._offen.add(k); this._render(); }
      else if (a === "ueberlegen") this._dienst("ueberlegen", { ziel: z }, `${ZIEL_NAMEN[z]}: Struktur wird überlegt …`);
      else if (a === "einlesen") this._dienst("einlesen", { ziel: z }, `${ZIEL_NAMEN[z]} wird neu eingelesen …`);
      else if (a === "anlegen") this._anlegen(z);
      else if (a === "zuruecksetzen") { this._editStand[z] = null; this._uebernehmen(); this._render(); }
      else if (a === "umbenennen") { this._umbenennen = { z, i: Number(el.dataset.i) }; this._neuerOrdner = null; this._render(); this._fokus(); }
      else if (a === "unterordner") { this._neuerOrdner = { z, eltern: el.dataset.p || "" }; this._umbenennen = null; this._zu.delete(`v:${z}:${el.dataset.p || ""}`); this._render(); this._fokus(); }
      else if (a === "zuklappen") { const k = el.dataset.k; this._zu.has(k) ? this._zu.delete(k) : this._zu.add(k); this._render(); }
      else if (a === "entfernen") { this._entfernen(z, Number(el.dataset.i)); }
      else if (a === "alle_sicheren") this._alleSicheren(z);
      else if (a === "auswahl_leeren") { this._sel[z] = new Map(); this._auswahlSpeichern(z); this._render(); }
      else if (a === "vorschau") this._vorschau(z);
      else if (a === "aufloesen") this._aufloesen(z);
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
      else if (a === "art" || a === "zielwahl") {
        const m = this._sel[z] || new Map();
        const v = m.get(el.dataset.p);
        if (!v) return;
        if (a === "art") v.art = el.value; else v.ziel = el.value || null;
        if (v.art !== "je_datei" && !v.ziel) v.ziel = this._knotenVon(z).karte.get(el.dataset.p)?.vorschlag?.ziel || this._strukturPfade(z)[0] || null;
        this._auswahlSpeichern(z);
        this._render();
      } else if (a === "bestaetigt") { this._bestaetigt[z] = el.checked; this._render(); }
    }

    _eingabe(e) {
      const el = e.target;
      if (el.dataset?.a === "suche") {
        this._suche[el.dataset.z] = el.value;
        clearTimeout(this._such);
        this._such = setTimeout(() => { this._render(); const f = this.shadowRoot.querySelector(`input[data-a="suche"][data-z="${el.dataset.z}"]`); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }, 250);
      }
    }

    _taste(e) {
      const el = e.target;
      if (el.dataset?.a !== "namefeld") return;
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
        `${ZIEL_NAMEN[z]}: Struktur wird angelegt …`);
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

    _waehlen(z, pfad, an) {
      const m = this._sel[z] || (this._sel[z] = new Map());
      if (an) {
        const k = this._knotenVon(z).karte.get(pfad);
        const v = k?.vorschlag || {};
        const art = v.ziel ? v.art : "je_datei";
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
      this._offen.add("s3");
      await this._dienst("vorschau", { ziel: z }, "Vorschau wird berechnet …");
    }

    async _aufloesen(z) {
      if (!this._bestaetigt[z]) return;
      this._bestaetigt[z] = false;
      await this._dienst("aufloesen", { ziel: z }, `${ZIEL_NAMEN[z]}: Auflösen läuft …`);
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
    _render() {
      const fokus = this.shadowRoot.activeElement;
      if (fokus && fokus.dataset?.a === "namefeld") return; // nicht beim Tippen stören
      const ziele = Object.keys(this._d?.ziele || {}).filter((z) => !this._config?.ziel || z === this._config.ziel);
      if (!this._tab || (this._tab !== "laeufe" && !ziele.includes(this._tab))) this._tab = ziele[0] || "laeufe";
      const laeufe = (this._d?.laeufe || []).filter((l) => !this._config?.ziel || l.ziel === this._config.ziel);
      const laufend = laeufe.filter((l) => l.status === "laeuft").length;
      const titel = this._config?.titel || "Ordnerstruktur";
      let inhalt;
      if (this._fehler) inhalt = `<div class="banner fehler"><div class="zeile"><ha-icon icon="mdi:alert-circle-outline"></ha-icon>${esc(this._fehler)}</div></div>`;
      else if (!this._d) inhalt = `<div class="leise">Lädt …</div>`;
      else if (!ziele.length) inhalt = `<div class="leise">Weder Synology Drive noch Gmail eingerichtet – in den Einstellungen der Integration eine WebDAV-Verbindung oder ein IMAP-Postfach wählen.</div>`;
      else inhalt = this._tab === "laeufe" ? this._laeufeHtml(laeufe) : this._zielHtml(this._tab);
      const reiter = [...ziele.map((z) => `<button class="${this._tab === z ? "an" : ""}" data-a="tab" data-t="${z}"><ha-icon icon="${ZIEL_ICON[z]}"></ha-icon>${ZIEL_NAMEN[z]}${this._d?.ziele?.[z]?.job ? ' <ha-icon icon="mdi:progress-clock"></ha-icon>' : ""}</button>`),
        `<button class="${this._tab === "laeufe" ? "an" : ""}" data-a="tab" data-t="laeufe"><ha-icon icon="mdi:format-list-checks"></ha-icon>Läufe <span class="zahl">${zahl(laeufe.length)}${laufend ? " · läuft" : ""}</span></button>`].join("");
      const meldung = this._meldung ? `<div class="banner ${this._meldung.fehler ? "fehler" : "hinweis"}"><div class="zeile"><ha-icon icon="${this._meldung.fehler ? "mdi:alert-circle-outline" : "mdi:information-outline"}"></ha-icon>${esc(this._meldung.text)}</div></div>` : "";
      const scroll = window.scrollY;
      this.shadowRoot.innerHTML = `<style>${CSS}</style><ha-card>
        <div class="kopf"><ha-icon icon="mdi:folder-sync-outline"></ha-icon><div class="titel">${esc(titel)}</div><span class="version">v${VERSION}</span></div>
        <div class="reiter">${reiter}</div>${meldung}${inhalt}</ha-card>`;
      if (Math.abs(window.scrollY - scroll) > 2) window.scrollTo(0, scroll);
    }

    _abschnitt(key, icon, titel, zusatz, inhalt) {
      const offen = this._offen.has(key);
      return `<div class="abschnitt"><div class="ueberschrift" data-a="auf" data-k="${key}"><ha-icon icon="${icon}"></ha-icon><span class="t">${titel}</span>${zusatz ? `<span class="zusatz">${zusatz}</span>` : ""}<ha-icon class="pfeil" icon="${offen ? ICON_AUF : ICON_ZU}"></ha-icon></div>${offen ? `<div class="inhalt">${inhalt}</div>` : ""}</div>`;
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
      if (zd.job) teile.push(this._jobHtml(z, zd.job));
      if (zd.fehler) teile.push(`<div class="banner fehler"><div class="zeile"><ha-icon icon="mdi:alert-circle-outline"></ha-icon>${esc(zd.fehler)}</div></div>`);
      const v = zd.vorschlag;
      const s = zd.struktur;
      const offenerVorschlag = v && !v.angenommen;
      const n = (this._edit[z] || []).filter((e) => e.wahl).length;
      const [eins, viele] = z === "gmail" ? ["Label", "Labels"] : ["Ordner", "Ordner"];
      teile.push(this._abschnitt("s1", "mdi:file-tree-outline", "1 · Neue Struktur",
        offenerVorschlag ? `Vorschlag · ${mz(n, eins, viele)} angehakt` : s ? `angelegt am ${zeit(s.angelegt)}` : "noch nichts überlegt",
        this._vorschlagHtml(z, zd)));
      teile.push(this._abschnitt("s2", "mdi:folder-move-outline", `2 · Vorhandenes auflösen`,
        s ? `${mz((this._sel[z] || new Map()).size, eins, viele)} ausgewählt` : "erst nach dem Anlegen",
        this._bestandHtml(z, zd)));
      if (zd.vorschau) teile.push(this._abschnitt("s3", "mdi:clipboard-check-outline", "3 · Vorschau", `bis ${zeit(zd.vorschau.gueltig_bis)}`, this._vorschauHtml(z, zd)));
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
        return `<div class="leise">Vorschlag vom ${esc(zeit(v.erstellt))}${v.von_hand ? " (von Hand gesetzt)" : ""}: ${mz(liste.filter((e) => e.wahl).length, eins, viele)} angehakt, ${zahl(neu)} davon neu. Häkchen weg = wird nicht angelegt; Stift = umbenennen; Plus = ${z === "gmail" ? "Unterlabel" : "Unterordner"} ergänzen.${s ? " Die bisher angelegte Struktur bleibt, bis du OK gibst." : ""}</div>
          ${this._baumHtml(z, liste, true)}
          <div class="knoepfe"><button class="knopf klein" data-a="unterordner" data-z="${z}" data-p=""><ha-icon icon="mdi:folder-plus-outline"></ha-icon>${z === "gmail" ? "Label" : "Hauptordner"} ergänzen</button><button class="knopf klein" data-a="zuruecksetzen" data-z="${z}"><ha-icon icon="mdi:restore"></ha-icon>Änderungen verwerfen</button></div>
          <div class="knoepfe"><button class="knopf haupt" data-a="anlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:check-bold"></ha-icon>OK – Struktur anlegen</button><button class="knopf" data-a="ueberlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Neu überlegen</button></div>`;
      }
      const liste = (s?.ordner || []).slice().sort((a, b) => a.pfad.localeCompare(b.pfad, "de"));
      return `<div class="leise">${mz(liste.length, eins, viele)} angelegt am ${esc(zeit(s?.angelegt))}. Ein neuer Vorschlag ändert nichts, bis du wieder OK gibst.</div>
        <details class="mehr"><summary><ha-icon icon="mdi:chevron-right"></ha-icon>Struktur ansehen</summary><div>${this._baumHtml(z, liste, false)}</div></details>
        <div class="knoepfe"><button class="knopf" data-a="ueberlegen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:lightbulb-on-outline"></ha-icon>Struktur neu überlegen</button></div>`;
    }

    _bestandHtml(z, zd) {
      const s = zd.struktur;
      const b = zd.bestand;
      const job = !!zd.job;
      const gmail = z === "gmail";
      if (!s) return `<div class="leise">Sobald die neue Struktur angelegt ist, siehst du hier alle vorhandenen ${gmail ? "Labels" : "Ordner"} und kannst wählen, welche darin aufgelöst werden.</div>`;
      if (!b) return `<div class="knoepfe"><button class="knopf" data-a="einlesen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Vorhandenes einlesen</button></div>`;
      const { liste, karte } = this._knotenVon(z);
      const m = this._sel[z] || new Map();
      const kinder = new Map();
      for (const k of liste) { const e = k.eltern && karte.has(k.eltern) ? k.eltern : ""; if (!kinder.has(e)) kinder.set(e, []); kinder.get(e).push(k); }
      const suche = (this._suche[z] || "").trim().toLowerCase();
      let treffer = null;
      if (suche) {
        treffer = new Set();
        for (const k of liste) {
          if (k.name.toLowerCase().includes(suche)) { let p = k.pfad; while (p) { treffer.add(p); p = karte.get(p)?.eltern || ""; } }
        }
      }
      const optionen = this._strukturPfade(z);
      const zeilen = [];
      const seitenKey = `b:${z}`;
      const max = SEITE * (this._seiten[seitenKey] || 1);
      let gezeigt = 0;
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
        const marken = [
          k.genutzt_von?.length ? `<span class="marke warn" title="In den Einstellungen dieser Integration eingetragen">genutzt von ${esc(k.genutzt_von.join(", "))}</span>` : "",
          k.dienst ? '<span class="marke warn" title="Der Name klingt nach einem Ordner, den ein Dienst nutzt">Dienstordner?</span>' : "",
        ].join("");
        const artNamen = { zusammen: "Inhalt übernehmen", unterordner: `als Unterordner „${esc(k.name)}“`, je_datei: gmail ? "jede Mail einzeln" : "jede Datei einzeln" };
        let unten = "";
        if (sel) {
          const zielOpt = [`<option value="">${gmail ? "– automatisch je Mail –" : "– automatisch je Datei –"}</option>`, ...optionen.map((p) => `<option value="${esc(p)}" ${p === sel.ziel ? "selected" : ""}>${esc(p)}</option>`)].join("");
          unten = `<div class="wahl"><select data-a="art" data-z="${z}" data-p="${esc(k.pfad)}">${["zusammen", "unterordner", "je_datei"].map((a) => `<option value="${a}" ${a === sel.art ? "selected" : ""}>${artNamen[a]}</option>`).join("")}</select>
            <select data-a="zielwahl" data-z="${z}" data-p="${esc(k.pfad)}" ${sel.art === "je_datei" ? "disabled" : ""}>${sel.art === "je_datei" ? `<option>${gmail ? "Ziel je Mail" : "Ziel je Datei"} (Unklares → ${esc(zd.auffang || "Eingang")})</option>` : zielOpt}</select></div>`;
        } else if (v.ziel) {
          unten = `<div class="ziel-text">Empfehlung: → <b>${esc(v.ziel)}</b> · ${artNamen[v.art] || ""} <span class="marke ${v.sicherheit}">${SICHERHEIT[v.sicherheit] || ""}</span>${v.grund ? ` · ${esc(v.grund)}` : ""}</div>`;
        } else {
          unten = `<div class="ziel-text">Empfehlung: ${gmail ? "jede Mail" : "jede Datei"} einzeln einsortieren <span class="marke unklar">unklar</span>${v.grund ? ` · ${esc(v.grund)}` : ""}</div>`;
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
      return `<div class="leise">${gmail ? `${mz(liste.length, "Label", "Labels")} mit ${mz(b.dateien, "Mail", "Mails")}` : `${mz(liste.length, "Ordner", "Ordner")} außerhalb der neuen Struktur, ${mz(b.dateien, "Datei", "Dateien")} insgesamt`} · eingelesen ${esc(zeit(b.stand))}. Anhaken, was aufgelöst werden soll – Ziel und Art sind schon empfohlen und lassen sich ändern. Unterordner gehen mit, wenn du den Oberordner wählst.</div>
        <div class="knoepfe"><button class="knopf klein" data-a="einlesen" data-z="${z}" ${job ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Neu einlesen</button>${anzahlSicher ? `<button class="knopf klein" data-a="alle_sicheren" data-z="${z}"><ha-icon icon="mdi:check-all"></ha-icon>Alle sicheren Empfehlungen anhaken (${zahl(anzahlSicher)})</button>` : ""}${m.size ? `<button class="knopf klein" data-a="auswahl_leeren" data-z="${z}"><ha-icon icon="mdi:close-box-multiple-outline"></ha-icon>Auswahl leeren</button>` : ""}</div>
        ${liste.length > 15 ? `<input type="search" data-a="suche" data-z="${z}" placeholder="${gmail ? "Label" : "Ordner"} suchen …" value="${esc(this._suche[z] || "")}">` : ""}
        ${liste.length ? `<div class="baum">${zeilen.join("")}</div>` : `<div class="leise">Alles ist schon in der neuen Struktur – nichts mehr aufzulösen.</div>`}
        ${gezeigt >= max ? `<div class="knoepfe"><button class="knopf klein" data-a="mehr" data-k="${seitenKey}">Weitere anzeigen</button></div>` : ""}
        <div class="knoepfe"><button class="knopf haupt" data-a="vorschau" data-z="${z}" ${job || !m.size ? "disabled" : ""}><ha-icon icon="mdi:clipboard-search-outline"></ha-icon>Vorschau berechnen${m.size ? ` (${zahl(m.size)})` : ""}</button></div>
        <div class="leise">Die Vorschau ändert noch nichts. ${gmail ? "Doppelte Mails kommen in den Gmail-Papierkorb (30 Tage)." : "Duplikate kommen in den Ordner „_Duplikate“."} Jeder Lauf lässt sich rückgängig machen.</div>`;
    }

    _vorschauHtml(z, zd) {
      const v = zd.vorschau;
      const gmail = z === "gmail";
      const n = v.zahlen || {};
      const chips = [
        ["mdi:file-move-outline", gmail ? mz(n.dateien, "Mail verschieben", "Mails verschieben") : `${mz(n.dateien, "Datei", "Dateien")} verschieben${n.bytes ? ` (${groesse(n.bytes)})` : ""}`],
        ["mdi:folder-remove-outline", `${mz(n.aufgeloest, gmail ? "Label" : "Ordner", gmail ? "Labels" : "Ordner")} auflösen`],
        ["mdi:content-duplicate", `${mz(n.duplikate, "Duplikat", "Duplikate")}${n.duplikat_bytes ? ` (${groesse(n.duplikat_bytes)})` : ""}`],
        ["mdi:folder-plus-outline", `${mz(n.neue_ordner, gmail ? "neues Label" : "neuer Ordner", gmail ? "neue Labels" : "neue Ordner")}`],
      ];
      if (n.umbenannt) chips.push(["mdi:rename-outline", `${mz(n.umbenannt, "Umbenennung", "Umbenennungen")}`]);
      if (n.ordner_ganz) chips.push(["mdi:folder-arrow-right-outline", `${mz(n.ordner_ganz, "Ordner wandert", "Ordner wandern")} als Ganzes`]);
      const hinweise = (v.hinweise || []).map((h) => `<li><ha-icon icon="mdi:alert-outline" class="warn"></ha-icon>${esc(h)}</li>`).join("");
      const artNamen = { zusammen: "Inhalt übernehmen", unterordner: "als Unterordner", je_datei: gmail ? "jede Mail einzeln" : "jede Datei einzeln" };
      const quellen = (v.quellen || []).map((q) => `<details class="mehr"><summary><ha-icon icon="mdi:chevron-right"></ha-icon>${esc(q.quelle === "." ? "Dateien im Hauptordner" : q.quelle)} → ${esc(q.ziel || "einzeln")} <span class="marke">${artNamen[q.art] || q.art}</span><span class="marke">${mz(q.dateien, gmail ? "Mail" : "Datei", gmail ? "Mails" : "Dateien")}</span>${q.duplikate ? `<span class="marke warn">${mz(q.duplikate, "Duplikat", "Duplikate")}</span>` : ""}</summary>
        <div><ul class="liste">${(q.ziele || []).map((t) => `<li><ha-icon icon="mdi:arrow-right" class="grau"></ha-icon><span style="flex:1">${esc(t.pfad)}</span><span class="marke">${zahl(t.dateien)}</span></li>`).join("") || '<li class="grau">nichts zu verschieben</li>'}</ul></div></details>`).join("");
      const dups = (v.duplikate || []).map((d) => gmail
        ? `<li><ha-icon icon="mdi:email-remove-outline" class="grau"></ha-icon><span>${esc(d.betreff || "(ohne Betreff)")} <span class="leise">– ${esc(d.von || "")}${d.datum ? `, ${esc(zeit(d.datum))}` : ""}</span></span></li>`
        : `<li><ha-icon icon="mdi:file-remove-outline" class="grau"></ha-icon><span>${esc(d.von)} <span class="leise">→ bleibt: ${esc(d.behalten)} (${groesse(d.groesse)})</span></span></li>`).join("");
      const umb = (v.umbenannt || []).map((u) => `<li><ha-icon icon="mdi:rename-outline" class="grau"></ha-icon><span>${esc(u.von)} <span class="leise">→ ${esc(u.nach)}</span></span></li>`).join("");
      const ok = !!this._bestaetigt[z];
      const job = !!zd.job;
      return `<div class="leise">Berechnet ${esc(zeit(v.erstellt))}${v.geprueft ? ` · ${mz(v.geprueft, "Datei", "Dateien")} auf Duplikate geprüft` : ""}. Gilt eine Stunde.</div>
        <div class="chips">${chips.map(([i, t]) => `<span class="chip"><ha-icon icon="${i}"></ha-icon>${t}</span>`).join("")}</div>
        ${hinweise ? `<ul class="liste">${hinweise}</ul>` : ""}
        <div>${quellen}</div>
        ${dups ? `<details class="mehr"><summary><ha-icon icon="mdi:chevron-right"></ha-icon>${gmail ? "Doppelte Mails (in den Papierkorb)" : `Duplikate (nach „${esc(v.quarantaene)}“)`} – ${zahl(n.duplikate)}</summary><div><ul class="liste">${dups}</ul>${n.duplikate > (v.duplikate || []).length ? `<div class="leise">… und ${zahl(n.duplikate - v.duplikate.length)} weitere (stehen nach dem Lauf im Protokoll).</div>` : ""}</div></details>` : ""}
        ${umb ? `<details class="mehr"><summary><ha-icon icon="mdi:chevron-right"></ha-icon>Umbenannt (gleicher Name, anderer Inhalt) – ${zahl(n.umbenannt)}</summary><div><ul class="liste">${umb}</ul></div></details>` : ""}
        <label class="haken"><input type="checkbox" data-a="bestaetigt" data-z="${z}" ${ok ? "checked" : ""}><span>Ich habe die Vorschau geprüft. ${gmail ? "Labels werden umsortiert, doppelte Mails kommen in den Papierkorb." : "Dateien werden verschoben, Duplikate kommen in den Ordner „_Duplikate“, leere alte Ordner werden gelöscht."}</span></label>
        <div class="knoepfe"><button class="knopf haupt" data-a="aufloesen" data-z="${z}" ${ok && !job ? "" : "disabled"}><ha-icon icon="mdi:folder-move-outline"></ha-icon>Jetzt auflösen</button></div>`;
    }

    // ------------------------------------------------------------ Läufe
    _laeufeHtml(laeufe) {
      const ziele = Object.keys(this._d?.ziele || {});
      const filter = ziele.length > 1 && !this._config?.ziel
        ? `<div class="filter">${[["alle", "Alle"], ...ziele.map((z) => [z, ZIEL_NAMEN[z]])].map(([k, t]) => `<button class="knopf klein${this._laufFilter === k ? " haupt" : ""}" data-a="lauffilter" data-f="${k}">${t}</button>`).join("")}</div>` : "";
      const liste = laeufe.filter((l) => this._laufFilter === "alle" || l.ziel === this._laufFilter);
      if (!liste.length) return `${filter}<div class="leise">Noch keine Läufe.</div>`;
      return `${filter}<div>${liste.map((l) => this._laufHtml(l)).join("")}</div>`;
    }

    _laufHtml(l) {
      const key = `l:${l.id}`;
      const offen = this._offen.has(key);
      const [stText, stFarbe] = STATUS[l.status] || [l.status, "var(--secondary-text-color)"];
      const kopf = `<div class="lkopf" data-a="auf" data-k="${key}"><ha-icon class="art" icon="${LAUF_ICON[l.art] || "mdi:playlist-check"}"></ha-icon>
        <div class="lmitte"><div class="ltitel">${esc(ZIEL_NAMEN[l.ziel] || l.ziel)} · ${esc(l.titel)}<span class="status" style="background:${stFarbe}">${esc(stText)}</span>${l.rueckgaengig === "erledigt" ? '<span class="marke">rückgängig gemacht</span>' : ""}</div>
        <div class="ltext">${esc(zeit(l.ende || l.start))}${l.text ? ` · ${esc(l.text)}` : ""}</div></div><ha-icon class="lpfeil" icon="mdi:chevron-right"></ha-icon></div>`;
      if (!offen) return `<div class="lauf">${kopf}</div>`;
      const job = !!this._d?.ziele?.[l.ziel]?.job;
      const aktionen = [];
      if (l.rueckgaengig === "moeglich") aktionen.push(`<button class="knopf" data-a="frage" data-f="rueckgaengig" data-id="${esc(l.id)}" ${job ? "disabled" : ""}><ha-icon icon="mdi:undo-variant"></ha-icon>Rückgängig machen</button>`);
      if (l.ziel === "drive" && l.quarantaene && !l.duplikate_geloescht && (l.zahlen?.duplikate || 0) > 0) aktionen.push(`<button class="knopf gefahr" data-a="frage" data-f="duplikate" data-id="${esc(l.id)}" ${job ? "disabled" : ""}><ha-icon icon="mdi:delete-sweep-outline"></ha-icon>Duplikate endgültig löschen</button>`);
      if (l.eintraege) aktionen.push(`<button class="knopf" data-a="protokoll" data-id="${esc(l.id)}"><ha-icon icon="mdi:text-box-search-outline"></ha-icon>Protokoll</button>`);
      let frage = "";
      if (this._frage && this._frage.id === l.id) {
        frage = this._frage.art === "rueckgaengig"
          ? `<div class="frage"><div><b>Lauf wirklich zurückdrehen?</b> ${l.art === "anlegen" ? "Angelegte Ordner bzw. Labels werden gelöscht, wenn sie leer sind." : "Alles Verschobene wandert zurück, aufgelöste Ordner bzw. Labels entstehen neu, aussortierte Duplikate kommen zurück."}${this._spaetereLaeufe(l) ? " Achtung: Danach gab es weitere Läufe – was diese geändert haben, kann im Weg sein (wird dann im Protokoll gemeldet)." : ""}</div><div class="knoepfe"><button class="knopf haupt gefahr" data-a="rueckgaengig" data-id="${esc(l.id)}"><ha-icon icon="mdi:undo-variant"></ha-icon>Ja, rückgängig machen</button><button class="knopf" data-a="frage_nein">Abbrechen</button></div></div>`
          : `<div class="frage"><div><b>Duplikate endgültig löschen?</b> Der Ordner „${esc(l.quarantaene)}“ mit ${mz(l.zahlen?.duplikate || 0, "Datei", "Dateien")} wird gelöscht (landet im Papierkorb der NAS, falls er eingeschaltet ist). Danach kommen diese Duplikate auch mit „Rückgängig“ nicht mehr zurück.</div><div class="knoepfe"><button class="knopf haupt gefahr" data-a="duplikate" data-id="${esc(l.id)}"><ha-icon icon="mdi:delete-sweep-outline"></ha-icon>Ja, löschen</button><button class="knopf" data-a="frage_nein">Abbrechen</button></div></div>`;
      }
      const z = l.zahlen || {};
      const gmail = l.ziel === "gmail";
      const zchips = [];
      if (z.dateien) zchips.push(`${mz(z.dateien, gmail ? "Mail" : "Datei", gmail ? "Mails" : "Dateien")} verschoben`);
      if (z.ordner_ganz) zchips.push(`${mz(z.ordner_ganz, "Ordner", "Ordner")} als Ganzes`);
      if (z.aufgeloest) zchips.push(`${mz(z.aufgeloest, gmail ? "Label" : "Ordner", gmail ? "Labels" : "Ordner")} aufgelöst`);
      if (z.duplikate) zchips.push(`${mz(z.duplikate, "Duplikat", "Duplikate")}${l.duplikate_geloescht ? " (gelöscht)" : ""}`);
      if (z.neue_ordner || z.angelegt) zchips.push(`${zahl(z.neue_ordner || z.angelegt)} neu angelegt`);
      if (z.vorgeschlagen) zchips.push(`${zahl(z.vorgeschlagen)} vorgeschlagen`);
      if (z.zurueck) zchips.push(`${zahl(z.zurueck)} zurück`);
      if (z.fehler) zchips.push(`${mz(z.fehler, "Fehler", "Fehler")}`);
      const auswahl = (l.auswahl || []).map((a) => `<li><ha-icon icon="mdi:arrow-right" class="grau"></ha-icon>${esc(a.quelle === "." ? "Dateien im Hauptordner" : a.quelle)} → ${esc(a.ziel || "einzeln einsortiert")}</li>`).join("");
      const p = this._protokolle[l.id];
      let protokoll = "";
      if (p?.laedt) protokoll = '<div class="leise">Protokoll lädt …</div>';
      else if (p?.fehler) protokoll = `<div class="err">${esc(p.fehler)}</div>`;
      else if (p?.eintraege) {
        const k = `p:${l.id}`;
        const max = SEITE * (this._seiten[k] || 1);
        protokoll = `<ul class="liste">${p.eintraege.slice(0, max).map((e) => this._eintragHtml(e, gmail)).join("")}</ul>${p.eintraege.length > max ? `<div class="knoepfe"><button class="knopf klein" data-a="mehr" data-k="${k}">Weitere anzeigen</button></div>` : ""}${p.gesamt > p.eintraege.length ? `<div class="leise">Gezeigt: ${zahl(p.eintraege.length)} von ${zahl(p.gesamt)} Einträgen.</div>` : ""}`;
      }
      return `<div class="lauf offen">${kopf}<div class="ldetail">
        ${zchips.length ? `<div class="chips">${zchips.map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>` : ""}
        <div class="leise">Start ${esc(zeit(l.start))}${l.ende ? ` · Ende ${esc(zeit(l.ende))}` : ""}${l.von_lauf ? " · bezieht sich auf einen früheren Lauf" : ""}${l.rueckgaengig_lauf ? " · wurde rückgängig gemacht" : ""}</div>
        ${auswahl ? `<ul class="liste">${auswahl}</ul>` : ""}
        ${aktionen.length ? `<div class="knoepfe">${aktionen.join("")}</div>` : ""}${frage}${protokoll}</div></div>`;
    }

    _spaetereLaeufe(l) {
      return (this._d?.laeufe || []).some((x) => x.ziel === l.ziel && x.id !== l.id && x.start > l.start && ["anlegen", "aufloesen", "rueckgaengig"].includes(x.art) && x.von_lauf !== l.id);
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
        case "loeschen": text = `Gelöscht: ${esc(e.pfad)}`; break;
        default: text = esc(e.op);
      }
      return `<li><ha-icon icon="${icon}" class="${farbe}"></ha-icon><span>${text}${hinweis}${fehler}</span></li>`;
    }
  }

  customElements.define(TAG, PebsOrdnerstrukturKarte);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: TAG, name: "peBs Ordnerstruktur", description: "Neue Ordnerstruktur für Synology Drive und Gmail überlegen, anlegen, Altes auflösen – mit Läufe-Liste und Rückgängig", preview: false });
  console.info(`%c peBs Ordnerstruktur %c ${VERSION} `, "background:#1976d2;color:#fff;border-radius:3px 0 0 3px", "background:#555;color:#fff;border-radius:0 3px 3px 0");
})();
