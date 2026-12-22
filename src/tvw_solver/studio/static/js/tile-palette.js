// The label view's tools: a terrain palette (keys 1-5, the order of `terrains` in GET /api/defaults), flag brushes
// (`L` locked, `B` blocked), ignore (`I`) and the eraser (`0`). Pure tool logic plus the palette DOM.
//
// A terrain tool paints terrain and leaves flags and ignore alone. A flag or ignore tool sets that one thing on the
// cells it touches: the first cell of a stroke decides whether the stroke adds or removes it, so a drag is consistent.
// The keys `L`, `B` and `I` toggle the flag on the hovered cell at once (see label-view.js); the palette buttons
// select the brush.

import { terrainColor } from "./colors.js";
import { h } from "./dom.js";

/** @typedef {{kind: "terrain"|"flag", value: string}|{kind: "ignore"|"erase"}} Tool */

export const ERASE_TOOL = /** @type {Tool} */ ({ kind: "erase" });
export const IGNORE_TOOL = /** @type {Tool} */ ({ kind: "ignore" });
/** Flag key -> flag. */
export const FLAG_KEYS = /** @type {Record<string, string>} */ ({ l: "locked", b: "blocked" });
export const IGNORE_KEY = "i";

/** @param {Tool} a @param {Tool} b */
export const sameTool = (a, b) => a.kind === b.kind && /** @type {any} */ (a).value === /** @type {any} */ (b).value;

/** The tool a number key picks: 1-5 terrains, 0 the eraser; null for any other key. @param {string} key @param {string[]} terrains @returns {Tool|null} */
export function toolForKey(key, terrains) {
  if (key === "0") return ERASE_TOOL;
  const n = /^[1-9]$/.test(key) ? Number(key) : 0;
  return n && terrains[n - 1] ? { kind: "terrain", value: terrains[n - 1] } : null;
}

/**
 * Apply a tool to one cell. A flag or ignore tool needs `decide` to say whether the stroke adds (true) or removes.
 * @param {import("./label-state.js").LabelState} state @param {string} key @param {Tool} tool
 * @param {{slope: string, strokeValue: boolean|null}} brush `strokeValue` is set by the first flag or ignore cell of a stroke
 */
export function applyTool(state, key, tool, brush) {
  switch (tool.kind) {
    case "terrain":
      state.paintTerrain(key, /** @type {any} */ (tool).value, brush.slope);
      break;
    case "erase":
      state.erase(key);
      break;
    case "flag":
    case "ignore": {
      const t = state.tiles.get(key);
      brush.strokeValue ??= !(tool.kind === "ignore" ? t?.ignore : t?.flags.includes(/** @type {any} */ (tool).value));
      if (tool.kind === "ignore") state.setIgnore(key, brush.strokeValue);
      else state.setFlag(key, /** @type {any} */ (tool).value, brush.strokeValue);
    }
  }
}

/** Toggle one flag (or ignore) on one cell in its own undo step. @param {import("./label-state.js").LabelState} state @param {string} key @param {Tool} tool */
export function toggleOn(state, key, tool) {
  state.inStroke(() => applyTool(state, key, tool, { slope: "unknown", strokeValue: null }));
}

/** The swatch of a terrain, drawn as in the board. @param {string} terrain */
const swatch = (terrain) => h("span", { class: "swatch", style: `background:${terrainColor(terrain)}` });

/**
 * @param {{
 *   terrains: string[], flags: string[], tool: Tool, state: import("./label-state.js").LabelState,
 *   onPick: (t: Tool) => void
 * }} p
 */
export function renderPalette({ terrains, flags, tool, state, onPick }) {
  /** @type {Map<string, number>} */ const terrainCount = new Map();
  /** @type {Map<string, number>} */ const flagCount = new Map();
  let ignored = 0;
  for (const t of state.tiles.values()) {
    terrainCount.set(t.terrain, (terrainCount.get(t.terrain) ?? 0) + 1);
    for (const f of t.flags) flagCount.set(f, (flagCount.get(f) ?? 0) + 1);
    if (t.ignore) ignored++;
  }
  /** @param {Tool} t @param {(string|Node)[]} children @param {string} title */
  const button = (t, children, title) => h("button", { class: sameTool(tool, t) ? "active" : "", title, onclick: () => onPick(t) }, children);
  const count = (/** @type {number|undefined} */ n) => h("span", { class: "count" }, [String(n ?? 0)]);
  const terrainButtons = terrains.map((t, i) =>
    button({ kind: "terrain", value: t }, [swatch(t), h("kbd", {}, [String(i + 1)]), t, count(terrainCount.get(t))], `Paint terrain ${t}; flags are kept`),
  );
  const flagButtons = flags.map((f) => {
    const key = Object.entries(FLAG_KEYS).find(([, v]) => v === f)?.[0] ?? "";
    return button(
      { kind: "flag", value: f },
      [h("span", { class: `swatch hatch hatch-${f}` }), h("kbd", {}, [key.toUpperCase()]), f, count(flagCount.get(f))],
      `Flag brush: click or drag to set ${f} (the first cell decides add or remove). ${key.toUpperCase()} toggles it on the hovered cell`,
    );
  });
  const extras = [
    button(IGNORE_TOOL, [h("span", { class: "swatch cross" }), h("kbd", {}, [IGNORE_KEY.toUpperCase()]), "ignore", count(ignored)], "Ignore brush: a building or icon hides the cell. I toggles it on the hovered cell"),
    button(ERASE_TOOL, [h("span", { class: "swatch", style: "background:transparent;border-style:dashed" }), h("kbd", {}, ["0"]), "erase label"], "Clears the cell's label (it becomes unlabelled)"),
  ];
  return h("div", {}, [
    h("h3", {}, ["Terrain (brush)"]),
    h("div", { class: "palette" }, terrainButtons),
    h("h3", {}, ["Flags and ignore"]),
    h("div", { class: "palette" }, [...flagButtons, ...extras]),
  ]);
}
