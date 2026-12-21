/*
 * iPIXEL wizard card: set up an extra screen for the LED display with a live preview.
 *
 *   type: custom:ipixel-wizard-card
 *   slots: 3                                    # input_text.<prefix>_1 .. _N
 *   prefix: input_text.ipixel_extra             # JSON {e, i, l, u, d} per slot
 *   toggle_prefix: input_boolean.ipixel_scherm_extra
 *
 * The preview is rendered by the integration (service ipixel_color.render_preview)
 * with the display's current font, size and colour, so it matches the board.
 * Icons: the built-in pixel icons, or any MDI icon rasterized to LEDs ("bits:").
 *
 * mode: tekst  -> edits the own text instead (input_text.ipixel_eigen_tekst,
 *                 input_text.ipixel_eigen_icoon_spec, input_select.ipixel_eigen_tekst_modus)
 */
const TEXT_ENT = "input_text.ipixel_eigen_tekst";
const TEXT_ICON_ENT = "input_text.ipixel_eigen_icoon_spec";
const TEXT_ICON_LEGACY = "input_select.ipixel_eigen_icoon";
const TEXT_MODE_ENT = "input_select.ipixel_eigen_tekst_modus";
const STATE_WORDS = {
  on: "Aan", off: "Uit", home: "Thuis", not_home: "Weg", open: "Open", closed: "Dicht",
  unavailable: "?", unknown: "?",
};
// Old wizard stored Dutch labels; map them to icon names
const LEGACY_ICONS = {
  Hart: "heart", Bel: "bell", Huis: "home", Vinkje: "check", Kruis: "cross", Waarschuwing: "exceptional",
  Zon: "sunny", Maan: "clear-night", Wolk: "cloudy", Regen: "rainy", Sneeuw: "snowy", Onweer: "lightning",
  Mist: "fog", Wind: "windy", Hoogspanningsmast: "grid", Zonnepaneel: "solar", "3D-printer": "printer-3d-nozzle",
  Batterij: "battery-100",
};
const HIDDEN_ICONS = /^battery-(?!100)/; // battery-0..90 are level steps, keep the grid short

function iconSpec(value) {
  if (!value) return "";
  if (value.startsWith("icon:") || value.startsWith("bits:")) return value;
  return LEGACY_ICONS[value] ? `icon:${LEGACY_ICONS[value]}` : "";
}

function encodeBits(rows) {
  const w = rows[0].length;
  let bits = rows.join("").replace(/#/g, "1").replace(/\./g, "0");
  while (bits.length % 4) bits += "0";
  let hex = "";
  for (let i = 0; i < bits.length; i += 4) hex += parseInt(bits.slice(i, i + 4), 2).toString(16);
  return `bits:${w}x${rows.length}:${hex}`;
}

function decodeBits(spec) {
  const m = /^bits:(\d+)x(\d+):([0-9a-f]+)$/i.exec(spec || "");
  if (!m) return null;
  const w = +m[1], h = +m[2];
  const bits = [...m[3]].map((c) => parseInt(c, 16).toString(2).padStart(4, "0")).join("");
  const rows = [];
  for (let y = 0; y < h; y++) rows.push(bits.slice(y * w, y * w + w).replace(/1/g, "#").replace(/0/g, "."));
  return rows;
}

// MDI path (24x24) -> LED rows, at most 12 wide and 10 high
function rasterizePath(path, maxH = 10, maxW = 12) {
  const S = 240; // supersampled canvas
  const c = document.createElement("canvas");
  c.width = c.height = S;
  const ctx = c.getContext("2d");
  ctx.scale(S / 24, S / 24);
  ctx.fill(new Path2D(path));
  const data = ctx.getImageData(0, 0, S, S).data;
  // bounding box of the shape
  let x0 = S, y0 = S, x1 = -1, y1 = -1;
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    if (data[(y * S + x) * 4 + 3] > 0) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  }
  if (x1 < 0) return null;
  const bw = x1 - x0 + 1, bh = y1 - y0 + 1;
  const cell = Math.max(bw / maxW, bh / maxH);
  const w = Math.max(1, Math.round(bw / cell)), h = Math.max(1, Math.round(bh / cell));
  const rows = [];
  for (let gy = 0; gy < h; gy++) {
    let row = "";
    for (let gx = 0; gx < w; gx++) {
      let sum = 0, n = 0;
      const sx0 = Math.floor(x0 + gx * cell), sx1 = Math.min(x1 + 1, Math.floor(x0 + (gx + 1) * cell));
      const sy0 = Math.floor(y0 + gy * cell), sy1 = Math.min(y1 + 1, Math.floor(y0 + (gy + 1) * cell));
      for (let y = sy0; y < sy1; y++) for (let x = sx0; x < sx1; x++) { sum += data[(y * S + x) * 4 + 3]; n++; }
      row += n && sum / n / 255 >= 0.4 ? "#" : ".";
    }
    rows.push(row);
  }
  return rows;
}

