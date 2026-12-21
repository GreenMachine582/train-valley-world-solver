// The cells of the current frame joined with the detector's observations, plus hit testing.

import { cellKey } from "./keys.js";

/**
 * @typedef {{u:number, v:number, key:string, polygon:[number,number][], bbox:[number,number,number,number],
 *   det: {label:string, best_class:string, confidence:number} | null}} Cell
 */

/**
 * @param {{u:number,v:number,polygon:[number,number][]}[]} polygons the frame's cells
 * @param {{u:number,v:number,label:string,best_class:string,confidence:number}[]} observations
 * @returns {Cell[]}
 */
export function buildCells(polygons, observations) {
  const det = new Map(observations.map((o) => [cellKey(o.u, o.v), o]));
  return polygons.map((p) => {
    const xs = p.polygon.map((q) => q[0]);
    const ys = p.polygon.map((q) => q[1]);
    const o = det.get(cellKey(p.u, p.v));
    return {
      u: p.u,
      v: p.v,
      key: cellKey(p.u, p.v),
      polygon: p.polygon,
      bbox: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)],
      det: o ? { label: o.label, best_class: o.best_class, confidence: o.confidence } : null,
    };
  });
}

/** @param {Cell} c @param {number} x @param {number} y */
function inside(c, x, y) {
  const [x0, y0, x1, y1] = c.bbox;
  if (x < x0 || x > x1 || y < y0 || y > y1) return false;
  let hit = false;
  const p = c.polygon;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    const [xi, yi] = p[i];
    const [xj, yj] = p[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

/** The cell containing frame point (x, y), or null. @param {Cell[]} cells */
export function cellAt(cells, x, y) {
  for (const c of cells) if (inside(c, x, y)) return c;
  return null;
}
