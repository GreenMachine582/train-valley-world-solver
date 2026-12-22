// Geometry mode of the label view: edit where each cell's 4 corners are drawn (docs/studio-ui.md, "Geometry").
//
// Overlay geometry only, not a game rule: a corner's height is where the game draws its grid line, never a level or
// whether a build is valid. The geometry lives in the session's board map (tvw-board-map schema 3): a shared vertex
// table (linked corners) plus cells' own unlinked corners and per-frame nudges. Every point is a 3-D board point
// projected through the frame's camera (FrameCells.camera.projection), so an edit applies to every frame.
//
// Pointer, in geometry mode (G):
//   drag a corner            move it in board space (du, dv); a linked corner moves the shared vertex and every cell on it
//   Shift+drag               move it along the camera vertical (h), snapping to 0.5; Alt+Shift+drag: no snapping
//   Ctrl+drag                unlink this cell's corner (the cell under the pointer) and move only it
//   Alt+drag                 nudge the point in this frame only (a screen offset)
//   click a cell             select its cluster (connected cells with the same label); Shift+click adds or removes one cell
//   drag on empty space      lasso cells (Shift adds)
// Keys: ] / [ raise / lower the selection by 0.5, L relink the last unlinked corner, Esc clear the selection,
// Ctrl+Z / Ctrl+Y undo / redo, Ctrl+S save the board map.

import { ApiFailure, MOCK } from "./api.js";
import { boardApi } from "./board/board-api.js";
import { defaultMapPath } from "./board/board-model.js";
import { h } from "./dom.js";
import { isTyping } from "./frame-canvas.js";

const STEP = 0.5;
const HIT_PX = 9; // CSS pixels around a corner handle
const OFFS = [[0, 0], [1, 0], [1, 1], [0, 1]];
const key = (/** @type {number} */ u, /** @type {number} */ v) => `${u},${v}`;

/** @param {string} method @param {string} path @param {any} [body] */
async function call(method, path, body) {
  const r = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiFailure(r.status, data.detail && data.code ? data : { code: "error", detail: JSON.stringify(data) });
  return data;
}

// -- camera math ----------------------------------------------------------------------------

/** @param {number[][]} P 3 x 4 @param {number[]} p board (u, v, h) @returns {[number, number]} */
export function project(P, [u, v, z]) {
  const q = P.map((r) => r[0] * u + r[1] * v + r[2] * z + r[3]);
  return [q[0] / q[2], q[1] / q[2]];
}

/** Board (u, v) at height z under pixel (x, y). @param {number[][]} P @returns {[number, number]} */
export function unproject(P, x, y, z) {
  const m = P.map((r) => [r[0], r[1], r[2] * z + r[3]]); // the plane at height z: a homography
  const [a, b, c] = m;
  const det = a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]);
  const inv = [
    [b[1] * c[2] - b[2] * c[1], a[2] * c[1] - a[1] * c[2], a[1] * b[2] - a[2] * b[1]],
    [b[2] * c[0] - b[0] * c[2], a[0] * c[2] - a[2] * c[0], a[2] * b[0] - a[0] * b[2]],
    [b[0] * c[1] - b[1] * c[0], a[1] * c[0] - a[0] * c[1], a[0] * b[1] - a[1] * b[0]],
  ].map((r) => r.map((x) => x / det));
  const w = inv.map((r) => r[0] * x + r[1] * y + r[2]);
  return [w[0] / w[2], w[1] / w[2]];
}

/** The height whose projection of (u, v) is nearest pixel (x, y) (as terrain.CameraFit.height_for). */
export function heightAt(P, u, v, x, y) {
  let z = 0;
  for (let i = 0; i < 8; i++) {
    const p0 = project(P, [u, v, z]);
    const p1 = project(P, [u, v, z + 1e-3]);
    const j = [(p1[0] - p0[0]) / 1e-3, (p1[1] - p0[1]) / 1e-3];
    z += (j[0] * (x - p0[0]) + j[1] * (y - p0[1])) / Math.max(j[0] * j[0] + j[1] * j[1], 1e-12);
    z = Math.max(-20, Math.min(20, z));
  }
  return z;
}

const r4 = (/** @type {number} */ x) => Math.round(x * 1e4) / 1e4;

// -- the tool -------------------------------------------------------------------------------

/**
 * @typedef {{point:[number,number,number], linked:boolean, known:boolean, nudge:[number,number]}} CornerInfo
 * @typedef {{cell: any, k: number, linked: boolean, vu: number, vv: number, x: number, y: number}} Handle
 */

