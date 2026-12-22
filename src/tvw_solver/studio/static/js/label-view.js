// The label view: frame list, palette, filters, canvas, save. Builds against docs/studio-api.md.

import { api, ApiFailure, MOCK } from "./api.js";
import { buildCells } from "./cells-model.js";
import { colorOf } from "./colors.js";
import { h } from "./dom.js";
import { FILTERS, disagrees } from "./filters.js";
import { FrameCanvas, isTyping } from "./frame-canvas.js";
import { GeometryTool } from "./geometry-tool.js";
import { createHelp } from "./help.js";
import { LabelState } from "./label-state.js";
import { bindOverlayKeys, overlayControls } from "./overlay-settings.js";

/** Slope keys: the diagonals of the screen, since +u is down-right and +v up-right. */
const SLOPE_KEYS = { q: "u-", e: "v+", c: "u+", z: "v-", x: "unknown" };
const ROSE = [["u-", "q"], null, ["v+", "e"], null, ["unknown", "x"], null, ["v-", "z"], null, ["u+", "c"]];
const ROSE_TITLES = { "u-": "u-  (up-left)", "v+": "v+  (up-right)", "u+": "u+  (down-right)", "v-": "v-  (down-left)", unknown: "unknown" };
const ERASE = "unknown";
const LABELLER_KEY = "tvw-studio-labeller";

/** The `#/label?profile=..&frame=..&cell=u,v` link other views use to open a frame and a cell. */
function hashTarget() {
  const q = new URLSearchParams(location.hash.split("?")[1] ?? "");
  const cell = (q.get("cell") ?? "").split(",").map(Number);
  return { profile: q.get("profile"), frame: q.get("frame"), cell: cell.length === 2 && cell.every(Number.isInteger) ? cell : null };
}

