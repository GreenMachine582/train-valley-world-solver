// The side panel of one selected cell: its crop in every frame that shows it, each frame's label and detector
// reading, and the controls that edit the cell in the map.

import { colorOf } from "../colors.js";
import { h } from "../dom.js";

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
 *   mapClasses: string[], onEdit: (edit: Record<string, any>) => void, onClose: () => void
 * }} p
 * @returns {HTMLElement}
 */
export function renderCellPanel(p) {
  const { cell, detail } = p;
  const hill = cell.cls === "hill";
  const frames = detail
    ? detail.frames.map((/** @type {any} */ f) => frameCard(p.profile, cell, f, detail.crop_urls[f.frame_id]))
    : [h("p", { class: "dim" }, [p.error ?? "Loading the frames..."])];
  return h("aside", { class: "cell-panel" }, [
    h("div", { class: "panel-head" }, [
      h("strong", {}, [`Cell (u ${cell.u}, v ${cell.v})`]),
      h("button", { onclick: p.onClose, title: "Close (Esc)" }, ["x"]),
    ]),
    h("div", { class: "chips" }, [
      chip(cell.cls, colorOf(cell.cls)),
      ...(cell.conflicts.length ? [chip(`conflict: ${cell.conflicts.join(", ")}`, "#ff2d6f")] : []),
      ...(cell.validated ? [chip("validated", "#6fcf97")] : []),
    ]),
    h("div", { class: "form" }, [
      h("label", {}, [
        "class",
        select(p.mapClasses, cell.cls, (v) => p.onEdit({ class: v })),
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

function frameCard(/** @type {string} */ profile, /** @type {import("./board-model.js").MapCell} */ cell, /** @type {any} */ f, /** @type {string|undefined} */ crop) {
  const agree = f.agrees === null || f.agrees === undefined ? "n/a" : f.agrees ? "agree" : "disagree";
  return h("div", { class: `frame-card ${f.agrees === false ? "disagree" : ""}` }, [
    crop
      ? h("img", { src: crop, alt: `${f.frame_id} crop`, width: "128", height: "128", loading: "lazy" })
      : h("div", { class: "no-crop" }, ["not shown in this frame"]),
    h("div", { class: "frame-info" }, [
      h("strong", {}, [f.frame_id]),
      h("div", {}, ["label: ", f.label ?? "none"]),
      h("div", {}, ["detector: ", f.detector ?? "not run", f.confidence != null ? ` (${f.confidence.toFixed(2)})` : ""]),
      h("div", { class: agree === "disagree" ? "bad" : "dim" }, [agree]),
      h("a", { href: labelLink(profile, f.frame_id, cell.u, cell.v) }, ["open in label view"]),
    ]),
  ]);
}
