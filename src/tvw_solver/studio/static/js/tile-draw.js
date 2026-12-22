// Drawing a tile on a polygon: terrain fill, flag hatching and the ignore cross. Shared by the label view (a cell's
// calibrated polygon from the API) and the board view (a diamond). Every function takes the cell's own polygon: nothing
// here assumes a regular lattice.
//
//   locked   -> stripes rising to the right  ///
//   blocked  -> stripes falling to the right \\\
//   both     -> the two crossed (crosshatch)
//   ignore   -> a grey cross from corner to opposite corner

import { terrainColor } from "./colors.js";

/** @typedef {{terrain: string, slope?: string|null, flags: string[], ignore: boolean}} Tile */

/** @param {CanvasRenderingContext2D} ctx @param {[number, number][]} pts */
export function tracePath(ctx, pts) {
  ctx.beginPath();
  pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
  ctx.closePath();
}

/** Terrain colour fill (about 45% opaque, so the picture shows through). @param {[number, number][]} pts @param {Tile} tile */
export function fillTerrain(ctx, pts, tile) {
  tracePath(ctx, pts);
  ctx.fillStyle = terrainColor(tile.terrain) + "73";
  ctx.fill();
}

/**
 * Flag hatching and the ignore cross over a cell, clipped to its polygon. `px` is one CSS pixel in the drawing's units.
 * @param {CanvasRenderingContext2D} ctx @param {[number, number][]} pts @param {Tile} tile @param {number} px
 */
export function drawFlags(ctx, pts, tile, px) {
  const locked = tile.flags.includes("locked");
  const blocked = tile.flags.includes("blocked");
  if (locked || blocked) {
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const step = 6 * px;
    ctx.save();
    tracePath(ctx, pts);
    ctx.clip();
    for (const [width, colour] of /** @type {const} */ ([[3.4, "rgba(0,0,0,0.6)"], [1.5, "#fff"]])) {
      ctx.beginPath();
      if (locked) for (let c = x0 + y0; c <= x1 + y1; c += step * Math.SQRT2) { ctx.moveTo(c - y0, y0); ctx.lineTo(c - y1, y1); }
      if (blocked) for (let c = x0 - y1; c <= x1 - y0; c += step * Math.SQRT2) { ctx.moveTo(c + y0, y0); ctx.lineTo(c + y1, y1); }
      ctx.lineWidth = width * px;
      ctx.strokeStyle = colour;
      ctx.stroke();
    }
    ctx.restore();
  }
  if (tile.ignore && pts.length === 4) {
    for (const [width, colour] of /** @type {const} */ ([[5, "rgba(0,0,0,0.7)"], [2.5, "#c8c8c8"]])) {
      ctx.beginPath();
      ctx.moveTo(...pts[0]);
      ctx.lineTo(...pts[2]);
      ctx.moveTo(...pts[1]);
      ctx.lineTo(...pts[3]);
      ctx.lineWidth = width * px;
      ctx.strokeStyle = colour;
      ctx.stroke();
    }
  }
}

/** A tile in words, for tooltips: `hill (slope u+), locked, ignore`. @param {Tile} t */
export function describeTile(t) {
  const parts = [t.terrain === "hill" && t.slope ? `hill (slope ${t.slope})` : t.terrain, ...t.flags];
  if (t.ignore) parts.push("ignore");
  return parts.join(", ");
}
