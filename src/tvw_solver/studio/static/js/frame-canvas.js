// The frame on a canvas: the image, the calibrated cell polygons, labels, detector marks, pan and zoom,
// and the pointer interaction (click or brush to paint, middle/right button or Space+drag to pan).

import { colorOf, DISAGREE, LATTICE, terrainColor } from "./colors.js";
import { cellAt } from "./cells-model.js";
import { passes } from "./filters.js";
import { overlay } from "./overlay-settings.js";
import { AXIS_LETTERS, disagreeAxes } from "./tile-compare.js";
import { drawFlags, fillTerrain, tracePath } from "./tile-draw.js";
import { Viewport } from "./viewport.js";

/** Slope -> index of the polygon edge it points at (corners are (u,v), (u+1,v), (u+1,v+1), (u,v+1)). */
const SLOPE_EDGE = { "u+": [1, 2], "u-": [3, 0], "v+": [2, 3], "v-": [0, 1] };

export class FrameCanvas {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {HTMLElement} tooltip
   * @param {{
   *   beginStroke: () => void, paintCell: (c: import("./cells-model.js").Cell) => void,
   *   endStroke: () => void, hover: (c: import("./cells-model.js").Cell|null) => string
   * }} host
   * @param {import("./label-state.js").LabelState} state
   */
  constructor(canvas, tooltip, host, state) {
    this.canvas = canvas;
    this.tooltip = tooltip;
    this.host = host;
    this.state = state;
    this.view = new Viewport();
    /** @type {HTMLImageElement|null} */ this.image = null;
    /** @type {import("./cells-model.js").Cell[]} */ this.cells = [];
    this.showDetector = true;
    this.filter = "all";
    this.lowBelow = 0.8;
    this.userMoved = false;
    this.#painting = false;
    this.#panning = false;
    this.#space = false;
    /** @type {import("./cells-model.js").Cell|null} */ this.hovered = null;
    /** @type {import("./cells-model.js").Cell|null} the cell a link points at: outlined, and centred by focusCell */ this.focus = null;
    this.#queued = false;
    this.#last = null;
    /** @type {((ctx: CanvasRenderingContext2D, px: number) => void)|null} extra drawing in frame pixels (geometry-tool.js) */ this.afterDraw = null;
    this.#bind();
    overlay.onChange(() => this.render());
    new ResizeObserver(() => this.resize()).observe(canvas);
  }

  #painting; #panning; #space; #queued; #last;

  setFrame(/** @type {HTMLImageElement|null} */ image, /** @type {import("./cells-model.js").Cell[]} */ cells) {
    this.image = image;
    this.cells = cells;
    this.hovered = null;
    this.focus = null;
    this.userMoved = false; // until the user pans or zooms, a resize refits the frame
    this.resize(true);
  }

  resize(refit = false) {
    const r = this.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.max(1, Math.round(r.width * dpr));
    this.canvas.height = Math.max(1, Math.round(r.height * dpr));
    if (this.image && (refit || !this.userMoved)) {
      this.view.fit(this.image.naturalWidth, this.image.naturalHeight, r.width, r.height);
      if (refit) this.userMoved = false;
    }
    this.render();
  }

  /** Redraw on the next animation frame. */
  render() {
    if (this.#queued) return;
    this.#queued = true;
    requestAnimationFrame(() => {
      this.#queued = false;
      this.#draw();
    });
  }

  /** Cell diagonal-ish size on screen, in CSS pixels. @param {import("./cells-model.js").Cell} c */
  #size(c) {
    return (Math.sqrt(((c.bbox[2] - c.bbox[0]) * (c.bbox[3] - c.bbox[1])) / 2)) * this.view.scale;
  }

