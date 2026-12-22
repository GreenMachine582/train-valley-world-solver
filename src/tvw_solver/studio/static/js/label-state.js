// The editable labels of one frame on the schema 2 axes (terrain, slope, flags, ignore), with undo/redo and a dirty
// flag. Edits are grouped into strokes: one click or one brush drag is one undo step. A cell with no entry is
// unlabelled (not the same as terrain `unknown`, which is a label that says the terrain cannot be seen).

import { cellKey } from "./keys.js";

/** @typedef {import("./tile-draw.js").Tile} Tile */
/** @typedef {{key: string, before: Tile|undefined, after: Tile|undefined}} Edit */

/** The order flags are written in (`flags` in GET /api/defaults). */
const FLAG_ORDER = ["locked", "blocked"];

/** @param {Tile} t @returns {Tile} */
const copy = (t) => ({ terrain: t.terrain, slope: t.slope ?? null, flags: [...t.flags], ignore: t.ignore });

/** @param {Tile|undefined} a @param {Tile|undefined} b */
function same(a, b) {
  if (!a || !b) return a === b;
  return a.terrain === b.terrain && (a.slope ?? null) === (b.slope ?? null) && a.ignore === b.ignore && a.flags.join() === b.flags.join();
}

export class LabelState {
  constructor() {
    /** @type {Map<string, Tile>} cell key -> tile (unlabelled cells are absent) */
    this.tiles = new Map();
    /** @type {{id: number, edits: Edit[]}[]} */
    this.undoStack = [];
    /** @type {{id: number, edits: Edit[]}[]} */
    this.redoStack = [];
    this.nextId = 1;
    this.savedId = 0; // id of the top undo step when last loaded or saved (0 = none)
    /** @type {{id: number, edits: Edit[]} | null} */
    this.stroke = null;
    /** @type {() => void} */
    this.onChange = () => {};
  }

  /**
   * Replace the labels with a loaded file's cells and clear the history.
   * @param {{u:number, v:number, terrain:string, slope?:string|null, flags?:string[], ignore?:boolean}[]} cells
   */
  load(cells) {
    this.tiles = new Map(
      cells.map((c) => [
        cellKey(c.u, c.v),
        { terrain: c.terrain, slope: c.terrain === "hill" ? (c.slope ?? null) : null, flags: [...(c.flags ?? [])], ignore: !!c.ignore },
      ]),
    );
    this.undoStack = [];
    this.redoStack = [];
    this.stroke = null;
    this.savedId = 0;
    this.onChange();
  }

  get dirty() {
    const top = this.undoStack.length ? this.undoStack[this.undoStack.length - 1].id : 0;
    return top !== this.savedId;
  }

  markSaved() {
    this.savedId = this.undoStack.length ? this.undoStack[this.undoStack.length - 1].id : 0;
    this.onChange();
  }

  beginStroke() {
    this.stroke = { id: this.nextId++, edits: [] };
  }

  endStroke() {
    if (this.stroke && this.stroke.edits.length) {
      this.undoStack.push(this.stroke);
      this.redoStack = [];
    }
    this.stroke = null;
    this.onChange();
  }

  /** One undo step around `fn` (a keyboard toggle or a slope change). @param {() => void} fn */
  inStroke(fn) {
    this.beginStroke();
    fn();
    this.endStroke();
  }

  /**
   * Set a cell's terrain, keeping its flags and ignore; an unlabelled cell becomes a tile with none. A hill takes
   * `slope`, any other terrain has none. Needs an open stroke.
   * @param {string} key @param {string} terrain @param {string|null} [slope]
   */
  paintTerrain(key, terrain, slope = null) {
    const t = this.tiles.get(key) ?? { terrain, slope: null, flags: [], ignore: false };
    this.#set(key, { ...copy(t), terrain, slope: terrain === "hill" ? (slope ?? t.slope) : null });
  }

  /** Change only the slope of a hill cell. Needs an open stroke. @param {string} key @param {string} slope */
  setSlope(key, slope) {
    const t = this.tiles.get(key);
    if (t?.terrain === "hill") this.#set(key, { ...copy(t), slope });
  }

  /** Add or remove a flag; an unlabelled cell becomes terrain `unknown` with it. Needs an open stroke. @param {string} key @param {string} flag @param {boolean} on */
  setFlag(key, flag, on) {
    const t = this.tiles.get(key) ?? { terrain: "unknown", slope: null, flags: [], ignore: false };
    const flags = FLAG_ORDER.filter((f) => (f === flag ? on : t.flags.includes(f)));
    this.#set(key, { ...copy(t), flags });
  }

  /** Set ignore; an unlabelled cell becomes terrain `unknown` with it. Needs an open stroke. @param {string} key @param {boolean} on */
  setIgnore(key, on) {
    const t = this.tiles.get(key) ?? { terrain: "unknown", slope: null, flags: [], ignore: false };
    this.#set(key, { ...copy(t), ignore: on });
  }

  /** Remove the cell's label. Needs an open stroke. @param {string} key */
  erase(key) {
    this.#set(key, undefined);
  }

  /** @param {string} key @param {Tile|undefined} after */
  #set(key, after) {
    if (!this.stroke) throw new Error("paint outside a stroke");
    const before = this.tiles.get(key);
    if (same(before, after)) return;
    this.#apply(key, after);
    this.stroke.edits.push({ key, before: before && copy(before), after: after && copy(after) });
  }

  /** @param {string} key @param {Tile|undefined} tile */
  #apply(key, tile) {
    if (tile === undefined) this.tiles.delete(key);
    else this.tiles.set(key, copy(tile));
  }

  undo() {
    const step = this.undoStack.pop();
    if (!step) return;
    for (const e of [...step.edits].reverse()) this.#apply(e.key, e.before);
    this.redoStack.push(step);
    this.onChange();
  }

  redo() {
    const step = this.redoStack.pop();
    if (!step) return;
    for (const e of step.edits) this.#apply(e.key, e.after);
    this.undoStack.push(step);
    this.onChange();
  }

  /** The cells as a schema 2 label file lists them, in (u, v) order; `slope` for a hill that has one, `ignore` when true. */
  toCells() {
    return [...this.tiles.entries()]
      .map(([k, t]) => {
        const [u, v] = k.split(",").map(Number);
        return { u, v, terrain: t.terrain, ...(t.terrain === "hill" && t.slope ? { slope: t.slope } : {}), flags: [...t.flags], ...(t.ignore ? { ignore: true } : {}) };
      })
      .sort((a, b) => a.u - b.u || a.v - b.v);
  }
}
