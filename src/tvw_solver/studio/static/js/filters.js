// The disagreement / unknown / low-confidence filters. Disagreements are per tile axis (tile-compare.js).

import { disagreeAxes } from "./tile-compare.js";

export const FILTERS = {
  all: "All cells",
  disagree: "Only disagreements (any axis)",
  "disagree:terrain": "Only disagreements on terrain",
  "disagree:locked": "Only disagreements on locked",
  "disagree:blocked": "Only disagreements on blocked",
  "disagree:ignore": "Only disagreements on ignore",
  unknown: "Only unknown (detector)",
  low: "Only low confidence",
};

/**
 * @param {string} filter a key of FILTERS
 * @param {number} lowBelow confidence under which a detection is "low"
 * @param {{det: {label:string, confidence:number}|null}} cell
 * @param {import("./tile-draw.js").Tile|undefined} tile the cell's current label
 */
export function passes(filter, lowBelow, cell, tile) {
  if (filter.startsWith("disagree")) {
    const axes = disagreeAxes(tile, cell.det);
    const axis = filter.split(":")[1];
    return axis ? axes.includes(/** @type {any} */ (axis)) : axes.length > 0;
  }
  switch (filter) {
    case "unknown":
      return cell.det?.label === "unknown";
    case "low":
      return cell.det !== null && cell.det.confidence < lowBelow;
    default:
      return true;
  }
}
