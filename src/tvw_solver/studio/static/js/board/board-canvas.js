// The board map on a canvas, in board (u, v) space: a diamond per cell coloured by terrain, hatched for
// locked and blocked, crossed for ignore, hills shaded along their slope with an arrow, conflicts and validated cells marked. Pan and zoom as in the label view.

import { DISAGREE, HILL_RAMP, terrainColor } from "../colors.js";
import { drawFlags } from "../tile-draw.js";
import { Viewport } from "../viewport.js";
import { bounds, cellAtPoint, corners, passes, project, SLOPE_DIR, UNIT } from "./board-model.js";

const VALID = "#6fcf97";

export class BoardCanvas {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {{hover: (c: import("./board-model.js").MapCell|null, e: PointerEvent) => void,
   *   select: (c: import("./board-model.js").MapCell) => void}} host
   */
  constructor(canvas, host) {
    this.canvas = canvas;
    this.host = host;
    this.view = new Viewport();
    /** @type {import("./board-model.js").MapCell[]} */ this.cells = [];
    /** @type {Map<string, import("./board-model.js").MapCell>} */ this.index = new Map();
    this.filter = { conflictsOnly: false, unvalidatedOnly: false, terrain: "all", flag: "all" };
    /** @type {string|null} */ this.selected = null;
    /** @type {string|null} */ this.hovered = null;
    this.userMoved = false;
    this.bounds = [0, 0, 1, 1];
    this.#queued = false;
    this.#drag = null;
    this.#bind();
    new ResizeObserver(() => this.resize()).observe(canvas);
  }

  #queued; #drag;

  /** @param {import("./board-model.js").MapCell[]} cells @param {boolean} [refit] */
  setCells(cells, refit = false) {
    this.cells = cells;
    this.index = new Map(cells.map((c) => [c.key, c]));
    if (refit) {
      this.bounds = bounds(cells);
      this.userMoved = false;
      this.resize();
    } else this.render();
  }

  resize() {
    const r = this.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.max(1, Math.round(r.width * dpr));
    this.canvas.height = Math.max(1, Math.round(r.height * dpr));
    if (!this.userMoved) this.fit();
    else this.render();
  }

  fit() {
    const r = this.canvas.getBoundingClientRect();
    const [x0, y0, x1, y1] = this.bounds;
    const pad = UNIT;
    this.view.fit(x1 - x0 + 2 * pad, y1 - y0 + 2 * pad, r.width, r.height);
    this.view.x -= (x0 - pad) * this.view.scale;
    this.view.y -= (y0 - pad) * this.view.scale;
    this.userMoved = false;
    this.render();
  }

  /** Move the view so the cell is in the middle, zooming in to a readable size if it is small. @param {string} key */
  reveal(key) {
    const c = this.index.get(key);
    if (!c) return;
    const r = this.canvas.getBoundingClientRect();
    const [cx, cy] = project(c.u + 0.5, c.v + 0.5);
    this.view.scale = Math.max(this.view.scale, 0.7);
    this.view.x = r.width / 2 - cx * this.view.scale;
    this.view.y = r.height / 2 - cy * this.view.scale;
    this.userMoved = true;
    this.render();
  }