/** @param {HTMLElement} root */
export async function mountLabelView(root) {
  const state = new LabelState();
  const help = createHelp();
  /** @type {any} */ let defaults;
  /** @type {any[]} */ let sessions = [];
  /** @type {any} */ let session = null;
  /** @type {any} */ let frame = null; // the SessionFrame being edited
  /** @type {{path: string, hash: string|null, document: any}|null} */ let file = null;
  /** @type {import("./cells-model.js").Cell[]} */ let cells = [];
  let tool = ERASE; // a label class, or ERASE
  let slope = "unknown";
  /** @type {string|null} */ let failure = null;
  let labeller = localStorage.getItem(LABELLER_KEY) ?? ""; // sent on save; empty keeps the file's

  const overlayBox = overlayControls(); // one element, moved into each re-rendered sidebar
  bindOverlayKeys();
  const sidebar = h("div", { class: "sidebar" });
  const toolbar = h("div", { class: "toolbar" });
  const banner = h("div");
  const canvas = /** @type {HTMLCanvasElement} */ (h("canvas", { id: "canvas" }));
  const tooltip = h("div", { id: "tooltip" });
  const stage = h("div", { class: "stage" }, [toolbar, banner, h("div", { id: "canvas-wrap" }, [canvas])]);
  root.replaceChildren(h("div", { class: "label-view" }, [sidebar, stage]), tooltip, help.el);

  const fc = new FrameCanvas(
    canvas,
    tooltip,
    {
      beginStroke: () => state.beginStroke(),
      endStroke: () => state.endStroke(),
      paintCell: (c) => state.paint(c.key, tool === ERASE ? undefined : tool, slope),
      hover: describe,
    },
    state,
  );
  const geo = new GeometryTool({ canvas, fc, labelOf: (k) => state.cls.get(k) }); // geometry-tool.js
  state.onChange = () => {
    fc.render();
    refreshChrome();
  };

  /** @param {import("./cells-model.js").Cell|null} c */
  function describe(c) {
    if (!c) return "";
    const label = state.cls.get(c.key);
    const s = state.slope.get(c.key);
    const det = c.det
      ? `${c.det.label}${c.det.label === "unknown" ? ` (closest ${c.det.best_class})` : ""}  ${c.det.confidence.toFixed(2)}`
      : "none";
    const flag = disagrees(label, c.det) ? "  <- disagrees" : "";
    return `(u ${c.u}, v ${c.v})\nlabel: ${label ?? "unlabelled"}${s ? ` (slope ${s})` : ""}\ndetector: ${det}${flag}`;
  }

  // -- sidebar ----------------------------------------------------------------------------

  function renderSidebar() {
    const classes = [...defaults.label_classes];
    const counts = new Map();
    for (const c of state.cls.values()) counts.set(c, (counts.get(c) ?? 0) + 1);
    const palette = classes.map((cls, i) =>
      h("button", { class: tool === cls ? "active" : "", onclick: () => pick(cls) }, [
        h("span", { class: "swatch", style: `background:${colorOf(cls)}` }),
        h("kbd", {}, [String(i + 1)]),
        cls,
        h("span", { class: "count" }, [String(counts.get(cls) ?? 0)]),
      ]),
    );
    palette.push(
      h("button", { class: tool === ERASE ? "active" : "", onclick: () => pick(ERASE), title: "Clears the label" }, [
        h("span", { class: "swatch", style: "background:transparent;border-style:dashed" }),
        h("kbd", {}, ["0"]),
        "unknown / erase",
      ]),
    );
    const frames = session
      ? session.frames.map((f) =>
          h("li", { class: f === frame ? "current" : "", onclick: () => openFrame(f) }, [
            f.frame_id,
            h("span", { class: "dim" }, [f.label_files.length ? `${f.label_files.length} label file` : "no labels"]),
          ]),
        )
      : [];
    const hillSlope = classes.includes("hill");
    sidebar.replaceChildren(
      h("div", {}, [
        h("h3", {}, ["Session"]),
        h(
          "select",
          { onchange: (/** @type {any} */ e) => openSession(e.target.value) },
          sessions.map((s) => {
            const o = h("option", { value: s.profile }, [`${s.profile.split("/").slice(-2).join("/")} (${s.frame_count})`]);
            if (session && s.profile === session.profile) o.setAttribute("selected", "");
            return o;
          }),
        ),
      ]),
      h("div", {}, [h("h3", {}, ["Frames"]), h("ul", { class: "frame-list" }, frames)]),
      h("div", {}, [h("h3", {}, ["Class (brush)"]), h("div", { class: "palette" }, palette)]),
      ...(hillSlope
        ? [
            h("div", {}, [
              h("h3", {}, ["Hill slope (rises towards)"]),
              h("div", { class: "rose" }, ROSE.map((r) => (r ? roseButton(r[0], r[1]) : h("span")))),
              h("div", { class: "dim", style: "color:var(--dim);font-size:11px;margin-top:4px" }, [
                "Slopes are saved in the label file; the board map takes its hill slopes from there.",
              ]),
            ]),
          ]
        : []),
      h("div", {}, [
        h("h3", {}, ["Labeller"]),
        h("input", {
          type: "text", value: labeller, placeholder: "your name (kept if set)", style: "width:100%",
          title: "Saved as the file's labeller; left empty, the server's default is used",
          onchange: (/** @type {any} */ e) => { labeller = e.target.value.trim(); localStorage.setItem(LABELLER_KEY, labeller); },
        }),
      ]),
      h("div", {}, [
        h("h3", {}, ["Show"]),
        overlayBox,
        h("label", { class: "row" }, [
          h("input", { type: "checkbox", ...(fc.showDetector ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => setDetector(e.target.checked) }),
          "detector class and confidence",
        ]),
        h("select", { onchange: (/** @type {any} */ e) => setFilter(e.target.value) }, Object.entries(FILTERS).map(([k, label]) => {
          const o = h("option", { value: k }, [label]);
          if (k === fc.filter) o.setAttribute("selected", "");
          return o;
        })),
        h("label", { class: "row" }, [
          "low below",
          h("input", { type: "number", min: "0", max: "1", step: "0.05", value: String(fc.lowBelow), style: "width:64px", onchange: (/** @type {any} */ e) => { fc.lowBelow = Number(e.target.value); fc.render(); } }),
        ]),
      ]),
    );
    sidebar.append(geo.el); // geometry-tool.js
  }

  /** @param {string} s @param {string} key */
  function roseButton(s, key) {
    return h("button", { class: slope === s ? "active" : "", title: ROSE_TITLES[/** @type {keyof typeof ROSE_TITLES} */ (s)], onclick: () => pickSlope(s) }, [`${s === "unknown" ? "unk" : s} `, h("kbd", {}, [key])]);
  }

  function setDetector(/** @type {boolean} */ on) { fc.showDetector = on; fc.render(); }
  function setFilter(/** @type {string} */ f) { fc.filter = f; fc.render(); }
  function pick(/** @type {string} */ cls) { tool = cls; renderSidebar(); }
  function pickSlope(/** @type {string} */ s) {
    slope = s;
    const c = fc.hovered;
    if (c && state.cls.get(c.key) === "hill") {
      state.beginStroke();
      state.setSlope(c.key, s);
      state.endStroke();
    }
    renderSidebar();
  }

  // -- toolbar and banner -----------------------------------------------------------------

  function refreshChrome() {
    const dirty = state.dirty;
    toolbar.replaceChildren(
      h("strong", {}, [frame ? frame.frame_id : "no frame"]),
      h("span", { class: "dim", style: "color:var(--dim)" }, [file ? file.path : ""]),
      h("span", { class: "grow" }),
      h("span", { class: `dirty ${dirty ? "yes" : "no"}` }, [dirty ? "unsaved changes" : "saved"]),
      h("button", { onclick: () => state.undo(), ...(state.undoStack.length ? {} : { disabled: "" }) }, ["Undo"]),
      h("button", { onclick: () => state.redo(), ...(state.redoStack.length ? {} : { disabled: "" }) }, ["Redo"]),
      h("button", { onclick: () => fc.fitToWindow() }, ["Fit"]),
      h("button", { onclick: () => help.toggle(), title: "Keyboard help" }, ["?"]),
      h("button", { class: dirty ? "active" : "", onclick: save, ...(file ? {} : { disabled: "" }) }, ["Save"]),
    );
    renderSidebar();
    banner.className = failure ? "banner" : "";
    banner.replaceChildren(
      ...(failure
        ? [failure, h("button", { onclick: () => openFrame(frame, true) }, ["Reload from disk"]), h("button", { onclick: () => { failure = null; refreshChrome(); } }, ["Dismiss"])]
        : MOCK
          ? [h("span", {}, ["Mock mode: fixture data from EXP-007 (pan-mid-003); saves stay in memory."])]
          : []),
    );
    if (!failure && MOCK) banner.className = "banner info";
  }

  async function save() {
    if (!file || !frame) return;
    const doc = { ...file.document, cells: state.toCells(), labeller: labeller || file.document.labeller };
    try {
      const r = await api.writeLabels(file.path, doc, file.hash);
      file = { path: file.path, hash: r.file_hash, document: { ...doc, review: "human-reviewed" } };
      failure = null;
      state.markSaved();
    } catch (e) {
      failure =
        e instanceof ApiFailure && e.status === 409
          ? "Not saved: the label file changed on disk after it was loaded (409 conflict). Your edits are still here. Reload to see the current file, then redo your changes."
          : `Not saved: ${e instanceof Error ? e.message : e}`;
      refreshChrome();
    }
  }

  // -- loading ----------------------------------------------------------------------------

  async function openSession(/** @type {string} */ profile, /** @type {string|null} */ frameId = null) {
    session = await api.session(profile);
    await openFrame(session.frames.find((/** @type {any} */ f) => f.frame_id === frameId) ?? session.frames[0]);
  }

  /** @param {any} f @param {boolean} [force] skip the unsaved-changes prompt */
  async function openFrame(f, force = false) {
    if (!f) return;
    if (!force && state.dirty && !confirm("Discard unsaved changes on this frame?")) return;
    frame = f;
    failure = null;
    try {
      const [fcells, det] = await Promise.all([api.frameCells(session.profile, f.frame_id, await geo.mapFor(session.profile)), api.detect(session.profile, f.frame_id)]);
      cells = buildCells(fcells.cells, det.observations);
      if (f.label_files.length) {
        const r = await api.readLabels(f.label_files[0]);
        file = { path: r.path, hash: r.file_hash, document: r.document };
      } else {
        file = { path: newLabelPath(session.profile, f.frame_id), hash: null, document: newDocument(session.profile, f) };
      }
      state.load(file.document.cells);
      const img = new Image();
      img.src = api.imageUrl(f.path);
      await img.decode();
      fc.setFrame(img, cells);
      geo.attach(f, fcells);
    } catch (e) {
      failure = `Could not load ${f.frame_id}: ${e instanceof Error ? e.message : e}`;
    }
    refreshChrome();
  }

  /** Where a new label file goes: a `labels/` folder beside the profile. */
  function newLabelPath(/** @type {string} */ profile, /** @type {string} */ frameId) {
    return `${profile.split("/").slice(0, -1).join("/")}/labels/${frameId}.json`;
  }

  function newDocument(/** @type {string} */ profile, /** @type {any} */ f) {
    return {
      kind: "tvw-cell-labels", schema: 1, frame_id: f.frame_id, image: f.path, content_hash: f.content_hash,
      calibration: { profile, frame_id: f.frame_id }, split: "train", labeller: labeller || "studio", review: "human-reviewed",
      date: new Date().toISOString().slice(0, 10), cells: [],
    };
  }

  // -- keyboard ---------------------------------------------------------------------------

  window.addEventListener("keydown", (e) => {
    if (!root.isConnected || isTyping(e)) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); e.shiftKey ? state.redo() : state.undo(); }
    else if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); state.redo(); }
    else if ((e.ctrlKey || e.metaKey) && k === "s") { e.preventDefault(); save(); }
    else if (e.ctrlKey || e.metaKey || e.altKey) return;
    else if (e.key === "?") help.toggle();
    else if (k === "f") fc.fitToWindow();
    else if (k === "d") { setDetector(!fc.showDetector); renderSidebar(); }
    else if (k === "0") pick(ERASE);
    else if (/^[1-9]$/.test(k) && defaults.label_classes[Number(k) - 1]) pick(defaults.label_classes[Number(k) - 1]);
    else if (k in SLOPE_KEYS && defaults.label_classes.includes("hill")) pickSlope(SLOPE_KEYS[/** @type {keyof typeof SLOPE_KEYS} */ (k)]);
  });
  window.addEventListener("beforeunload", (e) => { if (root.isConnected && state.dirty) e.preventDefault(); });

  // -- start ------------------------------------------------------------------------------

  try {
    defaults = await api.defaults();
    sessions = await api.sessions();
    if (!sessions.length) throw new Error("no calibration profiles found under the studio root");
    refreshChrome();
    // Links: #/label?label_file=<path>&u=..&v=.. (eval view) or #/label?profile=..&frame=..&cell=u,v (board view).
    const link = new URLSearchParams(location.hash.split("?")[1] ?? "");
    const linked = link.get("label_file");
    if (linked) {
      const doc = (await api.readLabels(linked)).document;
      await openSession(doc.calibration.profile, doc.frame_id);
      fc.focusCell(Number(link.get("u")), Number(link.get("v")));
    } else {
      const target = hashTarget();
      const profile = sessions.some((/** @type {any} */ s) => s.profile === target.profile) ? target.profile : sessions[0].profile;
      await openSession(/** @type {string} */ (profile), target.frame);
      if (target.cell && profile === target.profile) fc.focusCell(target.cell[0], target.cell[1]);
    }
  } catch (e) {
    root.replaceChildren(h("p", { class: "placeholder" }, [`Could not start the label view: ${e instanceof Error ? e.message : e}`]));
  }
}
