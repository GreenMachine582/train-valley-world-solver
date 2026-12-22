// The v1 label and board UI paints with the cells-1 class names (plain-ground, padlock-tile, ...). The API now speaks
// tiles (terrain, flags, ignore: docs/cell-classes.md, tvw-cell-labels schema 2). This module maps between the two at
// the API boundary until the label UI is rebuilt on tiles (studio-label-ui-v2). It mirrors cell_labels.tile_of_class
// and cell_labels.legacy_class, and keeps what the class view cannot show (a cliff, water, both flags) so a save does
// not flatten it.

/** @typedef {{terrain: string, flags: string[], ignore: boolean}} Tile */

/** @type {Record<string, Tile>} */
const TILES = {
  "plain-ground": { terrain: "ground", flags: [], ignore: false },
  "padlock-tile": { terrain: "unknown", flags: ["locked"], ignore: false },
  "red-tile": { terrain: "unknown", flags: ["blocked"], ignore: false },
  "dark-terrain": { terrain: "unknown", flags: [], ignore: false },
  object: { terrain: "unknown", flags: [], ignore: true },
  hill: { terrain: "hill", flags: [], ignore: false },
  other: { terrain: "unknown", flags: [], ignore: false },
  unknown: { terrain: "unknown", flags: [], ignore: false },
};

/** The tile a class stands for. @param {string} cls @returns {Tile} */
export const tileOfClass = (cls) => ({ ...(TILES[cls] ?? TILES.other), flags: [...(TILES[cls] ?? TILES.other).flags] });

/**
 * The class that shows a tile; `blank` is the class of a tile with nothing known ("other" for labels, "unknown" for the map).
 * @param {{terrain: string, flags?: string[], ignore?: boolean}} t @param {string} [blank]
 */
export function classOfTile(t, blank = "other") {
  const flags = t.flags ?? [];
  if (t.ignore) return "object";
  if (flags.includes("locked")) return "padlock-tile";
  if (flags.includes("blocked")) return "red-tile";
  if (t.terrain === "ground") return "plain-ground";
  if (t.terrain === "hill") return "hill";
  return blank;
}

/** Original schema 2 cells of the label files read, by path then cell key. @type {Map<string, Map<string, any>>} */
const seen = new Map();
const key = (/** @type {{u:number,v:number}} */ c) => `${c.u},${c.v}`;

/** A label read response with its cells as `{u, v, class, slope?}`. @param {any} read */
export function labelsToView(read) {
  const cells = read.document.cells;
  if (!cells.some((/** @type {any} */ c) => "terrain" in c)) return read; // already class cells (old fixtures)
  seen.set(read.path, new Map(cells.map((/** @type {any} */ c) => [key(c), c])));
  const view = cells.map((/** @type {any} */ c) => {
    const cls = classOfTile(c);
    return c.slope && cls === "hill" ? { u: c.u, v: c.v, class: cls, slope: c.slope } : { u: c.u, v: c.v, class: cls };
  });
  return { ...read, document: { ...read.document, cells: view } };
}

/** A label document with class cells as a schema 2 document. @param {string} path @param {any} doc */
export function labelsFromView(path, doc) {
  const orig = seen.get(path);
  const cells = doc.cells.map((/** @type {any} */ c) => {
    const o = orig?.get(key(c));
    if (o && classOfTile(o) === c.class) return c.class === "hill" && c.slope ? { ...o, slope: c.slope } : o; // unchanged: keep it whole
    const t = tileOfClass(c.class);
    const out = { u: c.u, v: c.v, terrain: t.terrain, ...(t.terrain === "hill" && c.slope ? { slope: c.slope } : {}), flags: t.flags };
    return t.ignore ? { ...out, ignore: true } : out;
  });
  seen.set(path, new Map(cells.map((/** @type {any} */ c) => [key(c), c])));
  return { ...doc, schema: 2, cells };
}

/** A board map edit `{u, v, class, ...}` as the API takes it. @param {any} edit */
export function editToApi(edit) {
  if (!("class" in edit)) return edit;
  const { class: cls, ...rest } = edit;
  const t = tileOfClass(cls);
  return { ...rest, terrain: t.terrain, flags: t.flags, ignore: t.ignore };
}

/** A cell view response with each frame's label as a class name. @param {any} cell */
export function cellViewToClasses(cell) {
  return { ...cell, frames: cell.frames.map((/** @type {any} */ f) => ({ ...f, label: f.label ? classOfTile(f.label) : null })) };
}