  #draw() {
    const ctx = this.canvas.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const { scale, x, y } = this.view;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * x, dpr * y);
    if (!this.image) return;
    ctx.imageSmoothingEnabled = scale < 3;
    ctx.drawImage(this.image, 0, 0);
    if (!overlay.visible) return; // O is off, or the raw key is held: the picture alone
    const fill = overlay.mode === "fill";
    const alpha = overlay.opacity;
    const px = 1 / scale; // one CSS pixel in frame units
    for (const c of this.cells) {
      const tile = this.state.tiles.get(c.key);
      const axes = disagreeAxes(tile, c.det);
      const on = passes(this.filter, this.lowBelow, c, tile);
      const bad = axes.length > 0;
      ctx.globalAlpha = (on ? 1 : 0.18) * alpha;
      tracePath(ctx, c.polygon); // each cell is drawn from its own polygon
      if (tile && fill) fillTerrain(ctx, c.polygon, tile);
      if (tile) drawFlags(ctx, c.polygon, tile, px);
      tracePath(ctx, c.polygon);
      ctx.strokeStyle = bad && on ? DISAGREE : tile ? terrainColor(tile.terrain) : LATTICE;
      ctx.lineWidth = (bad && on ? 3 : tile ? 1.5 : 1) * px;
      ctx.stroke();
      if (on) this.#drawMarks(ctx, c, tile, axes, px, alpha);
    }
    ctx.globalAlpha = alpha;
    for (const [c, colour, w] of /** @type {const} */ ([[this.focus, "#ffe14d", 4], [this.hovered, "#fff", 2.5]])) {
      if (!c) continue;
      ctx.beginPath();
      c.polygon.forEach(([qx, qy], i) => (i ? ctx.lineTo(qx, qy) : ctx.moveTo(qx, qy)));
      ctx.closePath();
      ctx.strokeStyle = colour;
      ctx.lineWidth = w * px;
      ctx.stroke();
    }
    this.afterDraw?.(ctx, px);
  }

  /** Detector dot and text, and the hill slope arrow. */
  #drawMarks(ctx, /** @type {import("./cells-model.js").Cell} */ c, /** @type {import("./tile-draw.js").Tile|undefined} */ tile, /** @type {string[]} */ axes, px, /** @type {number} */ alpha) {
    const cx = c.polygon.reduce((s, p) => s + p[0], 0) / 4;
    const cy = c.polygon.reduce((s, p) => s + p[1], 0) / 4;
    const size = this.#size(c);
    if (tile?.terrain === "hill") {
      const edge = SLOPE_EDGE[/** @type {keyof typeof SLOPE_EDGE} */ (tile.slope ?? "")];
      if (edge) {
        const mx = (c.polygon[edge[0]][0] + c.polygon[edge[1]][0]) / 2;
        const my = (c.polygon[edge[0]][1] + c.polygon[edge[1]][1]) / 2;
        arrow(ctx, cx, cy, cx + (mx - cx) * 0.8, cy + (my - cy) * 0.8, px);
      }
    }
    if (!this.showDetector || !c.det || size < 8) return;
    ctx.beginPath();
    ctx.arc(cx, cy, Math.max(2.5 * px, (size / 7) * px), 0, 2 * Math.PI);
    ctx.fillStyle = c.det.label === "unknown" ? "#0008" : colorOf(c.det.label);
    ctx.globalAlpha = alpha * (0.35 + 0.65 * c.det.confidence);
    ctx.fill();
    ctx.strokeStyle = c.det.label === "unknown" ? "#fff" : "#000";
    ctx.lineWidth = px;
    ctx.stroke();
    ctx.globalAlpha = alpha;
    if (size >= 34) {
      ctx.font = `${11 * px}px system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.fillStyle = "#fff";
      ctx.strokeStyle = "#000";
      ctx.lineWidth = 3 * px;
      const text = c.det.confidence.toFixed(2);
      ctx.strokeText(text, cx, cy + 16 * px);
      ctx.fillText(text, cx, cy + 16 * px);
      if (axes.length) {
        // The axes the label and the detector disagree on, one letter each (T terrain, L locked, B blocked, I ignore).
        const letters = axes.map((a) => AXIS_LETTERS[/** @type {keyof typeof AXIS_LETTERS} */ (a)]).join(" ");
        ctx.fillStyle = DISAGREE;
        ctx.strokeText(letters, cx, cy - 10 * px);
        ctx.fillText(letters, cx, cy - 10 * px);
      }
    }
  }

  /** @param {PointerEvent|WheelEvent} e @returns {[number, number]} */
  #canvasPoint(e) {
    const r = this.canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  /** Paint every cell on the segment from the last pointer position to this one. */
  #paintTo(/** @type {number} */ px, /** @type {number} */ py) {
    const [lx, ly] = this.#last ?? [px, py];
    const steps = Math.max(1, Math.ceil(Math.hypot(px - lx, py - ly) / 4));
    for (let i = 1; i <= steps; i++) {
      const [fx, fy] = this.view.toFrame(lx + ((px - lx) * i) / steps, ly + ((py - ly) * i) / steps);
      const c = cellAt(this.cells, fx, fy);
      if (c) this.host.paintCell(c);
    }
    this.#last = [px, py];
  }

  #bind() {
    const cv = this.canvas;
    cv.addEventListener("contextmenu", (e) => e.preventDefault());
    cv.addEventListener("pointerdown", (e) => {
      cv.setPointerCapture(e.pointerId);
      const [px, py] = this.#canvasPoint(e);
      this.#last = [px, py];
      if (e.button === 0 && !this.#space) {
        this.#painting = true;
        this.host.beginStroke();
        this.#paintTo(px, py);
      } else {
        this.#panning = true;
        cv.classList.add("panning");
      }
    });
    cv.addEventListener("pointermove", (e) => {
      const [px, py] = this.#canvasPoint(e);
      if (this.#panning && this.#last) {
        this.view.pan(px - this.#last[0], py - this.#last[1]);
        this.userMoved = true;
        this.#last = [px, py];
      } else if (this.#painting) {
        this.#paintTo(px, py);
      }
      const [fx, fy] = this.view.toFrame(px, py);
      const c = cellAt(this.cells, fx, fy);
      if (c !== this.hovered) this.hovered = c;
      const text = this.host.hover(c);
      this.tooltip.style.display = text ? "block" : "none";
      this.tooltip.textContent = text;
      this.tooltip.style.left = `${e.clientX + 14}px`;
      this.tooltip.style.top = `${e.clientY + 14}px`;
      this.render();
    });
    const up = () => {
      if (this.#painting) this.host.endStroke();
      this.#painting = false;
      this.#panning = false;
      this.#last = null;
      cv.classList.remove("panning");
    };
    cv.addEventListener("pointerup", up);
    cv.addEventListener("pointercancel", up);
    cv.addEventListener("pointerleave", () => {
      this.hovered = null;
      this.tooltip.style.display = "none";
      this.render();
    });
    cv.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const [px, py] = this.#canvasPoint(e);
        this.view.zoomAt(px, py, e.deltaY < 0 ? 1.15 : 1 / 1.15);
        this.userMoved = true;
        this.render();
      },
      { passive: false },
    );
    window.addEventListener("keydown", (e) => {
      if (e.code === "Space" && !isTyping(e)) {
        this.#space = true;
        e.preventDefault();
      }
    });
    window.addEventListener("keyup", (e) => {
      if (e.code === "Space") this.#space = false;
    });
  }

  /** Outline the cell (u, v) and centre it at a readable zoom, if the frame has it. @param {number} u @param {number} v */
  focusCell(u, v) {
    const c = this.cells.find((q) => q.u === u && q.v === v) ?? null;
    this.focus = c;
    if (c) {
      const r = this.canvas.getBoundingClientRect();
      const cx = (c.bbox[0] + c.bbox[2]) / 2;
      const cy = (c.bbox[1] + c.bbox[3]) / 2;
      this.view.scale = Math.max(this.view.scale, Math.min(r.width, r.height) / 6 / Math.max(c.bbox[2] - c.bbox[0], c.bbox[3] - c.bbox[1]));
      this.view.x = r.width / 2 - cx * this.view.scale;
      this.view.y = r.height / 2 - cy * this.view.scale;
      this.userMoved = true;
    }
    this.render();
  }

  fitToWindow() {
    if (!this.image) return;
    const r = this.canvas.getBoundingClientRect();
    this.view.fit(this.image.naturalWidth, this.image.naturalHeight, r.width, r.height);
    this.userMoved = false;
    this.render();
  }
}

/** @param {KeyboardEvent} e */
export function isTyping(e) {
  const t = /** @type {HTMLElement} */ (e.target);
  return t instanceof HTMLInputElement || t instanceof HTMLSelectElement || t instanceof HTMLTextAreaElement;
}

function arrow(ctx, x0, y0, x1, y1, /** @type {number} */ px) {
  const a = Math.atan2(y1 - y0, x1 - x0);
  const h = 8 * px;
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.moveTo(x1, y1);
  ctx.lineTo(x1 - h * Math.cos(a - 0.45), y1 - h * Math.sin(a - 0.45));
  ctx.moveTo(x1, y1);
  ctx.lineTo(x1 - h * Math.cos(a + 0.45), y1 - h * Math.sin(a + 0.45));
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2.5 * px;
  ctx.stroke();
}
