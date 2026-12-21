/*
 * iPIXEL schermen-kaart: alle schermen van het LED-bord (todo.ipixel_schermen) als tegels,
 * aan/uit, volgorde, bewerken en nieuwe schermen (eigen tekst of waarde van een entiteit),
 * met live preview via script.ipixel_scherm_inhoud + ipixel_color.render_preview.
 *
 *   type: custom:ipixel-screens-card
 */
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


const KINDS = {
  tijd: { label: "Tijd en datum", builtin: true, icon: "clock" },
  weer: { label: "Buitentemperatuur en weer", builtin: true },
  p1: { label: "Stroomnet (P1-meter)", builtin: true, icon: "grid" },
  zon: { label: "Zonnepanelen, alleen bij opbrengst", builtin: true, icon: "solar" },
  batterij: { label: "Thuisbatterij", builtin: true },
  printer: { label: "3D-printer, alleen tijdens printen", builtin: true, icon: "printer-3d-nozzle" },
  tekst: { label: "Eigen tekst" },
  entiteit: { label: "Waarde van een entiteit" },
};
// Entities of the built-in screens: [JSON key, label, default]; empty field = default
const ENTITY_FIELDS = {
  weer: [["e", "Weer-entiteit (temperatuur + weericoon)", "weather.forecast_thuis"]],
  p1: [["e", "Vermogen net in W (+ = afname, - = teruglevering)", "sensor.p1_meter_3c39e7252026_active_power"]],
  zon: [["e", "Opbrengst in W", "sensor.solaredgemod_i1_ac_power"]],
  batterij: [["e", "Laadniveau in %", "sensor.marstek_m1_battery_state_of_charge"],
             ["e2", "Vermogen in W (< 0 = laden)", "sensor.marstek_m1_ac_power"]],
  printer: [["e", "Printstatus (printing = tonen)", "sensor.f005_156a_print_status"],
            ["e2", "Voortgang in %", "sensor.f005_156a_print_progress"],
            ["e3", "Resterende tijd in seconden", "sensor.f005_156a_print_time_left"]],
};
function entOf(c, key) {
  const f = (ENTITY_FIELDS[c.k] || []).find((x) => x[0] === key);
  return c[key] || (f ? f[2] : "");
}
const STATE_WORDS = {
  on: "Aan", off: "Uit", home: "Thuis", not_home: "Weg", open: "Open", closed: "Dicht", unavailable: "?", unknown: "?",
};
const SHOW_MODES = [["Voorbeeld", "10 seconden"], ["Overnemen 15 min", "15 minuten"], ["Overnemen 1 uur", "1 uur"],
                    ["Overnemen tot uitzetten", "tot ik stop"]];
const HIDDEN_ICONS = /^battery-(?!100)/; // battery-0..90 are level steps, keep the grid short

function parseCfg(item) {
  const d = item.description || "";
  if (d.startsWith("{")) { try { return JSON.parse(d); } catch (e) { /* fall through */ } }
  return { k: "tekst", t: item.summary };
}

// Built-in originals stay as they are; you edit a copy ("kopie": true)
function isOriginal(c) { return !!KINDS[c.k]?.builtin && !c.kopie; }

