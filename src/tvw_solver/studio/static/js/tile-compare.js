// The cells-1 detector read on the tile axes, and where it disagrees with a label. The mapping and the scoring rule are
// the API's (docs/cell-classes.md, "How the cells-1 detector is scored on the tile axes"): plain-ground claims terrain
// ground, dark-terrain terrain unknown, padlock-tile flag locked, red-tile flag blocked, object ignore, and `unknown`
// claims nothing. Each axis is one against the rest: a claim the label does not have, or a label the detector does not
// claim (an `unknown` prediction is a miss on every positive axis), is a disagreement on that axis.

/** The axes a disagreement is reported on. `terrain` joins the API's terrain:ground and terrain:unknown. */
export const AXES = /** @type {const} */ (["terrain", "locked", "blocked", "ignore"]);
export const AXIS_LABELS = { terrain: "terrain", locked: "locked", blocked: "blocked", ignore: "ignore" };
/** One letter per axis for the cell marks. */
export const AXIS_LETTERS = { terrain: "T", locked: "L", blocked: "B", ignore: "I" };

/** @type {Record<string, {terrain?: string, flag?: string, ignore?: true}>} */
const CLAIMS = {
  "plain-ground": { terrain: "ground" },
  "dark-terrain": { terrain: "unknown" },
  "padlock-tile": { flag: "locked" },
  "red-tile": { flag: "blocked" },
  object: { ignore: true },
};

/** What a detector label claims on the axes, as a short text: `terrain ground`, `flag locked`, `nothing`. @param {string} label */
export function claimText(label) {
  const c = CLAIMS[label];
  if (!c) return "no claim";
  return c.terrain ? `terrain ${c.terrain}` : c.flag ? `flag ${c.flag}` : "ignore";
}

/**
 * The axes on which a labelled tile and the detector's label disagree; empty for an unlabelled cell or no detection.
 * Terrain counts only where the terrain is visible: not an ignored cell, not unknown terrain under a flag.
 * @param {import("./tile-draw.js").Tile|undefined} tile @param {{label: string}|null} det
 * @returns {(typeof AXES)[number][]}
 */
export function disagreeAxes(tile, det) {
  if (!tile || !det) return [];
  const claim = CLAIMS[det.label] ?? {};
  /** @type {(typeof AXES)[number][]} */
  const out = [];
  const counted = !tile.ignore && !(tile.terrain === "unknown" && tile.flags.length);
  if (counted) {
    for (const t of ["ground", "unknown"]) {
      if ((tile.terrain === t) !== (claim.terrain === t)) {
        out.push("terrain");
        break;
      }
    }
  }
  for (const f of /** @type {const} */ (["locked", "blocked"])) {
    if (tile.flags.includes(f) !== (claim.flag === f)) out.push(f);
  }
  if (tile.ignore !== !!claim.ignore) out.push("ignore");
  return out;
}
