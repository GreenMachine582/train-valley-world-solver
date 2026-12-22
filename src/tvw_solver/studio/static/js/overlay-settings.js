// How the label overlay is drawn over the picture: mode (fill / outline only / off), opacity, and a held key that
// shows the raw frame. Mode and opacity persist in localStorage; the label view and the board view's crops share them.

import { h } from "./dom.js";

/** @param {KeyboardEvent} e */
function isTyping(e) {
  const t = e.target;
  return t instanceof HTMLInputElement && t.type !== "range" || t instanceof HTMLSelectElement || t instanceof HTMLTextAreaElement;
}

export const MODES = { fill: "fill", outline: "outline only", off: "off" };
const STORE = "tvw-studio-overlay";
/** The key that shows the raw frame while it is held (Space is the pan key). */
export const RAW_KEY = "r";

class OverlaySettings {
  constructor() {
    /** @type {keyof typeof MODES} */ this.mode = "fill";
    this.opacity = 1;
    /** @type {keyof typeof MODES} the mode `O` restores when it turns the overlay back on */ this.lastShown = "fill";
    this.raw = false; // held, not stored
    /** @type {Set<() => void>} */ this.listeners = new Set();
    try {
      const s = JSON.parse(localStorage.getItem(STORE) ?? "{}");
      if (s.mode in MODES) this.mode = s.mode;
      if (typeof s.opacity === "number" && s.opacity >= 0 && s.opacity <= 1) this.opacity = s.opacity;
      this.lastShown = this.mode === "off" ? (s.lastShown in MODES && s.lastShown !== "off" ? s.lastShown : "fill") : this.mode;
    } catch {
      // unreadable stored settings: keep the defaults
    }
    this.#publish();
  }

  /** True when the overlay should be drawn at all. */
  get visible() {
    return !this.raw && this.mode !== "off" && this.opacity > 0;
  }

  /** @param {Partial<{mode: keyof typeof MODES, opacity: number, raw: boolean}>} part */
  set(part) {
    if (part.mode) {
      this.mode = part.mode;
      if (part.mode !== "off") this.lastShown = part.mode;
    }
    if (part.opacity !== undefined) this.opacity = Math.min(1, Math.max(0, part.opacity));
    if (part.raw !== undefined) this.raw = part.raw;
    try {
      localStorage.setItem(STORE, JSON.stringify({ mode: this.mode, opacity: this.opacity, lastShown: this.lastShown }));
    } catch {
      // storage full or blocked: the settings just do not persist
    }
    this.#publish();
    for (const fn of this.listeners) fn();
  }

  /** Mirror the state on <html> so pure-CSS overlays (the board view's crops) follow it without listeners. */
  #publish() {
    const root = document.documentElement;
    root.dataset.overlay = this.visible ? this.mode : "off";
    root.style.setProperty("--overlay-opacity", String(this.opacity));
  }

  toggle() {
    this.set({ mode: this.mode === "off" ? this.lastShown : "off" });
  }

  /** @param {() => void} fn */
  onChange(fn) {
    this.listeners.add(fn);
  }
}

export const overlay = new OverlaySettings();

let keysBound = false;
/** Bind `O` (toggle) and the held raw key once for the page; each view reacts through `overlay.onChange`. */
export function bindOverlayKeys() {
  if (keysBound) return;
  keysBound = true;
  window.addEventListener("keydown", (e) => {
    if (isTyping(e) || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (k === "o" && !e.repeat) overlay.toggle();
    else if (k === RAW_KEY && !overlay.raw) overlay.set({ raw: true });
  });
  window.addEventListener("keyup", (e) => {
    if (e.key.toLowerCase() === RAW_KEY && overlay.raw) overlay.set({ raw: false });
  });
  window.addEventListener("blur", () => {
    if (overlay.raw) overlay.set({ raw: false });
  });
}

/** The mode select and opacity slider; they follow the settings when a key changes them. @returns {HTMLElement} */
export function overlayControls() {
  const select = /** @type {HTMLSelectElement} */ (
    h("select", { id: "overlay-mode", title: "Overlay mode (O toggles it)", onchange: (/** @type {any} */ e) => overlay.set({ mode: e.target.value }) },
      Object.entries(MODES).map(([k, label]) => h("option", { value: k }, [label])))
  );
  const slider = /** @type {HTMLInputElement} */ (
    h("input", { type: "range", id: "overlay-opacity", min: "0", max: "1", step: "0.05", title: "Overlay opacity", style: "flex:1", oninput: (/** @type {any} */ e) => overlay.set({ opacity: Number(e.target.value) }) })
  );
  const readout = h("span", { class: "dim", style: "color:var(--dim);min-width:34px;text-align:right" });
  const sync = () => {
    select.value = overlay.mode;
    if (document.activeElement !== slider) slider.value = String(overlay.opacity);
    readout.textContent = `${Math.round(overlay.opacity * 100)}%`;
  };
  overlay.onChange(sync);
  sync();
  return h("div", { class: "overlay-controls" }, [
    h("div", { class: "row" }, ["overlay ", select]),
    h("label", { class: "row" }, ["opacity", slider, readout]),
    h("div", { style: "color:var(--dim);font-size:11px" }, [h("kbd", {}, ["O"]), " toggles, hold ", h("kbd", {}, ["R"]), " for the raw frame"]),
  ]);
}