function esc(s) {
  return String(s ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
}

class IpixelScreensCard extends HTMLElement {
  setConfig(config) {
    this._config = {
      list: "todo.ipixel_schermen",
      takeover_name: "input_text.ipixel_overnemen_scherm",
      takeover_mode: "input_select.ipixel_eigen_tekst_modus",
      timer: "timer.ipixel_eigen_tekst",
      content_script: "ipixel_scherm_inhoud",
      ...config,
    };
    this._items = [];
    this._ed = null;
    this._builtin = {};
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._build();
      this._loadIcons();
    }
    if (!this._unsub && this.isConnected) this._subscribe();
    const now = Date.now();
    if (!this._lastTiles || now - this._lastTiles > 4000) this._renderTiles();
    this._renderBanner();
  }

  connectedCallback() { if (this._hass && !this._unsub) this._subscribe(); }
  disconnectedCallback() {
    if (this._unsub) { this._unsub.then((u) => u()).catch(() => {}); this._unsub = null; }
  }

  getCardSize() { return 8; }
  getGridOptions() { return { columns: "full" }; }

  _subscribe() {
    this._unsub = this._hass.connection.subscribeMessage((msg) => {
      this._items = msg.items || [];
      this._renderTiles();
    }, { type: "todo/item/subscribe", entity_id: this._config.list });
  }

  // ---------- skeleton ----------
  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; }
        .banner { display: none; align-items: center; gap: 8px; padding: 10px 12px; border-radius: 10px; margin-bottom: 10px;
          background: rgba(142, 68, 173, .18); border: 1px solid rgba(142, 68, 173, .5); }
        .banner.show { display: flex; }
        .banner span { flex: 1; }
        .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 8px; }
        .tile { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 12px; cursor: pointer;
          background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color);
          box-shadow: var(--ha-card-box-shadow, none); min-height: 46px; }
        .tile:hover { border-color: var(--primary-color); }
        .tile.off { opacity: .55; }
        .tile.editing { outline: 2px solid #8e44ad; }
        .ico { width: 44px; height: 40px; border-radius: 8px; background: #000; display: flex; align-items: center;
          justify-content: center; flex: none; }
        .ico canvas { image-rendering: pixelated; }
        .txt { flex: 1; min-width: 0; }
        .name { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .sub { font-size: .8em; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .badge { font-size: .7em; background: #8e44ad; color: #fff; border-radius: 6px; padding: 1px 5px; margin-left: 4px; }
        .sw { position: relative; width: 36px; height: 20px; border-radius: 10px; background: var(--disabled-color, #666);
          flex: none; transition: background .15s; }
        .sw::after { content: ""; position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%;
          background: #fff; transition: left .15s; }
        .sw.on { background: #8e44ad; }
        .sw.on::after { left: 18px; }
        .new { justify-content: center; color: var(--secondary-text-color); border-style: dashed; }
        .editor { display: none; margin-top: 12px; padding: 16px; border-radius: 12px; border: 1px solid #8e44ad;
          background: var(--ha-card-background, var(--card-background-color)); }
        .editor.show { display: block; }
        .editor h3 { margin: 0 0 10px; font-size: 1.1em; font-weight: 500; }
        .preview { background: #000; border-radius: 8px; padding: 8px; text-align: center; min-height: 60px; }
        .preview img { width: 100%; max-width: 560px; image-rendering: pixelated; display: block; margin: 0 auto; }
        .hint { color: var(--secondary-text-color); font-size: .85em; margin-top: 6px; min-height: 1.2em; }
        .row { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: end; }
        label { display: flex; flex-direction: column; font-size: .8em; color: var(--secondary-text-color); gap: 4px; flex: 1; min-width: 120px; }
        label.check { flex-direction: row; align-items: center; font-size: .9em; color: var(--primary-text-color); }
        label.check input { width: auto; }
        input, select { font: inherit; font-size: 1rem; padding: 8px; border-radius: 6px; border: 1px solid var(--divider-color);
          background: var(--card-background-color); color: var(--primary-text-color); box-sizing: border-box; width: 100%; }
        button { font: inherit; padding: 8px 12px; border-radius: 8px; border: 1px solid var(--divider-color); cursor: pointer;
          background: var(--secondary-background-color); color: var(--primary-text-color); }
        button.main { background: #8e44ad; color: #fff; border-color: #8e44ad; }
        button.warn { color: var(--error-color); }
        .section { margin-top: 14px; font-size: .9em; font-weight: 500; }
        .icons { display: grid; grid-template-columns: repeat(auto-fill, minmax(44px, 1fr)); gap: 6px; margin-top: 6px; }
        .icon { height: 44px; display: flex; align-items: center; justify-content: center; padding: 0; background: #111; }
        .icon.on { outline: 2px solid #8e44ad; outline-offset: 1px; background: #222; }
        .icon canvas { image-rendering: pixelated; }
        .icon span { color: #aaa; font-size: .72em; }
        .mdi { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
        .mdi input { flex: 1; }
        .spacer { flex: 1; }
        [hidden] { display: none !important; }
        .ro .icons, .ro .mdi { pointer-events: none; opacity: .6; }
        .note { margin-top: 10px; padding: 8px 10px; border-radius: 8px; background: rgba(142, 68, 173, .15); font-size: .9em; }
        #hidden { position: absolute; width: 0; height: 0; overflow: hidden; }
      </style>
      <div class="banner" id="banner"><span id="bannerText"></span><button id="stop">Stoppen</button></div>
      <div class="tiles" id="tiles"></div>
      <div class="editor" id="editor">
        <h3 id="edTitle"></h3>
        <div class="preview"><img id="img" alt=""></div>
        <div class="hint" id="hint"></div>
        <div class="note" id="roNote">Dit is een ingebouwd scherm; dat blijft altijd zoals het is.
          Wil je iets aanpassen, maak dan een kopie: die kun je naar wens wijzigen en zet je ernaast in de rotatie.</div>
        <div class="row">
          <label>Naam<input id="name" maxlength="40"></label>
          <label id="kindBox">Soort<select id="kind">
            <option value="tekst">Eigen tekst</option><option value="entiteit">Waarde van een entiteit</option></select></label>
          <label id="kindFixed">Soort<input id="kindLabel" disabled></label>
        </div>
        <div class="row" data-kind="tekst">
          <label>Tekst (| = nieuwe regel, {{ }}-templates mogen)<input id="text" maxlength="200" placeholder="bijv. Welkom thuis"></label>
        </div>
        <div data-kind="entiteit">
          <div class="row"><label>Entiteit<input id="entity" list="entities" placeholder="Zoek op naam of entity_id"></label></div>
          <div class="row">
            <label>Label vooraan<input id="label" maxlength="20" placeholder="bijv. CO2"></label>
            <label>Eenheid<input id="unit" maxlength="8" placeholder="automatisch"></label>
            <label>Decimalen<select id="dec"><option>0</option><option>1</option><option>2</option></select></label>
          </div>
        </div>
        <div class="row" data-kind="tijd">
          <label class="check"><input type="checkbox" id="date"> Datum rechtsboven (als het icoon op Automatisch staat)</label>
        </div>
        <div id="entFields"></div>
        <datalist id="entities"></datalist>
        <div class="section">Icoon links</div>
        <div class="icons" id="icons"></div>
        <div class="mdi">
          <input id="mdi" placeholder="Elk MDI-icoon, bijv. mdi:fan">
          <button id="entIcon" data-kind="entiteit">Icoon van entiteit</button>
        </div>
        <div class="row">
          <button class="main" id="copy">Kopie maken om aan te passen</button>
          <button class="main" id="save">Opslaan</button>
          <select id="showMode" style="width:auto">${SHOW_MODES.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select>
          <button id="show">Nu tonen</button>
          <span class="spacer"></span>
          <button id="up" title="Eerder in de rotatie">&#9650;</button>
          <button id="down" title="Later in de rotatie">&#9660;</button>
          <button class="warn" id="del">Verwijderen</button>
          <button id="close">Sluiten</button>
        </div>
        <div id="hidden"><ha-icon id="probe"></ha-icon></div>
      </div>`;
    const $ = (id) => root.getElementById(id);
    this.$ = $;

    const list = $("entities");
    Object.values(this._hass.states)
      .sort((a, b) => (a.attributes.friendly_name || a.entity_id).localeCompare(b.attributes.friendly_name || b.entity_id))
      .forEach((s) => {
        const o = document.createElement("option");
        o.value = s.entity_id;
        o.label = s.attributes.friendly_name || "";
        list.appendChild(o);
      });

    for (const id of ["name", "text", "entity", "label", "unit"]) $(id).addEventListener("input", () => this._changed());
    for (const id of ["dec", "date"]) $(id).addEventListener("change", () => this._changed());
    $("kind").addEventListener("change", () => { this._ed.k = $("kind").value; this._showKindFields(); this._renderIconGrid(); this._changed(); });
    $("mdi").addEventListener("input", () => this._mdiTyped());
    $("entIcon").addEventListener("click", () => {
      const st = this._hass.states[$("entity").value];
      const icon = st && st.attributes.icon;
      if (icon) { $("mdi").value = icon; this._mdiTyped(); }
      else this._hint("Deze entiteit heeft geen eigen icoon ingesteld; typ een mdi:-naam.");
    });
    $("save").addEventListener("click", () => this._save());
    $("copy").addEventListener("click", () => this._copy());
    $("show").addEventListener("click", () => this._save($("showMode").value));
    $("up").addEventListener("click", () => this._move(-1));
    $("down").addEventListener("click", () => this._move(1));
    $("del").addEventListener("click", () => this._delete());
    $("close").addEventListener("click", () => this._close());
    $("stop").addEventListener("click", () => this._hass.callService("input_select", "select_option",
      { entity_id: this._config.takeover_mode, option: "Uit" }));
  }

  _hint(text, isError = false) {
    this.$("hint").textContent = text || "";
    this.$("hint").dataset.err = isError ? "1" : "";
  }

  // ---------- icons ----------
  async _loadIcons() {
    try {
      const r = await this._hass.callWS({
        type: "call_service", domain: "ipixel_color", service: "render_preview",
        service_data: { text: "", corner: "", include_icons: true }, return_response: true,
      });
      this._builtin = r.response.icons || {};
    } catch (e) {
      this._builtin = {};
    }
    this._renderTiles();
    if (this._ed) this._renderIconGrid();
  }

  _rows(spec) {
    if (!spec) return null;
    if (spec.startsWith("icon:")) return this._builtin[spec.slice(5)] || null;
    if (spec.startsWith("bits:")) return decodeBits(spec);
    return null;
  }

  _defaultIcon(c) {
    const st = (e) => this._hass.states[e]?.state;
    switch (c.k) {
      case "weer": return `icon:${st(entOf(c, "e"))}`;
      case "batterij": {
        const soc = parseInt(st(entOf(c, "e")), 10) || 0;
        return `icon:battery-${Math.max(0, Math.min(100, Math.round(soc / 10) * 10))}`;
      }
      default: return KINDS[c.k]?.icon ? `icon:${KINDS[c.k].icon}` : "";
    }
  }

  _canvas(rows, scale = 3) {
    const c = document.createElement("canvas");
    c.width = rows[0].length * scale;
    c.height = rows.length * scale;
    const ctx = c.getContext("2d");
    const rgb = this._hass.states["light.text_color"]?.attributes.rgb_color || [190, 40, 255];
    ctx.fillStyle = `rgb(${rgb.join(",")})`;
    rows.forEach((r, y) => [...r].forEach((ch, x) => { if (ch === "#") ctx.fillRect(x * scale, y * scale, scale - 1, scale - 1); }));
    return c;
  }

  // ---------- tiles ----------
  _value(c) {
    const s = this._hass.states;
    const num = (e) => parseFloat(s[e]?.state);
    switch (c.k) {
      case "tijd": { const d = new Date(); return d.toLocaleTimeString("nl-NL", { hour: "2-digit", minute: "2-digit", hour12: false }); }
      case "weer": return `${Math.round(s[entOf(c, "e")]?.attributes.temperature ?? 0)} °C`;
      case "p1": { const w = num(entOf(c, "e")) || 0; return `${Math.abs(Math.round(w))} W ${w > 20 ? "afname" : w < -20 ? "teruglevering" : "in balans"}`; }
      case "zon": return `${Math.round(num(entOf(c, "e")) || 0)} W`;
      case "batterij": return `${Math.round(num(entOf(c, "e")) || 0)} % · ${Math.abs(Math.round(num(entOf(c, "e2")) || 0))} W`;
      case "printer": return s[entOf(c, "e")]?.state === "printing" ? `${s[entOf(c, "e2")]?.state} %` : "print niet";
      case "entiteit": {
        const st = s[c.e];
        if (!st) return c.e || "geen entiteit";
        const v = isNaN(Number(st.state)) ? (STATE_WORDS[st.state] ?? st.state) : st.state;
        return `${c.l ? c.l + " " : ""}${v} ${c.u || st.attributes.unit_of_measurement || ""}`.trim();
      }
      default: return (c.t || "").replace(/\|/g, " ");
    }
  }

  _takeover() {
    const mode = this._hass.states[this._config.takeover_mode]?.state || "Uit";
    const name = this._hass.states[this._config.takeover_name]?.state || "";
    return mode !== "Uit" && name ? { mode, name } : null;
  }

  _renderBanner() {
    const t = this._takeover();
    this.$("banner").classList.toggle("show", !!t);
    if (!t) return;
    const timer = this._hass.states[this._config.timer];
    let until = "";
    if (t.mode === "Overnemen tot uitzetten") until = "tot je op Stoppen drukt";
    else if (timer?.state === "active" && timer.attributes.finishes_at) {
      until = t.mode === "Voorbeeld" ? "als voorbeeld, 10 seconden"
        : `tot ${new Date(timer.attributes.finishes_at).toLocaleTimeString("nl-NL", { hour: "2-digit", minute: "2-digit", hour12: false })}`;
    }
    this.$("bannerText").textContent = `Alleen "${t.name}" staat op het bord ${until}`.trim() + ".";
  }

  _renderTiles() {
    if (!this.$) return;
    this._lastTiles = Date.now();
    const box = this.$("tiles");
    box.innerHTML = "";
    const take = this._takeover();
    for (const item of this._items) {
      const c = parseCfg(item);
      const on = item.status === "needs_action";
      const t = document.createElement("div");
      t.className = `tile${on ? "" : " off"}${this._ed && this._ed.uid === item.uid ? " editing" : ""}`;
      const rows = this._rows("i" in c ? c.i : this._defaultIcon(c));
      t.innerHTML = `<div class="ico"></div><div class="txt"><div class="name">${esc(item.summary)}${
        take && take.name === item.summary ? '<span class="badge">nu</span>' : ""}</div>
        <div class="sub">${esc(on ? this._value(c) : "uit")}</div></div><div class="sw${on ? " on" : ""}" title="Aan/uit in de rotatie"></div>`;
      if (rows) t.querySelector(".ico").appendChild(this._canvas(rows, 2));
      t.querySelector(".sw").addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._hass.callService("todo", "update_item", { entity_id: this._config.list, item: item.uid,
                                                        status: on ? "completed" : "needs_action" });
      });
      t.addEventListener("click", () => this._open(item));
      box.appendChild(t);
    }
    const n = document.createElement("div");
    n.className = "tile new";
    n.textContent = "+ Nieuw scherm";
    n.addEventListener("click", () => this._open(null));
    box.appendChild(n);
  }

  // ---------- editor ----------
  _open(item) {
    const c = item ? parseCfg(item) : { k: "tekst", t: "", i: "" };
    this._ed = { uid: item ? item.uid : null, k: c.k, icon: "i" in c ? c.i : undefined, orig: c };
    const $ = this.$;
    $("edTitle").textContent = item ? `Scherm bewerken: ${item.summary}` : "Nieuw scherm";
    $("name").value = item ? item.summary : "";
    $("kind").value = c.k === "entiteit" ? "entiteit" : "tekst";
    $("kindLabel").value = `${KINDS[c.k]?.label || c.k} (${c.kopie ? "kopie van ingebouwd" : "ingebouwd"})`;
    $("text").value = c.t || "";
    $("entity").value = c.e || "";
    $("label").value = c.l || "";
    $("unit").value = c.u || "";
    $("dec").value = String(c.d ?? 0);
    $("date").checked = c.dt !== false;
    $("mdi").value = c.m || "";
    const ro = !!item && isOriginal(c);
    this._ed.ro = ro;
    $("editor").classList.toggle("ro", ro);
    $("roNote").hidden = !ro;
    $("copy").hidden = !ro;
    $("save").hidden = ro;
    for (const id of ["name", "date"]) $(id).disabled = ro;
    $("del").hidden = !item || ro;
    $("up").hidden = $("down").hidden = !item;
    $("show").textContent = item ? "Nu tonen" : "Opslaan en tonen";
    this._showKindFields();
    this._renderIconGrid();
    this._hint("");
    $("editor").classList.add("show");
    this._renderTiles();
    this._changed();
    $("editor").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  _close() {
    this._ed = null;
    this.$("editor").classList.remove("show");
    this._renderTiles();
  }

  _showKindFields() {
    const k = this._ed.k;
    const builtin = !!KINDS[k]?.builtin;
    this.$("kindBox").hidden = builtin;
    this.$("kindFixed").hidden = !builtin;
    this.shadowRoot.querySelectorAll("[data-kind]").forEach((el) => { el.hidden = el.dataset.kind !== k; });
    const box = this.$("entFields");
    box.innerHTML = "";
    for (const [key, label, def] of ENTITY_FIELDS[k] || []) {
      const row = document.createElement("div");
      row.className = "row";
      row.innerHTML = `<label>${esc(label)}<input data-key="${key}" list="entities" placeholder="${esc(def)}"></label>`;
      const input = row.querySelector("input");
      input.value = (this._ed.orig.k === k && this._ed.orig[key]) || "";
      input.disabled = !!this._ed.ro;
      input.addEventListener("input", () => this._changed());
      box.appendChild(row);
    }
    if ((ENTITY_FIELDS[k] || []).length) {
      const hint = document.createElement("div");
      hint.className = "hint";
      hint.textContent = "Leeg laten = de standaard (grijs).";
      box.appendChild(hint);
    }
  }

  _renderIconGrid() {
    const grid = this.$("icons");
    grid.innerHTML = "";
    const builtin = !!KINDS[this._ed.k]?.builtin;
    const add = (spec, title, content) => {
      const b = document.createElement("button");
      b.className = "icon";
      b.dataset.spec = spec === undefined ? "__auto" : spec;
      b.title = title;
      if (typeof content === "string") b.innerHTML = `<span>${content}</span>`;
      else b.appendChild(content);
      b.addEventListener("click", () => { this._ed.icon = spec; this.$("mdi").value = ""; this._markIcon(); this._changed(); });
      grid.appendChild(b);
    };
    if (builtin) add(undefined, "Automatisch (standaardicoon van dit scherm)", "Auto");
    add("", "Geen icoon", "Geen");
    for (const [name, rows] of Object.entries(this._builtin)) {
      if (!HIDDEN_ICONS.test(name)) add(`icon:${name}`, name, this._canvas(rows));
    }
    this._markIcon();
  }

  _markIcon() {
    const cur = this._ed.icon === undefined ? "__auto" : this._ed.icon;
    this.shadowRoot.querySelectorAll(".icon").forEach((b) => b.classList.toggle("on", b.dataset.spec === cur));
  }

  _mdiTyped() {
    clearTimeout(this._mdiTimer);
    const name = this.$("mdi").value.trim();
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
    this._ed.icon = encodeBits(rows);
    this._markIcon();
    this._changed();
  }

  _cfg() {
    const $ = this.$;
    const k = this._ed.k;
    const c = { k };
    if (this._ed.orig.kopie && this._ed.orig.k === k) c.kopie = true;
    if (k === "tekst") c.t = $("text").value.trim();
    if (k === "entiteit") {
      c.e = $("entity").value.trim(); c.l = $("label").value.trim(); c.u = $("unit").value.trim();
      c.d = parseInt($("dec").value, 10) || 0;
    }
    if (k === "tijd" && !$("date").checked) c.dt = false;
    this.shadowRoot.querySelectorAll("#entFields input").forEach((i) => { if (i.value.trim()) c[i.dataset.key] = i.value.trim(); });
    if (this._ed.icon !== undefined) c.i = this._ed.icon;
    const mdi = $("mdi").value.trim();
    if (mdi && (this._ed.icon || "").startsWith("bits:")) c.m = mdi;
    return c;
  }

  _changed() {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._preview(), 250);
  }

  async _preview() {
    if (!this._ed) return;
    const c = this._cfg();
    if (c.k === "tekst" && !c.t) { this.$("img").removeAttribute("src"); this._hint("Typ een tekst om de preview te zien.", true); return; }
    if (c.k === "entiteit" && !this._hass.states[c.e]) { this.$("img").removeAttribute("src"); this._hint("Kies een entiteit om de preview te zien.", true); return; }
    const seq = (this._seq = (this._seq || 0) + 1);
    try {
      const r = await this._hass.callWS({
        type: "call_service", domain: "script", service: this._config.content_script,
        service_data: { scherm: c, fase: 0 }, return_response: true,
      });
      const content = r.response;
      const p = await this._hass.callWS({
        type: "call_service", domain: "ipixel_color", service: "render_preview",
        service_data: { text: String(content.text ?? ""), corner: String(content.corner ?? "") }, return_response: true,
      });
      if (seq === this._seq) {
        this.$("img").src = p.response.image;
        if (this.$("hint").dataset.err) this._hint("");
      }
    } catch (e) {
      if (seq === this._seq) this._hint(`Preview mislukt: ${e.message || e}`, true);
    }
  }

  async _showOnly(name, showMode) {
    await this._hass.callService("input_text", "set_value", { entity_id: this._config.takeover_name, value: name });
    await this._hass.callService("input_select", "select_option", { entity_id: this._config.takeover_mode, option: showMode });
  }

  async _copy() {
    const orig = this._items.find((it) => it.uid === this._ed.uid);
    if (!orig) return;
    let name = `${orig.summary} (kopie)`;
    for (let n = 2; this._items.some((it) => it.summary === name); n++) name = `${orig.summary} (kopie ${n})`;
    const c = { ...parseCfg(orig), kopie: true };
    const list = this._config.list;
    await this._hass.callService("todo", "add_item", { entity_id: list, item: name, description: JSON.stringify(c) });
    const r = await this._hass.callWS({ type: "todo/item/list", entity_id: list });
    const it = r.items.find((x) => x.summary === name);
    if (!it) return;
    // Right after the original, switched off until you have adjusted it
    await this._hass.callWS({ type: "todo/item/move", entity_id: list, uid: it.uid, previous_uid: orig.uid });
    await this._hass.callService("todo", "update_item", { entity_id: list, item: it.uid, status: "completed" });
    this._open({ ...it, status: "completed" });
    this._hint("Kopie gemaakt (staat nog uit). Pas hem aan, sla op en zet hem aan met het schuifje.");
  }

  async _save(showMode = "Voorbeeld") {
    const $ = this.$;
    if (this._ed.ro) {
      await this._showOnly($("name").value.trim(), showMode);
      this._hint("Het bord toont dit scherm nu.");
      return;
    }
    const name = $("name").value.trim();
    const c = this._cfg();
    if (!name) { this._hint("Geef het scherm een naam."); return; }
    if (this._items.some((it) => it.summary === name && it.uid !== this._ed.uid)) { this._hint("Er is al een scherm met deze naam."); return; }
    if (c.k === "tekst" && !c.t) { this._hint("Typ eerst een tekst."); return; }
    if (c.k === "entiteit" && !this._hass.states[c.e]) { this._hint("Kies eerst een bestaande entiteit."); return; }
    const bad = ["e", "e2", "e3"].find((key) => c.k !== "entiteit" && c[key] && !this._hass.states[c[key]]);
    if (bad) { this._hint(`Entiteit ${c[bad]} bestaat niet.`); return; }
    const list = this._config.list;
    const description = JSON.stringify(c);
    if (this._ed.uid) {
      await this._hass.callService("todo", "update_item", { entity_id: list, item: this._ed.uid, rename: name, description });
    } else {
      await this._hass.callService("todo", "add_item", { entity_id: list, item: name, description });
      const r = await this._hass.callWS({ type: "todo/item/list", entity_id: list });
      const it = r.items.find((x) => x.summary === name);
      if (it) this._ed.uid = it.uid;
    }
    $("edTitle").textContent = `Scherm bewerken: ${name}`;
    $("up").hidden = $("down").hidden = false;
    $("del").hidden = false;
    $("show").textContent = "Nu tonen";
    await this._showOnly(name, showMode);
    this._hint(showMode === "Voorbeeld" ? "Opgeslagen; het bord toont dit scherm nu 10 seconden."
                                        : "Opgeslagen; het bord toont nu alleen dit scherm.");
  }

  async _move(dir) {
    const i = this._items.findIndex((it) => it.uid === this._ed.uid);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= this._items.length) return;
    // previous_uid = the item that should come right before this one
    const before = dir < 0 ? this._items[j - 1] : this._items[j];
    const msg = { type: "todo/item/move", entity_id: this._config.list, uid: this._ed.uid };
    if (before) msg.previous_uid = before.uid;
    await this._hass.callWS(msg);
  }

  async _delete() {
    const name = this.$("name").value.trim();
    if (!confirm(`Scherm "${name}" verwijderen?`)) return;
    await this._hass.callService("todo", "remove_item", { entity_id: this._config.list, item: this._ed.uid });
    this._close();
  }
}

customElements.define("ipixel-screens-card", IpixelScreensCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "ipixel-screens-card",
  name: "iPIXEL schermen",
  description: "Alle schermen van het iPIXEL LED-bord: aan/uit, volgorde, bewerken en nieuwe schermen, met live preview.",
});