export class GeometryTool {
  /**
   * @param {{ canvas: HTMLCanvasElement, fc: import("./frame-canvas.js").FrameCanvas,
   *   labelOf: (key: string) => string|undefined, onChange?: () => void }} host
   */
  constructor(host) {
    this.host = host;
    this.on = false;
    /** @type {string|null} */ this.profile = null;
    /** @type {any} */ this.frame = null;
    this.mapPath = "";
    /** @type {{document: any, hash: string|null}|null} */ this.map = null;
    /** @type {number[][]|null} */ this.P = null;
    /** @type {Map<string, CornerInfo[]>} */ this.corners = new Map();
    /** @type {any[]} */ this.undoStack = [];
    /** @type {any[]} */ this.redoStack = [];
    this.dirty = false;
    this.message = "";
    /** @type {Set<string>} */ this.selection = new Set();
    /** @type {{u:number, v:number, k:number}|null} */ this.lastUnlinked = null;
    /** @type {any} */ this.drag = null;
    /** @type {[number, number][]|null} */ this.lasso = null;
    this.space = false;
    this.el = h("div", { class: "geometry-panel" });
    this.#bind();
    host.fc.afterDraw = (ctx, px) => this.#draw(ctx, px);
    this.render();
  }

  /** The board map path to draw frames with, loading the map once per session. MOCK: none. */
  async mapFor(/** @type {string} */ profile) {
    if (MOCK) return undefined;
    if (profile !== this.profile) {
      this.profile = profile;
      this.mapPath = defaultMapPath(profile);
      this.map = null;
      this.undoStack = [];
      this.redoStack = [];
      this.dirty = false;
      await this.load(false);
    }
    return this.map ? this.mapPath : undefined;
  }

  /** Read the saved map (`quiet`: a missing file is no error). */
  async load(redraw = true) {
    try {
      const r = await boardApi.read(this.mapPath);
      if (r.document.profile !== this.profile) throw new Error(`${this.mapPath} is a map of ${r.document.profile}`);
      this.map = { document: r.document, hash: r.file_hash };
      this.message = `Geometry from ${this.mapPath}.`;
    } catch (e) {
      this.map = null;
      this.message = e instanceof ApiFailure && e.status === 404 ? `No board map at ${this.mapPath}: drawn with this frame's own readings.` : `Could not load ${this.mapPath}: ${e instanceof Error ? e.message : e}`;
    }
    this.undoStack = [];
    this.redoStack = [];
    this.dirty = false;
    if (redraw && this.frame) await this.#apply([], false);
    this.render();
  }

  /** A new, empty map of the session (no labels, no detection): the geometry the frame shows, plus your edits. */
  async createMap() {
    if (!this.profile) return;
    try {
      const v = await call("POST", "/api/board-map/build", { profile: this.profile, label_files: [], detect: false });
      this.map = { document: v.document, hash: null };
      this.dirty = true;
      if (this.frame) await this.#apply([], false);
      this.message = `New map for ${this.mapPath}: save to write it. Build it in the board view to add labels and detector vertices.`;
    } catch (e) {
      this.message = `Could not create a map: ${e instanceof Error ? e.message : e}`;
    }
    this.render();
  }

  /** Called by the label view after a frame is drawn: its camera and every cell's corners. */
  attach(/** @type {any} */ frame, /** @type {any} */ fcells) {
    this.frame = frame;
    this.P = fcells.camera ? fcells.camera.projection : null;
    this.corners = new Map(fcells.cells.map((/** @type {any} */ c) => [key(c.u, c.v), c.corners ?? []]));
    this.selection.clear();
    this.drag = null;
    this.render();
  }

