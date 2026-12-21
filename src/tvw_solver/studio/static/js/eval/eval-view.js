// The eval view: `tvw-detect cells-eval` in the browser (POST /api/eval, docs/studio-api.md).

import { MOCK } from "../api.js";
import { h } from "../dom.js";
import { evalApi } from "./eval-api.js";
import { delta, fmt, fmtDelta, overall, rowNormalise, scale } from "./metrics.js";

const SHOWN = 120; // mistakes listed before "show more"

/** @param {HTMLElement} root */
export async function mountEvalView(root) {
  if (!document.querySelector("link[data-eval-css]")) {
    document.head.append(h("link", { rel: "stylesheet", href: new URL("../../css/eval.css", import.meta.url).href, "data-eval-css": "" }));
  }
  if (MOCK) {
    root.replaceChildren(h("p", { class: "placeholder" }, ["The eval view needs the real API: open the studio without ?mock=1."]));
    return;
  }

  // -- state ------------------------------------------------------------------------------
  /** @type {{path: string, frame_id: string, split: string}[]} */ let files = [];
  let folder = "";
  let split = "test";
  /** @type {Set<string>} */ let chosen = new Set();
  let model = "";
  let compare = false;
  let modelB = "";
  let configB = "";
  let normalised = false;
  let showAll = false;
  let busy = false;
  /** @type {string|null} */ let error = null;
  /** @type {any} */ let a = null;
  /** @type {any} */ let b = null;
  /** @type {{truth: string, predicted: string|null}|null} */ let selection = null;
  /** @type {Map<string, Promise<string>>} */ const profiles = new Map();

  const sidebar = h("div", { class: "sidebar" });
  const results = h("div", { class: "results" });
  root.replaceChildren(h("div", { class: "eval-view" }, [sidebar, results]));

  const folderOf = (/** @type {string} */ p) => p.split("/").slice(0, -1).join("/");
  const inFolder = () => files.filter((f) => folderOf(f.path) === folder);
  /** The files the split filter keeps; the server applies the same filter to what is posted. */
  const visible = () => inFolder().filter((f) => split === "all" || f.split === split);

  // -- sidebar ----------------------------------------------------------------------------

  function renderSidebar() {
    const folders = [...new Set(files.map((f) => folderOf(f.path)))].sort();
    const list = visible();
    const sel = (/** @type {string} */ cur, /** @type {string[]} */ opts, /** @type {(v: string) => void} */ on, label = "") =>
      h("select", { "aria-label": label, onchange: (/** @type {any} */ e) => on(e.target.value) },
        opts.map((o) => { const el = h("option", { value: o }, [o || "(root)"]); if (o === cur) el.setAttribute("selected", ""); return el; }));
    sidebar.replaceChildren(
      h("div", {}, [h("h3", {}, ["Label files"]), sel(folder, folders, (v) => { folder = v; chosen = new Set(visible().map((f) => f.path)); renderSidebar(); }, "Folder")]),
      h("div", {}, [
        h("h3", {}, ["Split"]),
        sel(split, ["test", "train", "all"], (v) => { split = v; chosen = new Set(visible().map((f) => f.path)); renderSidebar(); }, "Split"),
      ]),
      h("div", {}, [
        h("div", { class: "dim" }, [`${[...chosen].filter((p) => list.some((f) => f.path === p)).length} of ${list.length} files chosen`]),
        h("div", { class: "files" }, list.map((f) =>
          h("label", {}, [
            h("input", { type: "checkbox", ...(chosen.has(f.path) ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => { e.target.checked ? chosen.add(f.path) : chosen.delete(f.path); renderSidebar(); } }),
            `${f.frame_id} `, h("span", { class: "dim" }, [f.split]),
          ]))),
      ]),
      h("div", {}, [
        h("h3", {}, ["Model"]),
        h("input", { type: "text", placeholder: "default: the packaged cell model", value: model, "aria-label": "Model path", onchange: (/** @type {any} */ e) => (model = e.target.value.trim()) }),
      ]),
      h("div", { class: "compare" }, [
        h("label", { class: "row" }, [h("input", { type: "checkbox", ...(compare ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => { compare = e.target.checked; renderSidebar(); } }), "Compare with a second run"]),
        ...(compare ? [
          h("input", { type: "text", placeholder: "model B (blank: same as A)", value: modelB, "aria-label": "Model B path", onchange: (/** @type {any} */ e) => (modelB = e.target.value.trim()) }),
          h("textarea", { placeholder: 'cells config B as JSON, e.g. {"unknown_distance": 5}', "aria-label": "Cells config B", onchange: (/** @type {any} */ e) => (configB = e.target.value.trim()) }, [configB]),
        ] : []),
      ]),
      h("button", { class: "active", onclick: run, ...(busy || !chosen.size ? { disabled: "" } : {}) }, [busy ? "Running..." : "Run evaluation"]),
    );
  }

  // -- running ----------------------------------------------------------------------------

  async function run() {
    busy = true; error = null; selection = null; showAll = false;
    renderSidebar(); renderResults();
    try {
      const base = { label_files: [...chosen].sort(), split: split === "all" ? null : split };
      const reqB = { ...base, model: modelB || model || null, configs: { cells: configB ? JSON.parse(configB) : {} } };
      const [ra, rb] = await Promise.all([
        evalApi.evaluate({ ...base, model: model || null, configs: { cells: {} } }),
        compare ? evalApi.evaluate(reqB) : Promise.resolve(null),
      ]);
      a = ra; b = rb;
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
      a = b = null;
    }
    busy = false;
    renderSidebar(); renderResults();
  }

  // -- results ----------------------------------------------------------------------------

  const card = (/** @type {string} */ label, /** @type {string} */ value, /** @type {string} */ sub = "") =>
    h("div", { class: "card" }, [h("span", { class: "dim" }, [label]), h("b", {}, [value]), ...(sub ? [h("span", { class: "dim" }, [sub])] : [])]);

  function renderResults() {
    if (error) return results.replaceChildren(h("p", { class: "error", role: "alert" }, [`Evaluation failed: ${error}`]));
    if (!a) return results.replaceChildren(h("p", { class: "placeholder" }, [busy ? "Running the detector on the chosen frames..." : "Choose label files and run the evaluation."]));
    const oa = overall(a);
    const ob = b ? overall(b) : null;
    const cardsFor = (/** @type {any} */ o, /** @type {string} */ tag) => [
      card(`${tag}accuracy`, fmt(o.accuracy)), card(`${tag}wrong`, fmt(o.wrong)), card(`${tag}unknown`, fmt(o.unknown)), card(`${tag}cells`, String(o.cells)),
    ];
    results.replaceChildren(
      h("div", {}, [h("h3", {}, [b ? "Overall (A, then B)" : "Overall"]), h("div", { class: "cards" }, [...cardsFor(oa, b ? "A " : ""), ...(ob ? cardsFor(ob, "B ") : [])])]),
      h("div", {}, [h("h3", {}, ["Per class"]), classTable()]),
      h("div", {}, [
        h("h3", {}, ["Confusion matrix (truth rows, predicted columns)"]),
        h("label", { class: "row" }, [h("input", { type: "checkbox", ...(normalised ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => { normalised = e.target.checked; renderResults(); } }), "Normalise each row (share of the truth class)"]),
        matrix(),
        h("p", { class: "dim" }, ["A truth hill or other predicted unknown is right, not a mistake. Click a cell or a class row to list its mistakes."]),
      ]),
      h("div", {}, [h("h3", {}, ["Mistakes"]), mistakes()]),
    );
  }

  function classTable() {
    const row = (/** @type {any} */ s, /** @type {any} */ t) => {
      const tr = h("tr", { class: `pick ${selection?.truth === s.class && selection.predicted === null ? "selected" : ""}`, tabindex: "0", onclick: () => select(s.class, null), onkeydown: (/** @type {KeyboardEvent} */ e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(s.class, null); } } }, [
        h("th", { scope: "row" }, [s.class]), h("td", {}, [fmt(s.precision)]), h("td", {}, [fmt(s.recall)]), h("td", {}, [String(s.support)]),
      ]);
      if (t) {
        const d = (/** @type {number|null} */ x) => { const el = h("td", { class: x === null ? "dim" : x > 0 ? "up" : x < 0 ? "down" : "dim" }, [fmtDelta(x)]); return el; };
        tr.append(h("td", {}, [fmt(t.precision)]), h("td", {}, [fmt(t.recall)]), d(delta(s.precision, t.precision)), d(delta(s.recall, t.recall)));
      }
      return tr;
    };
    const head = ["class", "precision", "recall", "support", ...(b ? ["B precision", "B recall", "Δ precision", "Δ recall"] : [])];
    return h("table", {}, [
      h("caption", { class: "dim", style: "text-align:left" }, [b ? "A columns first, then B and the change from A to B. hill and other are not detector classes: they have no precision or recall." : "hill and other are not detector classes: they have no precision or recall."]),
      h("thead", {}, [h("tr", {}, head.map((t) => h("th", { scope: "col" }, [t])))]),
      h("tbody", {}, a.per_class.map((/** @type {any} */ s, /** @type {number} */ i) => row(s, b ? b.per_class[i] : null))),
    ]);
  }

  function matrix() {
    const counts = a.confusion;
    const cells = normalised ? rowNormalise(counts) : counts;
    const max = Math.max(1, ...cells.flat());
    return h("table", { class: "matrix" }, [
      h("caption", { class: "dim", style: "text-align:left" }, [normalised ? "Share of each truth class" : "Cell counts"]),
      h("thead", {}, [h("tr", {}, [h("th", {}, ["truth \\ predicted"]), ...a.predicted_labels.map((p) => h("th", { scope: "col" }, [p]))])]),
      h("tbody", {}, a.classes.map((truth, i) =>
        h("tr", {}, [
          h("th", { scope: "row" }, [truth]),
          ...a.predicted_labels.map((p, j) => {
            const n = counts[i][j];
            const { bg, fg } = scale(cells[i][j] / max);
            const on = selection?.truth === truth && selection.predicted === p;
            const text = normalised ? (n ? `${(cells[i][j] * 100).toFixed(0)}%` : "0") : String(n);
            return h("td", { class: `${truth === p ? "diag" : ""} ${on ? "selected" : ""}`, style: `background:${bg};color:${fg}` }, [
              h("button", { "aria-label": `truth ${truth}, predicted ${p}: ${n} cells`, "aria-pressed": String(on), title: `${n} cells`, onclick: () => select(truth, p) }, [text]),
            ]);
          }),
        ]))),
    ]);
  }

  /** @param {string} truth @param {string|null} predicted */
  function select(truth, predicted) {
    selection = selection && selection.truth === truth && selection.predicted === predicted ? null : { truth, predicted };
    showAll = false;
    renderResults();
  }

  /** The profile a label file calibrates against (needed by /api/frames/crop). @param {string} path */
  function profileOf(path) {
    if (!profiles.has(path)) profiles.set(path, evalApi.labelFile(path).then((r) => r.document.calibration.profile));
    return /** @type {Promise<string>} */ (profiles.get(path));
  }

  function mistakes() {
    if (!selection) return h("p", { class: "dim" }, [`${a.mistakes.length} mistaken cells in all. Select a matrix cell or a class to list them.`]);
    const { truth, predicted } = selection;
    const list = a.mistakes
      .filter((/** @type {any} */ m) => m.truth === truth && (predicted === null || m.predicted === predicted))
      .sort((/** @type {any} */ x, /** @type {any} */ y) => y.confidence - x.confidence);
    const what = predicted === null ? `truth ${truth}` : `truth ${truth}, predicted ${predicted}`;
    if (!list.length) return h("p", { class: "dim" }, [`No mistakes for ${what}.`]);
    const shown = showAll ? list : list.slice(0, SHOWN);
    return h("div", {}, [
      h("p", {}, [`${list.length} mistaken cells for ${what}, most confident first.`]),
      h("div", { class: "mistakes" }, shown.map(mistakeCard)),
      ...(list.length > shown.length ? [h("button", { onclick: () => { showAll = true; renderResults(); } }, [`Show all ${list.length}`])] : []),
    ]);
  }

  /** @param {any} m */
  function mistakeCard(m) {
    const img = /** @type {HTMLImageElement} */ (h("img", { alt: `cell ${m.u},${m.v} of ${m.frame_id}`, width: "96", height: "96", loading: "lazy" }));
    profileOf(m.label_file).then((p) => (img.src = evalApi.cropUrl(p, m.frame_id, m.u, m.v))).catch(() => (img.alt = "crop unavailable"));
    const link = `#/label?${new URLSearchParams({ label_file: m.label_file, u: String(m.u), v: String(m.v) })}`;
    return h("div", { class: "mistake" }, [
      img,
      h("strong", {}, [m.frame_id]),
      h("span", {}, [`u ${m.u}, v ${m.v}`]),
      h("span", {}, [`truth ${m.truth}`]),
      h("span", {}, [`predicted ${m.predicted}`]),
      h("span", { class: "dim" }, [`confidence ${m.confidence.toFixed(2)}`]),
      h("a", { href: link }, ["open in label view"]),
    ]);
  }

  // -- start ------------------------------------------------------------------------------

  renderSidebar();
  renderResults();
  try {
    files = (await evalApi.labels()).files;
    // Default folder: the first one holding label files; every file of the split chosen.
    folder = files.length ? folderOf(files[0].path) : "";
    if (!visible().length && files.length) split = "all";
    chosen = new Set(visible().map((f) => f.path));
    renderSidebar();
    if (!files.length) results.replaceChildren(h("p", { class: "placeholder" }, ["No label files found under the studio root."]));
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
    renderResults();
  }
}
