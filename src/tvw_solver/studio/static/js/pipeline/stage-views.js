// Renderers for each stage's result: they take the API response and return DOM, nothing else.

import { colorOf } from "../colors.js";
import { h } from "../dom.js";

/** @param {number} x @param {number} [digits] */
export const fmt = (x, digits = 3) => (Number.isFinite(x) ? String(Number(x.toFixed(digits))) : String(x));

/** A two-column key/value table. @param {[string, any][]} rows */
function kv(rows) {
  return h("table", { class: "kv" }, rows.map(([k, v]) => h("tr", {}, [h("th", {}, [k]), h("td", {}, [String(v)])])));
}

/** @param {any} res a GridStageResponse */
export function renderGrid(res) {
  if (!res.found) {
    const r = res.refusal ?? {};
    return h("div", { class: "stage-body" }, [
      h("p", { class: "bad" }, [`No grid found: ${r.reason ?? "unknown"}`]),
      h("p", {}, [r.detail ?? ""]),
      kv(Object.entries(r.measured ?? {}).map(([k, v]) => [k, typeof v === "number" ? fmt(v) : JSON.stringify(v)])),
    ]);
  }
  const m = res.model;
  const c = m.confidence;
  const overlay = h("img", { class: "overlay", src: res.overlay_url, alt: "detected grid lines over the frame" });
  return h("div", { class: "stage-body split" }, [
    h("div", { class: "overlay-wrap" }, [overlay]),
    h("div", {}, [
      h("h4", {}, ["Confidence"]),
      kv(Object.entries(c).map(([k, v]) => [k, fmt(/** @type {number} */ (v))])),
      h("h4", {}, ["Lattice"]),
      kv([
        ["method", m.method],
        ["grid frame", m.grid_frame],
        ["region u", `${m.region_uv[0]} .. ${m.region_uv[1]}`],
        ["region v", `${m.region_uv[2]} .. ${m.region_uv[3]}`],
        ["alignment", m.alignment ? `dx ${fmt(m.alignment.dx)}, dy ${fmt(m.alignment.dy)}` : "none"],
      ]),
    ]),
  ]);
}

/**
 * Residuals and registration evidence per frame of a calibration profile.
 * @param {any} res a CalibrateStageResponse @param {string} selected the frame id being inspected
 */
export function renderCalibration(res, selected) {
  const p = res.profile;
  const head = ["frame", "placed", "grid rms px", "offset (du, dv)", "inliers", "residual cells", "residual px", "margin cells", "reason"];
  const rows = [];
  for (const f of p.frames) {
    const reg = f.registration;
    const ev = reg?.evidence;
    rows.push([
      f.frame_id,
      "yes",
      fmt(f.grid_rms_px ?? NaN),
      reg ? `${reg.du}, ${reg.dv}` : "reference",
      ev ? `${ev.inliers} / ${ev.matches}` : "",
      ev ? fmt(ev.residual_cells) : "",
      ev ? fmt(ev.residual_px) : "",
      ev ? fmt(ev.margin_cells) : "",
      "",
    ]);
  }
  for (const f of p.failures) {
    const ev = f.evidence ?? f.measured ?? {};
    rows.push([
      f.frame_id,
      "no",
      "",
      "",
      ev.inliers !== undefined ? `${ev.inliers} / ${ev.matches ?? "?"}` : "",
      ev.residual_cells !== undefined ? fmt(ev.residual_cells) : "",
      ev.residual_px !== undefined ? fmt(ev.residual_px) : "",
      ev.margin_cells !== undefined ? fmt(ev.margin_cells) : "",
      `${f.reason ?? ""}${f.detail ? ": " + f.detail : ""}`,
    ]);
  }
  const maxRes = Math.max(1e-9, ...rows.map((r) => Number(r[5]) || 0));
  const table = h("table", { class: "grid-table" }, [
    h("tr", {}, head.map((t) => h("th", {}, [t]))),
    ...rows.map((r) =>
      h("tr", { class: (r[0] === selected ? "current " : "") + (r[1] === "no" ? "failed" : "") },
        r.map((c, i) => {
          const td = h("td", {}, [String(c)]);
          if (i === 5 && c !== "") td.style.background = `linear-gradient(90deg, #4da3ff55 ${(100 * Number(c)) / maxRes}%, transparent 0)`;
          return td;
        })),
    ),
  ]);
  return h("div", { class: "stage-body" }, [
    h("p", {}, [`Placed ${res.placed.length}, failed ${res.failed.length}. Reference frame: ${p.board?.reference}.`]),
    table,
    h("p", { class: "dim" }, [
      "Residual cells is the registration's fit error in board cells (limit max_residual_cells); the bar is relative to the largest here.",
    ]),
  ]);
}