  render() {
    if (this.#queued) return;
    this.#queued = true;
    requestAnimationFrame(() => {
      this.#queued = false;
      this.#draw();
    });
  }

  #draw() {
    const ctx = this.canvas.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const { scale, x, y } = this.view;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * x, dpr * y);
    const px = 1 / scale;
    const size = UNIT * scale; // a cell's half-diagonal on screen
    for (const c of this.cells) {
      const on = passes(this.filter, c);
      ctx.globalAlpha = on ? 1 : 0.15;
      this.#path(ctx, c);
      this.#fill(ctx, c);
      drawFlags(ctx, corners(c.u, c.v), c, px);
      this.#path(ctx, c); // drawFlags leaves its own path current
      ctx.strokeStyle = c.conflicts.length && on ? DISAGREE : "#0009";
      ctx.lineWidth = (c.conflicts.length && on ? 2.5 : 1) * px;
      ctx.stroke();
      if (on) this.#marks(ctx, c, size, px);
    }
    ctx.globalAlpha = 1;
    for (const [key, colour, w] of /** @type {const} */ ([[this.selected, "#ffe14d", 4], [this.hovered, "#fff", 2.5]])) {
      const c = key && this.index.get(key);
      if (!c) continue;
      this.#path(ctx, c);
      ctx.strokeStyle = colour;
      ctx.lineWidth = w * px;
      ctx.stroke();
    }
  }

  #path(/** @type {CanvasRenderingContext2D} */ ctx, /** @type {import("./board-model.js").MapCell} */ c) {
    ctx.beginPath();
    corners(c.u, c.v).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
  }

  /** Terrain colour; a hill with a known slope is a ramp from dark (low) to light (high) along the slope. */
  #fill(/** @type {CanvasRenderingContext2D} */ ctx, /** @type {import("./board-model.js").MapCell} */ c) {
    const dir = c.slope ? SLOPE_DIR[c.slope] : undefined;
    if (c.terrain === "hill" && dir) {
      const [cx, cy] = project(c.u + 0.5, c.v + 0.5);
      const k = UNIT / Math.hypot(dir[0], dir[1]);
      const g = ctx.createLinearGradient(cx - dir[0] * k, cy - dir[1] * k, cx + dir[0] * k, cy + dir[1] * k);
      g.addColorStop(0, HILL_RAMP[0]);
      g.addColorStop(1, HILL_RAMP[1]);
      ctx.fillStyle = g;
    } else ctx.fillStyle = terrainColor(c.terrain) + (c.terrain === "unknown" ? "66" : "cc");
    ctx.fill();
  }

  /** Slope arrow, validated tick, conflict bang and, zoomed in, the coordinates. */
  #marks(ctx, /** @type {import("./board-model.js").MapCell} */ c, /** @type {number} */ size, /** @type {number} */ px) {
    const [cx, cy] = project(c.u + 0.5, c.v + 0.5);
    const dir = c.slope ? SLOPE_DIR[c.slope] : undefined;
    if (c.terrain === "hill" && dir && size > 10) {
      const k = (UNIT * 0.55) / Math.hypot(dir[0], dir[1]);
      arrow(ctx, cx - dir[0] * k * 0.6, cy - dir[1] * k * 0.6, cx + dir[0] * k, cy + dir[1] * k, px);
    } else if (c.terrain === "hill" && size > 14) text(ctx, "?", cx, cy, px, 13);
    if (c.validated && size > 8) {
      ctx.beginPath();
      ctx.arc(cx + UNIT * 0.55, cy - UNIT * 0.0, Math.max(3 * px, UNIT * 0.14), 0, 2 * Math.PI);
      ctx.fillStyle = VALID;
      ctx.fill();
      ctx.strokeStyle = "#000";
      ctx.lineWidth = px;
      ctx.stroke();
    }
    if (c.conflicts.length && size > 14) text(ctx, "!", cx - UNIT * 0.55, cy, px, 14, DISAGREE);
    if (size > 34) text(ctx, `${c.u},${c.v}`, cx, cy + UNIT * 0.62, px, 10);
  }

  /** @param {PointerEvent|WheelEvent} e @returns {[number, number]} */
  #point(e) {
    const r = this.canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  /** @param {number} px @param {number} py the cell under a canvas point */
  cellAt(px, py) {
    const [x, y] = this.view.toFrame(px, py);
    const [u, v] = cellAtPoint(x, y);
    return this.index.get(`${u},${v}`) ?? null;
  }

  #bind() {
    const cv = this.canvas;
    cv.addEventListener("contextmenu", (e) => e.preventDefault());
    cv.addEventListener("pointerdown", (e) => {
      cv.setPointerCapture(e.pointerId);
      const [px, py] = this.#point(e);
      this.#drag = { x: px, y: py, moved: false, button: e.button };
    });
    cv.addEventListener("pointermove", (e) => {
      const [px, py] = this.#point(e);
      const d = this.#drag;
      if (d) {
        if (Math.hypot(px - d.x, py - d.y) > 3) d.moved = true;
        if (d.moved) {
          this.view.pan(px - d.x, py - d.y);
          [d.x, d.y] = [px, py];
          this.userMoved = true;
          cv.classList.add("panning");
        }
      }
      const c = this.cellAt(px, py);
      this.hovered = c ? c.key : null;
      this.host.hover(c, e);
      this.render();
    });
    const up = (/** @type {PointerEvent} */ e) => {
      const d = this.#drag;
      this.#drag = null;
      cv.classList.remove("panning");
      if (d && !d.moved && d.button === 0 && e.type === "pointerup") {
        const c = this.cellAt(...this.#point(e));
        if (c) this.host.select(c);
      }
    };
    cv.addEventListener("pointerup", up);
    cv.addEventListener("pointercancel", up);
    cv.addEventListener("pointerleave", () => {
      this.hovered = null;
      this.host.hover(null, /** @type {any} */ (null));
      this.render();
    });
    cv.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const [px, py] = this.#point(e);
        this.view.zoomAt(px, py, e.deltaY < 0 ? 1.15 : 1 / 1.15);
        this.userMoved = true;
        this.render();
      },
      { passive: false },
    );
  }
}

function text(ctx, /** @type {string} */ s, x, y, /** @type {number} */ px, /** @type {number} */ pt, colour = "#fff") {
  ctx.font = `bold ${pt * px}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.strokeStyle = "#000";
  ctx.lineWidth = 3 * px;
  ctx.strokeText(s, x, y);
  ctx.fillStyle = colour;
  ctx.fillText(s, x, y);
}

function arrow(ctx, x0, y0, x1, y1, /** @type {number} */ px) {
  const a = Math.atan2(y1 - y0, x1 - x0);
  const hd = 9 * px * 2;
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.moveTo(x1, y1);
  ctx.lineTo(x1 - hd * Math.cos(a - 0.45), y1 - hd * Math.sin(a - 0.45));
  ctx.moveTo(x1, y1);
  ctx.lineTo(x1 - hd * Math.cos(a + 0.45), y1 - hd * Math.sin(a + 0.45));
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2.5 * px;
  ctx.stroke();
}
