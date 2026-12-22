// The board map as the view uses it: cells by key, conflicts, filters and board (u, v) geometry. No DOM.

import { cellKey } from "../keys.js";

/** Screen units per board unit: +u is down-right and +v up-right, so a cell is a diamond. */
export const UNIT = 44;

/** Board point (a, b), in cell corners, to board-space pixels. @returns {[number, number]} */
export const project = (/** @type {number} */ a, /** @type {number} */ b) => [(a + b) * UNIT, (a - b) * UNIT];

/** The board cell containing board-space pixel (x, y). @returns {[number, number]} */
export function cellAtPoint(/** @type {number} */ x, /** @type {number} */ y) {
  const X = x / UNIT;
  const Y = y / UNIT;
  return [Math.floor((X + Y) / 2), Math.floor((X - Y) / 2)];
}

/** The 4 corners of cell (u, v), in order: (u, v), (u+1, v), (u+1, v+1), (u, v+1). */
export const corners = (/** @type {number} */ u, /** @type {number} */ v) => [project(u, v), project(u + 1, v), project(u + 1, v + 1), project(u, v + 1)];

/** Screen direction a slope rises towards (unit-ish vector); `null` for `unknown`/none. */
export const SLOPE_DIR = /** @type {Record<string, [number, number]>} */ ({ "u+": [1, 1], "u-": [-1, -1], "v+": [1, -1], "v-": [-1, 1] });

/**
 * @typedef {{u:number, v:number, key:string, terrain:string, flags:string[], ignore:boolean, slope:string|null, validated:boolean, notes:string,
 *   conflicts:string[], frames:number, cell:any}} MapCell
 */

/**
 * @param {any} document a `tvw-board-map` document @param {{u:number,v:number,kinds:string[]}[]} conflicts
 * @returns {MapCell[]} the cells in (u, v) order
 */
export function mapCells(document, conflicts) {
  const bad = new Map(conflicts.map((c) => [cellKey(c.u, c.v), c.kinds]));
  return document.cells.map((/** @type {any} */ c) => ({
    u: c.u,
    v: c.v,
    key: cellKey(c.u, c.v),
    terrain: c.terrain,
    flags: c.flags,
    ignore: !!c.ignore,
    slope: c.hill ? c.hill.slope : null,
    validated: !!c.validated,
    notes: c.notes ?? "",
    conflicts: bad.get(cellKey(c.u, c.v)) ?? [],
    frames: c.evidence.length,
    cell: c,
  }));
}

/** Board-space bounds of the cells: [minX, minY, maxX, maxY]. @param {{u:number,v:number}[]} cells */
export function bounds(cells) {
  if (!cells.length) return [0, 0, UNIT * 2, UNIT * 2];
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const c of cells) {
    for (const [x, y] of corners(c.u, c.v)) {
      x0 = Math.min(x0, x);
      y0 = Math.min(y0, y);
      x1 = Math.max(x1, x);
      y1 = Math.max(y1, y);
    }
  }
  return [x0, y0, x1, y1];
}

/** @typedef {{conflictsOnly: boolean, unvalidatedOnly: boolean, terrain: string, flag: string}} Filter `terrain` is a terrain or "all"; `flag` is locked, blocked, ignore or "all" */

/** @returns {Filter} */
export const noFilter = () => ({ conflictsOnly: false, unvalidatedOnly: false, terrain: "all", flag: "all" });

/** @param {Filter} f @param {MapCell} c */
export function passes(f, c) {
  if (f.conflictsOnly && !c.conflicts.length) return false;
  if (f.unvalidatedOnly && c.validated) return false;
  if (f.terrain !== "all" && c.terrain !== f.terrain) return false;
  if (f.flag === "ignore") return c.ignore;
  return f.flag === "all" || c.flags.includes(f.flag);
}

/**
 * The next (dir = 1) or previous (-1) conflicting cell after `current`, wrapping round; null if none.
 * @param {MapCell[]} cells in (u, v) order @param {string|null} current a cell key @param {1|-1} dir
 */
export function stepConflict(cells, current, dir) {
  const bad = cells.filter((c) => c.conflicts.length);
  if (!bad.length) return null;
  const i = bad.findIndex((c) => c.key === current);
  if (i >= 0) return bad[(i + dir + bad.length) % bad.length];
  // Not on a conflict: the first one after (or last one before) the current cell, in (u, v) order.
  const at = cells.findIndex((c) => c.key === current);
  const after = bad.filter((c) => cells.indexOf(c) > at);
  const before = bad.filter((c) => cells.indexOf(c) < at);
  if (dir === 1) return after[0] ?? bad[0];
  return before[before.length - 1] ?? bad[bad.length - 1];
}

/**
 * Where a session's board map is saved by default: beside its calibration profile, named after it
 * (`calibration-session.json` -> `board-map-session.json`), so sessions in one folder do not share a map.
 * @param {string} profile
 */
export function defaultMapPath(profile) {
  const name = (profile.split("/").pop() ?? "").replace(/\.json$/, "").replace(/^calibration-/, "");
  return profile.replace(/[^/]*$/, "") + `board-map-${name}.json`;
}

/** The label files of a session's frames, once each. @param {{label_files: string[]}[]} frames */
export const labelFilesOf = (frames) => [...new Set(frames.flatMap((f) => f.label_files))];
