// The Board view: a session's board map in (u, v) space, a cell panel with its crop in every frame, filters,
// and validation saved to the board map file. Builds against docs/studio-api.md ("Board map").

import { api, ApiFailure, MOCK } from "../api.js";
import { terrainColor } from "../colors.js";
import { h } from "../dom.js";
import { isTyping } from "../frame-canvas.js";
import { boardApi } from "./board-api.js";
import { BoardCanvas } from "./board-canvas.js";
import { defaultMapPath, labelFilesOf, mapCells, noFilter, stepConflict } from "./board-model.js";
import { renderCellPanel } from "./cell-panel.js";
import { describeTile } from "../tile-draw.js";
import { bindOverlayKeys, overlayControls } from "../overlay-settings.js";

const CSS = new URL("../../css/board.css", import.meta.url).href;

const errText = (/** @type {unknown} */ e) => (e instanceof Error ? e.message : String(e));

/** @param {HTMLElement} root */
export async function mountBoardView(root) {
  if (!document.querySelector(`link[href="${CSS}"]`)) document.head.append(h("link", { rel: "stylesheet", href: CSS }));
  if (MOCK) {
    root.replaceChildren(h("p", { class: "placeholder" }, ["The board view needs the real API: the mock fixtures have no board map. Open the studio without ?mock=1."]));
    return;
  }

  /** @type {any} */ let defaults;
  /** @type {any[]} */ let sessions = [];
  /** @type {any} */ let session = null;
  let mapPath = "";
  /** @type {{document: any, summary: any, conflicts: any[]}|null} */ let map = null;
  /** @type {string|null} */ let fileHash = null; // of the saved file the map was read from or written to
  let dirty = false;
  let busy = "";
  /** @type {{kind: "error"|"info", text: string}|null} */ let message = null;
  /** @type {import("./board-model.js").MapCell[]} */ let cells = [];
  /** @type {string|null} */ let selected = null;
  /** @type {any} */ let detail = null; // GET /api/board-map/cell of the selected cell
  /** @type {string|null} */ let detailError = null;

  bindOverlayKeys();
  const overlayBox = overlayControls();
  const toolbar = h("div", { class: "toolbar" });
  const filters = h("div", { class: "toolbar filters" });
  const summaryBar = h("div", { class: "summary-bar" });
  const banner = h("div");
  const panel = h("div", { class: "panel-slot" });
  const canvas = /** @type {HTMLCanvasElement} */ (h("canvas", { id: "canvas" }));
  const tooltip = h("div", { id: "tooltip" });
  const stage = h("div", { class: "stage" }, [toolbar, filters, summaryBar, banner, h("div", { id: "canvas-wrap" }, [canvas])]);
  root.replaceChildren(h("div", { class: "label-view board-view" }, [stage, panel]), tooltip);

  const bc = new BoardCanvas(canvas, {
    hover: (c, e) => {
      if (!c) {
        tooltip.style.display = "none";
        return;
      }
      tooltip.style.display = "block";
      tooltip.textContent = [
        `(u ${c.u}, v ${c.v})  ${describeTile({ terrain: c.terrain, flags: c.flags, ignore: c.ignore })}${c.slope ? ` (rises towards ${c.slope})` : ""}`,
        `${c.frames} frame${c.frames === 1 ? "" : "s"}${c.validated ? "  validated" : ""}`,
        c.conflicts.length ? `conflict: ${c.conflicts.join(", ")}` : "",
        c.notes ? `notes: ${c.notes}` : "",
      ].filter(Boolean).join("\n");
      tooltip.style.left = `${e.clientX + 14}px`;
      tooltip.style.top = `${e.clientY + 14}px`;
    },
    select: (c) => selectCell(c.key),
  });

  // -- chrome -----------------------------------------------------------------------------

  function renderToolbar() {
    toolbar.replaceChildren(
      h("select", { title: "Session (calibration profile)", onchange: (/** @type {any} */ e) => openSession(e.target.value) },
        sessions.map((s) => {
          const o = h("option", { value: s.profile }, [`${s.profile.split("/").slice(-2).join("/")} (${s.frame_count})`]);
          if (session && s.profile === session.profile) o.setAttribute("selected", "");
          return o;
        })),
      h("input", { type: "text", value: mapPath, style: "width:280px", title: "Board map file", onchange: (/** @type {any} */ e) => { mapPath = e.target.value.trim(); fileHash = null; } }),
      h("button", { onclick: () => load(), ...(busy ? { disabled: "" } : {}), title: "Read the saved map" }, ["Load saved"]),
      h("button", { onclick: () => build(), ...(busy ? { disabled: "" } : {}), title: "Merge the labels and run the detector on every frame; keeps the saved map's human edits" }, ["Build"]),
      h("span", { class: "grow" }),
      h("span", { class: "dim", style: "color:var(--dim)" }, [busy]),
      h("span", { class: `dirty ${dirty ? "yes" : "no"}` }, [map ? (dirty ? "unsaved changes" : "saved") : ""]),
      h("button", { onclick: () => bc.fit() }, ["Fit"]),
      h("button", { class: dirty ? "active" : "", onclick: save, ...(map && !busy ? {} : { disabled: "" }), title: "Ctrl+S" }, ["Save"]),
    );
  }

  function renderFilters() {
    const f = bc.filter;
    const terrains = defaults ? defaults.terrains : [];
    filters.replaceChildren(
      h("label", { class: "row" }, [h("input", { type: "checkbox", id: "f-conflicts", ...(f.conflictsOnly ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => setFilter({ conflictsOnly: e.target.checked }) }), "only conflicts"]),
      h("label", { class: "row" }, [h("input", { type: "checkbox", id: "f-unvalidated", ...(f.unvalidatedOnly ? { checked: "" } : {}), onchange: (/** @type {any} */ e) => setFilter({ unvalidatedOnly: e.target.checked }) }), "only unvalidated"]),
      h("label", { class: "row" }, ["terrain",
        h("select", { id: "f-terrain", onchange: (/** @type {any} */ e) => setFilter({ terrain: e.target.value }) },
          ["all", ...terrains].map((/** @type {string} */ c) => {
            const o = h("option", { value: c }, [c]);
            if (c === f.terrain) o.setAttribute("selected", "");
            return o;
          }))]),
      h("label", { class: "row" }, ["flag",
        h("select", { id: "f-flag", onchange: (/** @type {any} */ e) => setFilter({ flag: e.target.value }) },
          ["all", ...(defaults ? defaults.flags : []), "ignore"].map((/** @type {string} */ c) => {
            const o = h("option", { value: c }, [c]);
            if (c === f.flag) o.setAttribute("selected", "");
            return o;
          }))]),
      overlayBox,
      h("span", { class: "grow" }),
      h("span", { class: "dim", style: "color:var(--dim)" }, [h("kbd", {}, ["N"]), " / ", h("kbd", {}, ["P"]), " next / previous conflict  ", h("kbd", {}, ["O"]), " overlay  ", h("kbd", {}, ["R"]), " hold: raw  ", h("kbd", {}, ["V"]), " validate  ", h("kbd", {}, ["F"]), " fit  ", h("kbd", {}, ["Esc"]), " close"]),
    );
  }

  /** @param {Partial<import("./board-model.js").Filter>} part */
  function setFilter(part) {
    bc.filter = { ...bc.filter, ...part };
    bc.render();
  }

  function renderSummary() {
    if (!map) return summaryBar.replaceChildren(h("span", { class: "dim", style: "color:var(--dim)" }, ["No map loaded. Build one from this session's labels and detections, or load a saved map."]));
    const s = map.summary;
    const stat = (/** @type {string} */ k, /** @type {any} */ v, /** @type {string} */ cls = "") => h("span", { class: `stat ${cls}` }, [h("b", {}, [String(v)]), ` ${k}`]);
    const kinds = Object.entries(s.conflicts).filter(([, n]) => /** @type {number} */ (n) > 0).map(([k, n]) => `${k} ${n}`).join(", ");
    summaryBar.replaceChildren(
      stat("cells", s.cells),
      stat("frames", s.frames),
      stat("labelled", s.labelled_cells),
      stat("detected", s.detected_cells),
      stat("in several frames", s.cells_in_several_frames),
      stat("agreeing", s.agreeing_cells),
      h("span", { class: `stat ${s.conflicting_cells ? "bad" : ""}`, title: kinds }, [h("b", {}, [String(s.conflicting_cells)]), ` conflicting${kinds ? ` (${kinds})` : ""}`]),
      h("span", { class: "stat good" }, [h("b", {}, [String(s.validated)]), ` validated of ${s.cells}`]),
      ...Object.entries(s.terrains).map(([c, n]) => h("span", { class: "stat" }, [h("span", { class: "swatch", style: `background:${terrainColor(c)}` }), ` ${c} `, h("b", {}, [String(n)])])),
      ...Object.entries(s.flags).map(([c, n]) => h("span", { class: "stat" }, [h("span", { class: `swatch hatch hatch-${c}` }), ` ${c} `, h("b", {}, [String(n)])])),
      h("span", { class: "stat" }, [h("span", { class: "swatch cross" }), " ignore ", h("b", {}, [String(s.ignored)])]),
    );
  }

  function renderBanner() {
    banner.className = message ? `banner ${message.kind === "info" ? "info" : ""}` : "";
    banner.replaceChildren(...(message ? [message.text, h("button", { onclick: () => { message = null; renderBanner(); } }, ["Dismiss"])] : []));
  }

  function renderPanel() {
    const cell = selected ? bc.index.get(selected) : null;
    if (!cell || !map) return panel.replaceChildren();
    panel.replaceChildren(renderCellPanel({
      cell, detail, error: detailError, profile: session.profile, terrains: defaults.terrains, flags: defaults.flags,
      onEdit: (edit) => applyEdit(cell, edit), onClose: () => selectCell(null),
    }));
  }

  function refresh() {
    renderToolbar();
    renderFilters();
    renderSummary();
    renderBanner();
    renderPanel();
  }

  // -- map state --------------------------------------------------------------------------

  /** @param {{document: any, summary: any, conflicts: any[]}} view @param {boolean} refit */
  function setMap(view, refit) {
    map = { document: view.document, summary: view.summary, conflicts: view.conflicts };
    cells = mapCells(view.document, view.conflicts);
    bc.setCells(cells, refit);
    if (selected && !bc.index.has(selected)) selected = null;
    bc.selected = selected;
  }

  /** @param {string|null} key */
  async function selectCell(key) {
    selected = key;
    bc.selected = key;
    detail = null;
    detailError = null;
    refresh();
    bc.render();
    if (!key || !session) return;
    const c = bc.index.get(key);
    if (!c) return;
    try {
      const d = await boardApi.cell(session.profile, c.u, c.v, labelFilesOf(session.frames), fileHash ? mapPath : null);
      if (selected !== key) return; // moved on while it loaded
      detail = d;
    } catch (e) {
      if (selected !== key) return;
      detailError = `Could not load the frames of this cell: ${errText(e)}`;
    }
    renderPanel();
  }

  /** Preview an edit through the API (nothing is written) and take the returned map. */
  async function applyEdit(/** @type {import("./board-model.js").MapCell} */ cell, /** @type {Record<string, any>} */ edit) {
    if (!map) return;
    try {
      const view = await boardApi.edit(map.document, [{ u: cell.u, v: cell.v, ...edit }]);
      setMap(view, false);
      dirty = true;
      message = null;
    } catch (e) {
      message = { kind: "error", text: `Edit refused: ${errText(e)}` };
    }
    refresh();
  }

  // -- loading, building, saving ----------------------------------------------------------

  async function openSession(/** @type {string} */ profile) {
    if (dirty && !confirm("Discard the unsaved map changes?")) return refresh();
    try {
      session = await api.session(profile);
    } catch (e) {
      message = { kind: "error", text: `Could not open ${profile}: ${errText(e)}` };
      return refresh();
    }
    mapPath = defaultMapPath(profile);
    map = null;
    cells = [];
    fileHash = null;
    dirty = false;
    selected = null;
    bc.setCells([], true);
    await load(true);
  }

  /** @param {boolean} [quiet] no message when the file does not exist yet */
  async function load(quiet = false) {
    if (dirty && !quiet && !confirm("Discard the unsaved map changes?")) return;
    busy = "Loading...";
    refresh();
    try {
      const r = await boardApi.read(mapPath);
      if (r.document.profile !== session.profile) throw new Error(`${mapPath} is a map of ${r.document.profile}, not this session`);
      fileHash = r.file_hash;
      dirty = false;
      selected = null;
      detail = null;
      setMap(r, true);
      message = { kind: "info", text: `Loaded ${mapPath}.` };
    } catch (e) {
      message = e instanceof ApiFailure && e.status === 404
        ? (quiet ? null : { kind: "error", text: `No saved map at ${mapPath}. Build one.` })
        : { kind: "error", text: `Could not load ${mapPath}: ${errText(e)}` };
      if (message === null && quiet) message = { kind: "info", text: `No saved map at ${mapPath} yet: press Build to make one.` };
    }
    busy = "";
    refresh();
  }

  async function build() {
    if (dirty && !confirm("Building replaces the unsaved map changes. Continue?")) return;
    busy = "Building (runs the detector on every frame)...";
    message = null;
    refresh();
    try {
      // Keep the human work of a saved map: read it first for its hash, and send it as the base.
      let base = null;
      let hash = null;
      try {
        hash = (await boardApi.read(mapPath)).file_hash;
        base = mapPath;
      } catch (e) {
        if (!(e instanceof ApiFailure && e.status === 404)) throw e;
      }
      const view = await boardApi.build(session.profile, labelFilesOf(session.frames), base);
      fileHash = hash;
      dirty = true; // built, not yet saved
      selected = null;
      detail = null;
      setMap(view, true);
      message = { kind: "info", text: `Built ${view.summary.cells} cells from ${view.summary.frames} frames${base ? `, keeping the edits in ${base}` : ""}. Save to write ${mapPath}.` };
    } catch (e) {
      message = { kind: "error", text: `Build failed: ${errText(e)}` };
    }
    busy = "";
    refresh();
  }

  async function save() {
    if (!map) return;
    busy = "Saving...";
    refresh();
    try {
      const r = await boardApi.write(mapPath, map.document, fileHash);
      fileHash = r.file_hash;
      dirty = false;
      message = { kind: "info", text: `Saved ${mapPath}.` };
    } catch (e) {
      message = {
        kind: "error",
        text: e instanceof ApiFailure && e.status === 409
          ? `Not saved: ${mapPath} changed on disk after it was read (409 conflict). Your edits are still here. Press Load saved to see the current file, then redo them, or Build to merge them with your labels.`
          : `Not saved: ${errText(e)}`,
      };
    }
    busy = "";
    refresh();
  }

  // -- keyboard ---------------------------------------------------------------------------

  window.addEventListener("keydown", (e) => {
    if (!root.isConnected || isTyping(e) || (e.target instanceof HTMLTextAreaElement)) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "s") { e.preventDefault(); save(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (k === "n" || k === "p") {
      const next = stepConflict(cells, selected, k === "n" ? 1 : -1);
      if (next) { selectCell(next.key); bc.reveal(next.key); }
    } else if (k === "v" && selected) {
      const c = bc.index.get(selected);
      if (c) applyEdit(c, { validated: !c.validated });
    } else if (k === "f") bc.fit();
    else if (e.key === "Escape") selectCell(null);
  });
  window.addEventListener("beforeunload", (e) => { if (root.isConnected && dirty) e.preventDefault(); });

  // -- start ------------------------------------------------------------------------------

  try {
    defaults = await api.defaults();
    sessions = await api.sessions();
    if (!sessions.length) throw new Error("no calibration profiles found under the studio root");
    refresh();
    // `#/board?profile=..&cell=u,v` opens that session with the cell selected.
    const link = new URLSearchParams(location.hash.split("?")[1] ?? "");
    const first = sessions.find((s) => s.profile === link.get("profile")) ?? sessions[0];
    await openSession(first.profile);
    const want = link.get("cell");
    if (want && bc.index.has(want)) { await selectCell(want); bc.reveal(want); }
  } catch (e) {
    root.replaceChildren(h("p", { class: "placeholder" }, [`Could not start the board view: ${errText(e)}`]));
  }
}