class IpixelWizardCard extends HTMLElement {
  setConfig(config) {
    this._config = {
      slots: 3,
      prefix: "input_text.ipixel_extra",
      toggle_prefix: "input_boolean.ipixel_scherm_extra",
      title: "Extra scherm",
      ...config,
    };
    this._slot = 1;
    this._tekst = this._config.mode === "tekst";
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._build();
      this._loadSlot(this._slot);
      this._loadIcons();
    }
    this._updateSlotButtons();
  }

  getCardSize() { return 10; }
  getGridOptions() { return { columns: "full" }; }

  _ent(n) { return `${this._config.prefix}_${n}`; }

  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        ha-card { padding: 16px; }
        h2 { margin: 0 0 12px; font-size: 1.15em; font-weight: 500; }
        .preview { background: #000; border-radius: 8px; padding: 8px; text-align: center; min-height: 60px; }
        .preview img { width: 100%; max-width: 560px; image-rendering: pixelated; display: block; margin: 0 auto; }
        .hint { color: var(--secondary-text-color); font-size: .85em; margin-top: 6px; min-height: 1.2em; }
        .row { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; align-items: end; }
        .slots button { flex: 1; }
        label { display: flex; flex-direction: column; font-size: .8em; color: var(--secondary-text-color); gap: 4px; flex: 1; min-width: 120px; }
        input, select { font: inherit; font-size: 1rem; padding: 8px; border-radius: 6px; border: 1px solid var(--divider-color);
          background: var(--card-background-color); color: var(--primary-text-color); box-sizing: border-box; width: 100%; }
        button { font: inherit; padding: 8px 12px; border-radius: 8px; border: 1px solid var(--divider-color); cursor: pointer;
          background: var(--secondary-background-color); color: var(--primary-text-color); }
        button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        button.main { background: #8e44ad; color: #fff; border-color: #8e44ad; }
        button.warn { color: var(--error-color); }
        .icons { display: grid; grid-template-columns: repeat(auto-fill, minmax(46px, 1fr)); gap: 6px; margin-top: 6px; }
        .icon { height: 46px; display: flex; align-items: center; justify-content: center; padding: 0; background: #111; }
        .icon.on { outline: 2px solid var(--primary-color); outline-offset: 1px; background: #222; }
        .icon canvas { image-rendering: pixelated; }
        .icon span { color: #aaa; font-size: .75em; }
        .section { margin-top: 14px; font-size: .9em; font-weight: 500; }
        .mdi { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
        .mdi input { flex: 1; }
        .mdi ha-icon { color: var(--secondary-text-color); }
        #hidden { position: absolute; width: 0; height: 0; overflow: hidden; }
      </style>
      <ha-card>
        <h2>${this._config.title}</h2>
        <div class="preview"><img id="img" alt=""></div>
        <div class="hint" id="hint"></div>
        ${this._tekst ? `
        <div class="row">
          <label>Tekst (| = nieuwe regel)<input id="text" maxlength="100" placeholder="bijv. Welkom thuis"></label>
        </div>
        <div class="row">
          <label>Tonen<select id="mode"></select></label>
        </div>` : `
        <div class="row slots" id="slots"></div>
        <div class="row">
          <label>Entiteit<input id="entity" list="entities" placeholder="Zoek op naam of entity_id"></label>
        </div>
        <datalist id="entities"></datalist>
        <div class="row">
          <label>Label vooraan<input id="label" maxlength="20" placeholder="bijv. CO2"></label>
          <label>Eenheid<input id="unit" maxlength="8" placeholder="automatisch"></label>
          <label>Decimalen<select id="dec"><option>0</option><option>1</option><option>2</option></select></label>
        </div>`}
        <div class="section">Icoon links</div>
        <div class="icons" id="icons"></div>
        <div class="mdi">
          <ha-icon id="mdiShow" icon="mdi:magnify"></ha-icon>
          <input id="mdi" placeholder="Elk MDI-icoon, bijv. mdi:fan of mdi:dog">
          ${this._tekst ? "" : '<button id="entIcon" title="Icoon van de gekozen entiteit">Icoon van entiteit</button>'}
        </div>
        <div class="row">
          <button class="main" id="save">Op het bord zetten</button>
          <button class="warn" id="clear">${this._tekst ? "Tekst uitzetten" : "Plek wissen"}</button>
        </div>
        <div id="hidden"><ha-icon id="probe"></ha-icon></div>
      </ha-card>`;
    const $ = (id) => root.getElementById(id);
    this.$ = $;

    $("mdi").addEventListener("input", () => this._mdiTyped());
    $("save").addEventListener("click", () => this._save());
    $("clear").addEventListener("click", () => this._clear());
    if (this._tekst) {
      const sel = $("mode");
      for (const o of this._hass.states[TEXT_MODE_ENT]?.attributes.options || ["Uit"]) {
        const opt = document.createElement("option");
        opt.textContent = o;
        sel.appendChild(opt);
      }
      $("text").addEventListener("input", () => this._changed());
      return;
    }
    const list = $("entities");
    Object.values(this._hass.states)
      .sort((a, b) => (a.attributes.friendly_name || a.entity_id).localeCompare(b.attributes.friendly_name || b.entity_id))
      .forEach((s) => {
        const o = document.createElement("option");
        o.value = s.entity_id;
        o.label = s.attributes.friendly_name || "";
        list.appendChild(o);
      });

    for (const id of ["entity", "label", "unit"]) $(id).addEventListener("input", () => this._changed());
    $("dec").addEventListener("change", () => this._changed());
    $("entIcon").addEventListener("click", () => {
      const st = this._hass.states[$("entity").value];
      const icon = st && st.attributes.icon;
      if (icon) { $("mdi").value = icon; this._mdiTyped(); }
      else this._hint("Deze entiteit heeft geen eigen icoon ingesteld; typ een mdi:-naam.");
    });
  }

  _hint(text) { this.$("hint").textContent = text || ""; }

  _updateSlotButtons() {
    if (this._tekst) return;
    const box = this.$ && this.$("slots");
    if (!box) return;
    box.innerHTML = "";
    for (let n = 1; n <= this._config.slots; n++) {
      const raw = this._hass.states[this._ent(n)]?.state || "";
      let what = "leeg";
      if (raw.startsWith("{")) {
        try {
          const c = JSON.parse(raw);
          what = c.l || this._hass.states[c.e]?.attributes.friendly_name || c.e;
        } catch (e) { /* keep "leeg" */ }
      }
      const b = document.createElement("button");
      b.className = n === this._slot ? "on" : "";
      b.textContent = `Plek ${n}: ${what}`;
      b.addEventListener("click", () => { this._slot = n; this._loadSlot(n); this._updateSlotButtons(); });
      box.appendChild(b);
    }
  }

  _loadText() {
    const t = this._hass.states[TEXT_ENT]?.state || "";
    this.$("text").value = ["unknown", "unavailable"].includes(t) ? "" : t;
    this.$("mode").value = this._hass.states[TEXT_MODE_ENT]?.state || "Uit";
    const sp = this._hass.states[TEXT_ICON_ENT]?.state || "";
    this._icon = sp.startsWith("icon:") || sp.startsWith("bits:") ? sp : iconSpec(this._hass.states[TEXT_ICON_LEGACY]?.state);
    this.$("mdi").value = "";
    this._markIcon();
    this._changed();
  }

  _loadSlot(n) {
    if (this._tekst) { this._loadText(); return; }
    const raw = this._hass.states[this._ent(n)]?.state || "";
    let c = {};
    if (raw.startsWith("{")) { try { c = JSON.parse(raw); } catch (e) { c = {}; } }
    this.$("entity").value = c.e || "";
    this.$("label").value = c.l || "";
    this.$("unit").value = c.u || "";
    this.$("dec").value = String(c.d ?? 0);
    this._icon = iconSpec(c.i);
    this.$("mdi").value = c.m || "";
    this._markIcon();
    this._changed();
  }

  async _loadIcons() {
    try {
      const r = await this._renderCall("", "", true);
      this._builtin = r.icons || {};
    } catch (e) {
      this._builtin = {};
    }
    const grid = this.$("icons");
    grid.innerHTML = "";
    const add = (spec, title, rows) => {
      const b = document.createElement("button");
      b.className = "icon";
      b.dataset.spec = spec;
      b.title = title;
      if (rows) b.appendChild(this._iconCanvas(rows));
      else b.innerHTML = "<span>Geen</span>";
      b.addEventListener("click", () => { this._icon = spec; this.$("mdi").value = ""; this._markIcon(); this._changed(); });
      grid.appendChild(b);
    };
    add("", "Geen icoon", null);
    for (const [name, rows] of Object.entries(this._builtin)) {
      if (!HIDDEN_ICONS.test(name)) add(`icon:${name}`, name, rows);
    }
    this._markIcon();
  }

  _iconCanvas(rows, scale = 3) {
    const c = document.createElement("canvas");
    c.width = rows[0].length * scale;
    c.height = rows.length * scale;
    const ctx = c.getContext("2d");
    const rgb = this._hass.states["light.text_color"]?.attributes.rgb_color || [190, 40, 255];
    ctx.fillStyle = `rgb(${rgb.join(",")})`;
    rows.forEach((r, y) => [...r].forEach((ch, x) => { if (ch === "#") ctx.fillRect(x * scale, y * scale, scale - 1, scale - 1); }));
    return c;
  }

  _markIcon() {
    this.shadowRoot.querySelectorAll(".icon").forEach((b) => b.classList.toggle("on", b.dataset.spec === this._icon));
  }

  _mdiTyped() {
    clearTimeout(this._mdiTimer);
    const name = this.$("mdi").value.trim();
    this.$("mdiShow").icon = name.includes(":") ? name : "mdi:magnify";
    if (!name.includes(":") || name.endsWith(":")) return;
    this._mdiTimer = setTimeout(() => this._rasterize(name), 300);
  }

  async _rasterize(name) {
    const probe = this.$("probe");
    probe.icon = name;
    let path = null;
    for (let i = 0; i < 30 && !path; i++) {
      await new Promise((r) => setTimeout(r, 100));
      const svg = probe.shadowRoot?.querySelector("ha-svg-icon");
      path = svg && svg.path;
    }
    if (!path) { this._hint(`Icoon ${name} niet gevonden.`); return; }
    const rows = rasterizePath(path);
    if (!rows) return;
    this._icon = encodeBits(rows);
    this._markIcon();
    this._changed();
  }

  // Same formatting as the automation (extra_text in ipixel_paarse_klok)
  _text() {
    if (this._tekst) {
      const t = this.$("text").value.trim();
      return t ? `{auto}${t.replace(/\|/g, "\n")}` : null;
    }
    const e = this.$("entity").value.trim();
    const st = this._hass.states[e];
    if (!st) return null;
    const unit = this.$("unit").value.trim() || st.attributes.unit_of_measurement || "";
    const d = parseInt(this.$("dec").value, 10) || 0;
    let val;
    if (st.state !== "" && !isNaN(Number(st.state))) {
      const num = Number(st.state);
      val = d === 0 ? String(Math.round(num)) : (Math.round(num * 10 ** d) / 10 ** d).toString();
      if (d > 0 && !val.includes(".")) val += ".0";
      if (unit) val += "\u200a" + unit;
    } else {
      val = STATE_WORDS[st.state] ?? st.state;
    }
    const label = this.$("label").value.trim();
    return `{auto}${label ? label + " " : ""}${val}`;
  }

  _config_json() {
    const c = { e: this.$("entity").value.trim(), i: this._icon || "", l: this.$("label").value.trim(),
                u: this.$("unit").value.trim(), d: parseInt(this.$("dec").value, 10) || 0 };
    const mdi = this.$("mdi").value.trim();
    if (mdi && this._icon.startsWith("bits:")) c.m = mdi;
    return c;
  }

  _changed() {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._preview(), 200);
  }

  async _renderCall(text, corner, includeIcons = false) {
    const r = await this._hass.callWS({
      type: "call_service", domain: "ipixel_color", service: "render_preview",
      service_data: { text, corner, include_icons: includeIcons }, return_response: true,
    });
    return r.response;
  }

  async _preview() {
    const text = this._text();
    if (text === null) {
      this.$("img").removeAttribute("src");
      this._hint(this._tekst ? "Typ een tekst om de preview te zien." : "Kies een entiteit om de preview te zien.");
      return;
    }
    const seq = (this._seq = (this._seq || 0) + 1);
    try {
      const r = await this._renderCall(text, this._icon || "");
      if (seq === this._seq) { this.$("img").src = r.image; this._hint(""); }
    } catch (e) {
      this._hint(`Preview mislukt: ${e.message || e}`);
    }
  }

  async _saveText() {
    const t = this.$("text").value.trim();
    if (!t) { this._hint("Typ eerst een tekst."); return; }
    let mode = this.$("mode").value;
    if (mode === "Uit") { mode = "Meedraaien"; this.$("mode").value = mode; }
    await this._hass.callService("input_text", "set_value", { entity_id: TEXT_ENT, value: t });
    await this._hass.callService("input_text", "set_value", { entity_id: TEXT_ICON_ENT, value: this._icon || "" });
    await this._hass.callService("input_select", "select_option", { entity_id: TEXT_ICON_LEGACY, option: "Geen" });
    await this._hass.callService("input_select", "select_option", { entity_id: TEXT_MODE_ENT, option: mode });
    this._hint(mode === "Meedraaien" ? "Je tekst draait mee in de rotatie, na de tijd."
                                     : `Je tekst staat op het bord (${mode.replace("Overnemen ", "")}).`);
  }

  async _save() {
    if (this._tekst) return this._saveText();
    const c = this._config_json();
    if (!this._hass.states[c.e]) { this._hint("Kies eerst een bestaande entiteit."); return; }
    let json = JSON.stringify(c);
    if (json.length > 255) { delete c.m; json = JSON.stringify(c); }
    await this._hass.callService("input_text", "set_value", { entity_id: this._ent(this._slot), value: json });
    await this._hass.callService("input_boolean", "turn_on", { entity_id: `${this._config.toggle_prefix}_${this._slot}` });
    this._hint(`Plek ${this._slot} staat op het bord (10 s direct te zien, daarna in de rotatie).`);
  }

  async _clear() {
    if (this._tekst) {
      await this._hass.callService("input_select", "select_option", { entity_id: TEXT_MODE_ENT, option: "Uit" });
      this.$("mode").value = "Uit";
      this._hint("Je tekst staat niet meer op het bord (de tekst blijft bewaard).");
      return;
    }
    if (!confirm(`Plek ${this._slot} wissen?`)) return;
    await this._hass.callService("input_text", "set_value", { entity_id: this._ent(this._slot), value: "" });
    await this._hass.callService("input_boolean", "turn_off", { entity_id: `${this._config.toggle_prefix}_${this._slot}` });
    this._loadSlot(this._slot);
    this._hint(`Plek ${this._slot} is gewist.`);
  }
}

customElements.define("ipixel-wizard-card", IpixelWizardCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "ipixel-wizard-card",
  name: "iPIXEL extra scherm",
  description: "Extra scherm voor het iPIXEL LED-bord instellen, met live preview en iconen.",
});