  /** Replace the drawn cells' polygons with a FrameCells response. */
  #refresh(/** @type {any} */ fcells) {
    this.P = fcells.camera ? fcells.camera.projection : this.P;
    const byKey = new Map(fcells.cells.map((/** @type {any} */ c) => [key(c.u, c.v), c]));
    for (const c of this.host.fc.cells) {
      const n = byKey.get(c.key);
      if (!n) continue;
      c.polygon = n.polygon;
      this.corners.set(c.key, n.corners ?? []);
      setBox(c);
    }
    this.host.fc.render();
  }

  /** POST the edits (none: just redraw) and take the result; `record` keeps an undo step. */
  async #apply(/** @type {any[]} */ edits, record = true, /** @type {any} */ doc = null) {
    if (!this.map) return;
    const before = this.map.document;
    try {
      const r = await call("POST", "/api/board-map/geometry", { document: doc ?? before, edits, frame_id: this.frame?.frame_id ?? null });
      if (record) {
        this.undoStack.push(before);
        this.redoStack = [];
      }
      this.map = { ...this.map, document: r.document };
      if (edits.length || doc) this.dirty = true;
      if (r.frame) this.#refresh(r.frame);
      this.message = "";
    } catch (e) {
      this.message = `Edit refused: ${e instanceof Error ? e.message : e}`;
      if (this.frame) this.#apply([], false); // put the drawing back
    }
    this.render();
  }

  undo() {
    const doc = this.undoStack.pop();
    if (!doc || !this.map) return;
    this.redoStack.push(this.map.document);
    this.#apply([], false, doc);
  }

  redo() {
    const doc = this.redoStack.pop();
    if (!doc || !this.map) return;
    this.undoStack.push(this.map.document);
    this.#apply([], false, doc);
  }

  async save() {
    if (!this.map) return;
    try {
      const r = await boardApi.write(this.mapPath, this.map.document, this.map.hash);
      this.map = { ...this.map, hash: r.file_hash };
      this.dirty = false;
      this.message = `Saved ${this.mapPath}.`;
    } catch (e) {
      this.message = e instanceof ApiFailure && e.status === 409
        ? `Not saved: ${this.mapPath} changed on disk after it was read (409 conflict). Your edits are still here; reload the map to see the file.`
        : `Not saved: ${e instanceof Error ? e.message : e}`;
    }
    this.render();
  }

  raise(/** @type {number} */ dh) {
    if (!this.selection.size) return void this.#say("Select cells first: click a cell for its cluster, or lasso.");
    this.#apply([{ op: "raise", cells: [...this.selection].map((s) => s.split(",").map(Number)), dh }]);
  }

  relink() {
    const c = this.lastUnlinked;
    if (!c) return void this.#say("No unlinked corner picked: Ctrl+drag a corner to unlink it first.");
    this.lastUnlinked = null;
    this.#apply([{ op: "relink", u: c.u, v: c.v, corner: c.k }]);
  }

  #say(/** @type {string} */ text) {
    this.message = text;
    this.render();
  }

  setOn(/** @type {boolean} */ on) {
    this.on = on && !MOCK;
    this.host.fc.canvas.style.cursor = this.on ? "crosshair" : "";
    this.render();
    this.host.fc.render();
  }

  // -- panel --------------------------------------------------------------------------------

  render() {
    const can = !!this.map;
    const btn = (/** @type {string} */ label, /** @type {() => void} */ fn, ok = true, title = "") =>
      h("button", { onclick: fn, title, ...(ok ? {} : { disabled: "" }) }, [label]);
    this.el.replaceChildren(
      h("h3", {}, ["Geometry"]),
      h("label", { class: "row" }, [
        h("input", { type: "checkbox", ...(this.on ? { checked: "" } : {}), ...(MOCK ? { disabled: "" } : {}), onchange: (/** @type {any} */ e) => this.setOn(e.target.checked) }),
        "geometry mode ", h("kbd", {}, ["G"]),
      ]),
      h("input", { type: "text", value: this.mapPath, style: "width:100%", title: "Board map file holding the geometry", onchange: (/** @type {any} */ e) => { this.mapPath = e.target.value.trim(); } }),
      h("div", { class: "row geometry-buttons" }, [
        btn("Load", () => this.load(), !MOCK, "Read the board map and redraw"),
        ...(can ? [] : [btn("New map", () => this.createMap(), !MOCK && !!this.profile, "An empty board map of this session, to hold geometry edits")]),
        btn("Save", () => this.save(), can && this.dirty, "Ctrl+S in geometry mode"),
      ]),
      h("div", { class: "row geometry-buttons" }, [
        btn("Undo", () => this.undo(), this.undoStack.length > 0),
        btn("Redo", () => this.redo(), this.redoStack.length > 0),
        btn("Raise", () => this.raise(STEP), can && this.selection.size > 0, "] : the selected cells up by 0.5"),
        btn("Lower", () => this.raise(-STEP), can && this.selection.size > 0, "[ : the selected cells down by 0.5"),
        btn("Relink", () => this.relink(), can && !!this.lastUnlinked, "L : link the last unlinked corner back to its vertex"),
      ]),
      h("div", { class: "dim geometry-status" }, [
        this.map ? `${this.dirty ? "unsaved geometry" : "geometry saved"}; ${this.selection.size} selected` : "no board map",
        this.message ? h("div", {}, [this.message]) : "",
      ]),
      h("div", { class: "dim geometry-note" }, ["Overlay geometry only: heights say where the game draws its grid, not levels or what can be built."]),
    );
  }

  // -- pointer ------------------------------------------------------------------------------

  /** Frame point under a pointer event. @param {PointerEvent} e */
  #at(e) {
    const r = this.host.fc.canvas.getBoundingClientRect();
    return this.host.fc.view.toFrame(e.clientX - r.left, e.clientY - r.top);
  }

  /** The handle nearest (x, y) within HIT_PX, preferring corners of `prefer` (a cell). @returns {Handle|null} */
  #hit(/** @type {number} */ x, /** @type {number} */ y, /** @type {any} */ prefer = null) {
    const tol = HIT_PX / this.host.fc.view.scale;
    /** @type {Handle|null} */ let best = null;
    let bestD = tol;
    for (const c of this.host.fc.cells) {
      const [x0, y0, x1, y1] = c.bbox;
      if (x < x0 - tol || x > x1 + tol || y < y0 - tol || y > y1 + tol) continue;
      const info = this.corners.get(c.key) ?? [];
      for (let k = 0; k < 4; k++) {
        const [px, py] = c.polygon[k];
        const d = Math.hypot(px - x, py - y) - (prefer && c === prefer ? tol / 2 : 0);
        if (d < bestD) {
          bestD = d;
          best = { cell: c, k, linked: info[k]?.linked ?? true, vu: c.u + OFFS[k][0], vv: c.v + OFFS[k][1], x: px, y: py };
        }
      }
    }
    return best;
  }

  #cellAt(/** @type {number} */ x, /** @type {number} */ y) {
    for (const c of this.host.fc.cells) if (insidePoly(c.polygon, x, y)) return c;
    return null;
  }

  #bind() {
    const cv = this.host.fc.canvas;
    const stop = (/** @type {Event} */ e) => { e.stopImmediatePropagation(); e.preventDefault(); };
    cv.addEventListener("pointerdown", (e) => {
      if (!this.on || e.button !== 0 || this.space) return;
      stop(e);
      cv.setPointerCapture(e.pointerId);
      const [x, y] = this.#at(e);
      if (!this.map || !this.P) return void this.#say(this.map ? "This frame has no camera." : "Load or create a board map first.");
      const under = this.#cellAt(x, y);
      const hit = this.#hit(x, y, e.ctrlKey ? under : null);
      if (hit) {
        const info = (this.corners.get(hit.cell.key) ?? [])[hit.k];
        if (!info) return;
        const unlink = e.ctrlKey && hit.linked;
        const mode = e.altKey && !e.shiftKey ? "nudge" : e.shiftKey ? (e.altKey ? "height-free" : "height") : "board";
        this.drag = { hit, info, unlink, mode, start: [x, y], point: [...info.point], nudge: [...info.nudge], moved: false };
        if (!hit.linked || unlink) this.lastUnlinked = { u: hit.cell.u, v: hit.cell.v, k: hit.k };
      } else {
        this.lasso = [[x, y]];
        this.drag = { lasso: true, shift: e.shiftKey, start: [x, y], cell: under, moved: false };
      }
      this.host.fc.render();
    }, true);
    cv.addEventListener("pointermove", (e) => {
      if (!this.drag) return;
      const [x, y] = this.#at(e);
      const d = this.drag;
      if (Math.hypot(x - d.start[0], y - d.start[1]) * this.host.fc.view.scale > 2) d.moved = true;
      if (d.lasso) {
        if (d.moved) this.lasso?.push([x, y]);
      } else if (d.moved) {
        this.#dragTo(x, y);
      }
      this.host.fc.render();
    }, true);
    const up = (/** @type {PointerEvent} */ e) => {
      const d = this.drag;
      if (!d) return;
      this.drag = null;
      if (d.lasso) {
        if (!d.moved) this.#pick(d.cell, d.shift);
        else this.#lassoSelect(d.shift);
        this.lasso = null;
        this.render();
        this.host.fc.render();
        return;
      }
      if (!d.moved) return void this.host.fc.render();
      this.#commit(d, e.altKey);
    };
    cv.addEventListener("pointerup", up, true);
    cv.addEventListener("pointercancel", () => { this.drag = null; this.lasso = null; this.host.fc.render(); }, true);
    window.addEventListener("keydown", (e) => {
      if (e.code === "Space") this.space = true;
      if (!this.host.fc.canvas.isConnected || isTyping(e) || MOCK) return;
      const k = e.key.toLowerCase();
      if (!e.ctrlKey && !e.metaKey && !e.altKey && k === "g") { stop(e); this.setOn(!this.on); return; }
      if (!this.on) return;
      const ctrl = e.ctrlKey || e.metaKey;
      if (ctrl && k === "z") { stop(e); e.shiftKey ? this.redo() : this.undo(); }
      else if (ctrl && k === "y") { stop(e); this.redo(); }
      else if (ctrl && k === "s") { stop(e); this.save(); }
      else if (ctrl || e.altKey) return;
      else if (e.key === "]") { stop(e); this.raise(STEP); }
      else if (e.key === "[") { stop(e); this.raise(-STEP); }
      else if (k === "l") { stop(e); this.relink(); }
      else if (e.key === "Escape") { this.selection.clear(); this.render(); this.host.fc.render(); }
      else if (/^[0-9]$/.test(k) || "qeczxbi".includes(k)) stop(e); // no painting or flag keys in geometry mode
    }, true);
    window.addEventListener("keyup", (e) => { if (e.code === "Space") this.space = false; });
  }

  /** The dragged point's new 3-D board point (or nudge), drawn live on every cell it moves. */
  #dragTo(/** @type {number} */ x, /** @type {number} */ y) {
    const d = this.drag;
    const P = /** @type {number[][]} */ (this.P);
    const [dx, dy] = [x - d.start[0], y - d.start[1]];
    let point = d.point;
    let nudge = d.nudge;
    const drawn = project(P, d.point);
    if (d.mode === "nudge") {
      nudge = [d.nudge[0] + dx, d.nudge[1] + dy];
    } else if (d.mode === "board") {
      const [u, v] = unproject(P, drawn[0] + dx, drawn[1] + dy, d.point[2]);
      point = [u, v, d.point[2]];
    } else {
      let z = heightAt(P, d.point[0], d.point[1], drawn[0] + dx, drawn[1] + dy);
      if (d.mode === "height") z = Math.round(z / STEP) * STEP;
      point = [d.point[0], d.point[1], z];
    }
    d.newPoint = point;
    d.newNudge = nudge;
    const [px, py] = project(P, point);
    const xy = [px + nudge[0], py + nudge[1]];
    for (const [c, k] of this.#affected(d)) {
      c.polygon = c.polygon.map((/** @type {number[]} */ q, /** @type {number} */ i) => (i === k ? xy : q));
      setBox(c);
    }
  }

  /** The (cell, corner) pairs a drag moves: every linked corner on the vertex, or the one corner. */
  #affected(/** @type {any} */ d) {
    const { hit } = d;
    if (!hit.linked || d.unlink) return [[hit.cell, hit.k]];
    /** @type {[any, number][]} */ const out = [];
    for (const [k, [a, b]] of OFFS.entries()) {
      const c = this.host.fc.cells.find((q) => q.u === hit.vu - a && q.v === hit.vv - b);
      if (c && (this.corners.get(c.key)?.[k]?.linked ?? true)) out.push([c, k]);
    }
    return out;
  }

  #commit(/** @type {any} */ d) {
    const { hit } = d;
    const p = d.newPoint ?? d.point;
    const n = d.newNudge ?? d.nudge;
    const self = !hit.linked || d.unlink;
    /** @type {any[]} */ const edits = [];
    if (d.mode === "nudge") {
      if (d.unlink) edits.push({ op: "unlink", u: hit.cell.u, v: hit.cell.v, corner: hit.k });
      edits.push(self
        ? { op: "nudge", frame_id: this.frame.frame_id, u: hit.cell.u, v: hit.cell.v, corner: hit.k, dx: r4(n[0]), dy: r4(n[1]) }
        : { op: "nudge", frame_id: this.frame.frame_id, u: hit.vu, v: hit.vv, corner: null, dx: r4(n[0]), dy: r4(n[1]) });
    } else {
      const values = { du: r4(p[0] - hit.vu), dv: r4(p[1] - hit.vv), h: r4(p[2]) };
      edits.push(self ? { op: "move-corner", u: hit.cell.u, v: hit.cell.v, corner: hit.k, ...values } : { op: "move-vertex", u: hit.vu, v: hit.vv, ...values });
    }
    this.#apply(edits);
  }

  /** Click: the cluster of connected cells with the clicked cell's label (Shift: toggle one cell). */
  #pick(/** @type {any} */ cell, /** @type {boolean} */ shift) {
    if (!cell) {
      if (!shift) this.selection.clear();
      return;
    }
    if (shift) {
      this.selection.has(cell.key) ? this.selection.delete(cell.key) : this.selection.add(cell.key);
      return;
    }
    const label = this.host.labelOf(cell.key);
    const shown = new Set(this.host.fc.cells.map((c) => c.key));
    const out = new Set([cell.key]);
    const todo = [[cell.u, cell.v]];
    while (todo.length && out.size < 5000) {
      const [u, v] = /** @type {number[]} */ (todo.pop());
      for (const [a, b] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const k = key(u + a, v + b);
        if (!out.has(k) && shown.has(k) && this.host.labelOf(k) === label) {
          out.add(k);
          todo.push([u + a, v + b]);
        }
      }
    }
    this.selection = out;
    this.message = `${out.size} cells selected (${label ?? "unlabelled"}, connected): ] raises, [ lowers.`;
  }

  #lassoSelect(/** @type {boolean} */ shift) {
    const poly = this.lasso ?? [];
    if (!shift) this.selection.clear();
    if (poly.length < 3) return;
    for (const c of this.host.fc.cells) {
      const cx = c.polygon.reduce((s, q) => s + q[0], 0) / 4;
      const cy = c.polygon.reduce((s, q) => s + q[1], 0) / 4;
      if (insidePoly(poly, cx, cy)) this.selection.add(c.key);
    }
    this.message = `${this.selection.size} cells selected: ] raises, [ lowers.`;
  }

  // -- drawing ------------------------------------------------------------------------------

  #draw(/** @type {CanvasRenderingContext2D} */ ctx, /** @type {number} */ px) {
    if (!this.on) return;
    const cells = this.host.fc.cells;
    ctx.save();
    ctx.globalAlpha = 1;
    if (this.selection.size) {
      ctx.fillStyle = "rgba(255,255,255,0.28)";
      for (const c of cells) {
        if (!this.selection.has(c.key)) continue;
        ctx.beginPath();
        c.polygon.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.closePath();
        ctx.fill();
      }
    }
    const scale = this.host.fc.view.scale;
    const seen = new Set();
    for (const c of cells) {
      if (Math.max(c.bbox[2] - c.bbox[0], c.bbox[3] - c.bbox[1]) * scale < 14) continue; // too small to grab
      const info = this.corners.get(c.key) ?? [];
      for (let k = 0; k < 4; k++) {
        const ci = info[k];
        const linked = ci?.linked ?? true;
        const id = linked ? `v${c.u + OFFS[k][0]},${c.v + OFFS[k][1]}` : `c${c.key},${k}`;
        if (seen.has(id)) continue;
        seen.add(id);
        const [x, y] = c.polygon[k];
        ctx.beginPath();
        if (linked) ctx.arc(x, y, 3.2 * px, 0, 2 * Math.PI);
        else ctx.rect(x - 3.5 * px, y - 3.5 * px, 7 * px, 7 * px);
        ctx.fillStyle = linked ? (ci?.known === false ? "rgba(0,0,0,0.35)" : "#fff") : "#ff9800";
        ctx.strokeStyle = ci?.known === false ? "#fff" : "#000";
        ctx.lineWidth = px;
        ctx.fill();
        ctx.stroke();
      }
    }
    if (this.lasso && this.lasso.length > 1) {
      ctx.beginPath();
      this.lasso.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      ctx.strokeStyle = "#ffe14d";
      ctx.setLineDash([4 * px, 3 * px]);
      ctx.lineWidth = 1.5 * px;
      ctx.stroke();
    }
    ctx.restore();
  }
}

function setBox(/** @type {any} */ c) {
  const xs = c.polygon.map((/** @type {number[]} */ q) => q[0]);
  const ys = c.polygon.map((/** @type {number[]} */ q) => q[1]);
  c.bbox = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

/** @param {number[][]} p @param {number} x @param {number} y */
function insidePoly(p, x, y) {
  let hit = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    const [xi, yi] = p[i];
    const [xj, yj] = p[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}
