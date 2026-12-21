// Class colours for the label view. perception/overlay.py only has one label colour (LABEL_RGB), so
// the per-class colours are defined here. `hill` is in docs/cell-classes.md; `unknown` is the detector's
// "not sure" and an unlabelled cell.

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
