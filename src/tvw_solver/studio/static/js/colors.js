// Colours of the studio. TERRAIN_COLORS colour the tile terrains (label and board views); CLASS_COLORS colour the
// cells-1 detector's appearance classes (the detector dots, the pipeline inspector). perception/overlay.py only has
// one label colour (LABEL_RGB), so both sets are defined here.

/**
 * Terrain fills: the Okabe-Ito colour-blind-safe set, one hue per terrain, so no two terrains differ by red against
 * green alone. Flags are not colours: they are hatching (tile-draw.js), so a flag never hides the terrain colour.
 * @type {Record<string, string>}
 */
export const TERRAIN_COLORS = {
  ground: "#009e73", // bluish green
  hill: "#e69f00", // orange
  cliff: "#cc79a7", // reddish purple
  water: "#0072b2", // blue
  unknown: "#bdbdbd", // light grey: a label that says "cannot tell"
};

/** @param {string} terrain */
export const terrainColor = (terrain) => TERRAIN_COLORS[terrain] ?? "#ff00ff";

/** The hill ramp of the board view, dark (low) to light (high), in the hill orange. */
export const HILL_RAMP = ["#5c3d00", "#ffd98a"];

/** @type {Record<string, string>} */
export const CLASS_COLORS = {
  "plain-ground": "#4caf50",
  "padlock-tile": "#5c6bc0",
  "red-tile": "#e53935",
  "dark-terrain": "#8d6e63",
  object: "#ffb300",
  other: "#b0bec5",
  hill: "#26c6da",
  unknown: "#ffffff",
};

/** @param {string} cls */
export function colorOf(cls) {
  return CLASS_COLORS[cls] ?? "#ff00ff";
}

/** The overlay's cyan lattice, for cell outlines (LATTICE_RGB in perception/overlay.py). */
export const LATTICE = "rgb(0,255,255)";
export const DISAGREE = "#ff2d6f";