/** A colour for a cell's decision. @param {any} cell */
const decisionColor = (cell) => colorOf(cell.label);

/**
 * The patch grid. @param {any[]} cells @param {{u:number,v:number}|null} selected @param {(c: any) => void} onSelect
 */
export function renderPatches(cells, selected, onSelect) {
  return h("div", { class: "patches" }, cells.map((c) => {
    const isSel = selected && selected.u === c.u && selected.v === c.v;
    const img = h("img", { src: c.patch_url, loading: "lazy", alt: `cell ${c.u},${c.v}` });
    const cap = h("span", {}, [`${c.u},${c.v}`]);
    const el = h("button", {
      class: "patch" + (isSel ? " selected" : ""),
      title: `(${c.u}, ${c.v}) ${c.label}${c.unknown_reason ? " (" + c.unknown_reason + ")" : ""}`,
      style: `border-color:${decisionColor(c)}`,
      "data-u": c.u,
      "data-v": c.v,
    }, [img, cap]);
    el.addEventListener("click", () => onSelect(c));
    return el;
  }));
}

/** @template T @param {T[]} xs @param {(x: T) => number} f */
function meanStd(xs, f) {
  const v = xs.map(f);
  const mean = v.reduce((a, b) => a + b, 0) / Math.max(1, v.length);
  const sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, v.length)) || 1;
  return { mean, sd };
}

/** A diverging blue-orange colour for a z-score. @param {number} z */
function heat(z) {
  const t = Math.max(-1, Math.min(1, z / 2.5));
  return t >= 0 ? `rgba(255,150,40,${(0.65 * t).toFixed(2)})` : `rgba(77,163,255,${(0.65 * -t).toFixed(2)})`;
}

/**
 * A sortable table of cells. `columns` say how to read and show each column.
 * @param {any[]} cells
 * @param {{key: string, title: string, get: (c: any) => number|string, shade?: (v: number) => string, show?: (v: any) => string}[]} columns
 * @param {{sort: {key: string, dir: 1|-1}, selected: {u:number,v:number}|null, onSelect: (c: any) => void, onSort: (key: string) => void}} ctx
 */
function sortableTable(cells, columns, ctx) {
  const col = columns.find((c) => c.key === ctx.sort.key) ?? columns[0];
  const sorted = [...cells].sort((a, b) => {
    const x = col.get(a), y = col.get(b);
    return (x < y ? -1 : x > y ? 1 : 0) * ctx.sort.dir;
  });
  const head = h("tr", {}, columns.map((c) => {
    const arrow = c.key === ctx.sort.key ? (ctx.sort.dir === 1 ? " ▲" : " ▼") : "";
    const th = h("th", { class: "sortable" }, [c.title + arrow]);
    th.addEventListener("click", () => ctx.onSort(c.key));
    return th;
  }));
  const rows = sorted.map((cell) => {
    const sel = ctx.selected && ctx.selected.u === cell.u && ctx.selected.v === cell.v;
    const tr = h("tr", { class: sel ? "current" : "" }, columns.map((c) => {
      const v = c.get(cell);
      const td = h("td", {}, [c.show ? c.show(v) : typeof v === "number" ? fmt(v) : String(v)]);
      if (c.shade && typeof v === "number") td.style.background = c.shade(v);
      return td;
    }));
    tr.addEventListener("click", () => ctx.onSelect(cell));
    return tr;
  });
  return h("div", { class: "table-wrap" }, [h("table", { class: "grid-table" }, [head, ...rows])]);
}

