// The editable labels of one frame, with undo/redo and a dirty flag.
// Edits are grouped into strokes: one click or one brush drag is one undo step.

import { cellKey } from "./keys.js";

/**
 * @typedef {{key: string, field: "cls"|"slope", before: string|undefined, after: string|undefined}} Edit
 */

export class LabelState {
  constructor() {
    /** @type {Map<string, string>} cell key -> class (unlabelled cells are absent) */
    this.cls = new Map();
    /** @type {Map<string, string>} cell key -> hill slope (the label cell's `slope`; absent when null) */
    this.slope = new Map();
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

  /** Replace the labels with a loaded file's cells and clear the history. @param {{u:number,v:number,class:string,slope?:string|null}[]} cells */
  load(cells) {
    this.cls = new Map(cells.map((c) => [cellKey(c.u, c.v), c.class]));
    this.slope = new Map(cells.filter((c) => c.class === "hill" && c.slope).map((c) => [cellKey(c.u, c.v), /** @type {string} */ (c.slope)]));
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

  /**
   * Set a cell's class (`undefined` clears it) and, for a hill, its slope. Needs an open stroke.
   * @param {string} key @param {string|undefined} cls @param {string|undefined} [slope]
   */
  paint(key, cls, slope) {
    if (!this.stroke) throw new Error("paint outside a stroke");
    this.#set(key, "cls", cls);
    this.#set(key, "slope", cls === "hill" ? slope : undefined);
  }

  /** Change only the slope of a hill cell. Needs an open stroke. @param {string} key @param {string} slope */
  setSlope(key, slope) {
    if (this.cls.get(key) === "hill") this.#set(key, "slope", slope);
  }

  /** @param {string} key @param {"cls"|"slope"} field @param {string|undefined} after */
  #set(key, field, after) {
    const map = field === "cls" ? this.cls : this.slope;
    const before = map.get(key);
    if (before === after) return;
    this.#apply({ key, field, before, after }, after);
    this.stroke?.edits.push({ key, field, before, after });
  }

  /** @param {Edit} e @param {string|undefined} value */
  #apply(e, value) {
    const map = e.field === "cls" ? this.cls : this.slope;
    if (value === undefined) map.delete(e.key);
    else map.set(e.key, value);
  }

  undo() {
    const step = this.undoStack.pop();
    if (!step) return;
    for (const e of [...step.edits].reverse()) this.#apply(e, e.before);
    this.redoStack.push(step);
    this.onChange();
  }

  redo() {
    const step = this.redoStack.pop();
    if (!step) return;
    for (const e of step.edits) this.#apply(e, e.after);
    this.undoStack.push(step);
    this.onChange();
  }

  /** The cells as a label file lists them, in (u, v) order; a hill carries its `slope` when it has one. */
  toCells() {
    return [...this.cls.entries()]
      .map(([k, c]) => {
        const [u, v] = k.split(",").map(Number);
        const slope = c === "hill" ? this.slope.get(k) : undefined;
        return slope ? { u, v, class: c, slope } : { u, v, class: c };
      })
      .sort((a, b) => a.u - b.u || a.v - b.v);
  }
}
