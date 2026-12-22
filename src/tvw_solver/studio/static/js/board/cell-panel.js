// The side panel of one selected cell: its crop in every frame that shows it, each frame's label and detector
// reading, and the controls that edit the cell in the map.

import { terrainColor } from "../colors.js";
import { h } from "../dom.js";
import { describeTile } from "../tile-draw.js";

/** Slopes a hill can take: the board direction it rises towards (docs/cell-classes.md, user-reported). */
const SLOPES = ["unknown", "u+", "u-", "v+", "v-"];

/** The label view link for a cell in one frame (the label view reads it, see label-view.js). */
export function labelLink(/** @type {string} */ profile, /** @type {string} */ frame, /** @type {number} */ u, /** @type {number} */ v) {
  const q = new URLSearchParams({ profile, frame, cell: `${u},${v}` });
  return `#/label?${q}`;
}

/**
 * @param {{
 *   cell: import("./board-model.js").MapCell, detail: any|null, error: string|null, profile: string,
 *   terrains: string[], flags: string[], onEdit: (edit: Record<string, any>) => void, onClose: () => void
 * }} p
 * @returns {HTMLElement}
 */
export function renderCellPanel(p) {
  const { cell, detail } = p;
  const hill = cell.terrain === "hill";
  const frames = detail
    ? detail.frames.map((/** @type {any} */ f) => frameCard(p.profile, cell, f, detail.crop_urls[f.frame_id], detail.crop_polygons?.[f.frame_id]))
    : [h("p", { class: "dim" }, [p.error ?? "Loading the frames..."])];
  return h("aside", { class: "cell-panel" }, [
    h("div", { class: "panel-head" }, [
      h("strong", {}, [`Cell (u ${cell.u}, v ${cell.v})`]),
      h("button", { onclick: p.onClose, title: "Close (Esc)" }, ["x"]),
    ]),
    h("div", { class: "chips" }, [
      chip(cell.terrain, terrainColor(cell.terrain)),
      ...cell.flags.map((f) => chip(f, "#ffffff")),
      ...(cell.ignore ? [chip("ignore", "#9e9e9e")] : []),
      ...(cell.conflicts.length ? [chip(`conflict: ${cell.conflicts.join(", ")}`, "#ff2d6f")] : []),
      ...(cell.validated ? [chip("validated", "#6fcf97")] : []),
    ]),
    h("div", { class: "form" }, [
      h("label", {}, [
        "terrain",
        select(p.terrains, cell.terrain, (v) => p.onEdit({ terrain: v })),
      ]),
      h("div", { class: "row-checks" }, [
        ...p.flags.map((f) =>
          h("label", { class: "row" }, [
            h("input", { type: "checkbox", id: `flag-${f}`, ...(cell.flags.includes(f) ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => p.onEdit({ flags: p.flags.filter((x) => (x === f ? e.target.checked : cell.flags.includes(x))) }) }),
            f,
          ]),
        ),
        h("label", { class: "row" }, [
          h("input", { type: "checkbox", id: "flag-ignore", ...(cell.ignore ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => p.onEdit({ ignore: e.target.checked }) }),
          "ignore",
        ]),
      ]),
      ...(hill
        ? [h("label", {}, ["slope (rises towards)", select(SLOPES, cell.slope ?? "unknown", (v) => p.onEdit({ slope: v }))])]
        : []),
      h("label", {}, [
        "notes",
        h("textarea", { rows: "2", onchange: (/** @type {any} */ e) => p.onEdit({ notes: e.target.value }) }, [cell.notes]),
      ]),
      h("label", { class: "row" }, [
        h("input", { type: "checkbox", ...(cell.validated ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => p.onEdit({ validated: e.target.checked }) }),
        "validated",
        h("kbd", {}, ["V"]),
      ]),
    ]),
    h("h3", {}, [detail ? `In ${detail.frames.length} frame${detail.frames.length === 1 ? "" : "s"}` : "Frames"]),
    h("div", { class: "frame-cards" }, frames),
  ]);
}

function chip(/** @type {string} */ text, /** @type {string} */ colour) {
  return h("span", { class: "chip", style: `border-color:${colour}` }, [h("span", { class: "swatch", style: `background:${colour}` }), text]);
}

function select(/** @type {string[]} */ options, /** @type {string} */ value, /** @type {(v: string) => void} */ onchange) {
  return h(
    "select",
    { onchange: (/** @type {any} */ e) => onchange(e.target.value) },
    options.map((o) => {
      const el = h("option", { value: o }, [o]);
      if (o === value) el.setAttribute("selected", "");
      return el;
    }),
  );
}

/**
 * The frame's label over its crop: the cell diamond in the class colour. The crop is the cell's screen box grown by
 * half a cell on every side (GET /api/frames/crop, default pad). With `shape` (the cell view's `crop_polygons` entry:
 * the cell as the frame draws it, cell_geometry.py, in crop pixels) the real polygon is drawn; without it, the central
 * diamond of the crop, an approximation. Mode and opacity come from overlay-settings.js through CSS.
 * @param {{terrain: string, flags: string[], ignore: boolean}|null|undefined} label
 * @param {{width:number, height:number, polygon:[number,number][]}|undefined} shape
 */
function cropOverlay(label, shape) {
  if (!label) return h("span");
  const tile = /** @type {{terrain: string, flags: string[], ignore: boolean}} */ (label);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "crop-overlay");
  svg.setAttribute("viewBox", shape ? `0 0 ${shape.width} ${shape.height}` : "0 0 100 100");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.style.setProperty("--cls", terrainColor(tile.terrain));
  if (tile.flags.length) svg.classList.add("flagged"); // dashed outline: the crop overlay is the diamond only, the flags are named beside it
  const poly = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
  poly.setAttribute("points", shape ? shape.polygon.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(" ") : "50,25 75,50 50,75 25,50");
  svg.append(poly);
  return /** @type {any} */ (svg);
}

function frameCard(/** @type {string} */ profile, /** @type {import("./board-model.js").MapCell} */ cell, /** @type {any} */ f, /** @type {string|undefined} */ crop, /** @type {any} */ shape) {
  const agree = f.agrees === null || f.agrees === undefined ? "n/a" : f.agrees ? "agree" : "disagree";
  return h("div", { class: `frame-card ${f.agrees === false ? "disagree" : ""}` }, [
    crop
      ? h("div", { class: "crop-wrap" }, [
          h("img", { src: crop, alt: `${f.frame_id} crop`, width: "128", height: "128", loading: "lazy" }),
          cropOverlay(f.label, shape),
        ])
      : h("div", { class: "no-crop" }, ["not shown in this frame"]),
    h("div", { class: "frame-info" }, [
      h("strong", {}, [f.frame_id]),
      h("div", {}, ["label: ", f.label ? describeTile(f.label) : "none"]),
      h("div", {}, ["detector: ", f.detector ?? "not run", f.confidence != null ? ` (${f.confidence.toFixed(2)})` : ""]),
      h("div", { class: agree === "disagree" ? "bad" : "dim" }, [agree]),
      h("a", { href: labelLink(profile, f.frame_id, cell.u, cell.v) }, ["open in label view"]),
    ]),
  ]);
}