/** The features table, each column shaded by its z-score over the shown cells. */
export function renderFeatures(/** @type {any} */ res, /** @type {any} */ ctx) {
  const cells = res.cells;
  const columns = [
    { key: "u", title: "u", get: (/** @type {any} */ c) => c.u },
    { key: "v", title: "v", get: (/** @type {any} */ c) => c.v },
    ...res.features.map((/** @type {string} */ f) => {
      const { mean, sd } = meanStd(cells, (/** @type {any} */ c) => c.features[f]);
      return { key: f, title: f, get: (/** @type {any} */ c) => c.features[f], shade: (/** @type {number} */ v) => heat((v - mean) / sd) };
    }),
    { key: "label", title: "decision", get: (/** @type {any} */ c) => c.label },
  ];
  return h("div", { class: "stage-body" }, [
    h("p", { class: "dim" }, ["Cell shading is the feature's z-score over the cells shown (orange high, blue low). Click a header to sort, a row to inspect."]),
    sortableTable(cells, columns, ctx),
  ]);
}

/** The per-class posterior and the decision, with the unknown reason. */
export function renderScores(/** @type {any} */ res, /** @type {any} */ ctx) {
  const counts = new Map();
  const reasons = new Map();
  for (const c of res.cells) {
    counts.set(c.label, (counts.get(c.label) ?? 0) + 1);
    if (c.unknown_reason) reasons.set(c.unknown_reason, (reasons.get(c.unknown_reason) ?? 0) + 1);
  }
  const columns = [
    { key: "u", title: "u", get: (/** @type {any} */ c) => c.u },
    { key: "v", title: "v", get: (/** @type {any} */ c) => c.v },
    ...res.classes.map((/** @type {string} */ k) => ({
      key: "p:" + k, title: k, get: (/** @type {any} */ c) => c.scores[k], shade: (/** @type {number} */ v) => `rgba(76,175,80,${(0.6 * v).toFixed(2)})`,
    })),
    { key: "label", title: "decision", get: (/** @type {any} */ c) => c.label },
    { key: "reason", title: "unknown reason", get: (/** @type {any} */ c) => c.unknown_reason ?? "" },
    { key: "dist", title: "distance", get: (/** @type {any} */ c) => Math.min(...Object.values(/** @type {Record<string, number>} */ (c.distances))) },
  ];
  const summary = [...counts].map(([k, n]) => `${k}: ${n}`).join(", ");
  const why = [...reasons].map(([k, n]) => `${k}: ${n}`).join(", ") || "none";
  return h("div", { class: "stage-body" }, [
    h("p", {}, [`${res.cells.length} cells. Decisions: ${summary}. Unknown reasons: ${why}.`]),
    h("p", { class: "dim" }, ["Posterior shading is the probability; distance is the smallest squared standardised distance to a class."]),
    sortableTable(res.cells, columns, ctx),
  ]);
}

/** The side panel for one cell. @param {any|null} cell @param {string[]} classes */
export function renderCellDetail(cell, classes) {
  if (!cell) return h("div", { class: "cell-detail dim" }, ["Click a cell to see its patch, features and scores."]);
  const best = Math.max(...classes.map((k) => cell.scores[k]));
  return h("div", { class: "cell-detail" }, [
    h("h4", {}, [`Cell (${cell.u}, ${cell.v})`]),
    h("img", { class: "big-patch", src: cell.patch_url, alt: "resampled patch" }),
    h("p", {}, [
      h("span", { class: "swatch", style: `background:${colorOf(cell.label)}` }),
      ` ${cell.label}`,
      cell.unknown_reason ? ` (${cell.unknown_reason})` : "",
    ]),
    h("h4", {}, ["Posterior and distance"]),
    h("table", { class: "kv" }, classes.map((k) =>
      h("tr", {}, [
        h("th", {}, [k]),
        h("td", {}, [h("span", { class: "bar", style: `width:${Math.round(100 * cell.scores[k])}px;${cell.scores[k] === best ? "background:#4caf50" : ""}` }), ` ${fmt(cell.scores[k])}`]),
        h("td", { class: "dim" }, [`d² ${fmt(cell.distances[k], 1)}`]),
      ]))),
    h("h4", {}, ["Features"]),
    h("table", { class: "kv" }, Object.entries(cell.features).map(([k, v]) => h("tr", {}, [h("th", {}, [k]), h("td", {}, [fmt(/** @type {number} */ (v))])]))),
  ]);
}
