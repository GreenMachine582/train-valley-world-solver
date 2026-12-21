// Pan and zoom: maps frame pixels to canvas pixels (screen = frame * scale + offset).

export class Viewport {
  constructor() {
    this.scale = 1;
    this.x = 0;
    this.y = 0;
  }

  /** Fit a w x h frame in a canvas of cw x ch CSS pixels. */
  fit(w, h, cw, ch) {
    this.scale = Math.min(cw / w, ch / h);
    this.x = (cw - w * this.scale) / 2;
    this.y = (ch - h * this.scale) / 2;
  }

  /** Zoom by `factor` keeping the canvas point (px, py) fixed. */
  zoomAt(px, py, factor) {
    const s = Math.min(Math.max(this.scale * factor, 0.05), 40);
    const k = s / this.scale;
    this.x = px - (px - this.x) * k;
    this.y = py - (py - this.y) * k;
    this.scale = s;
  }

  pan(dx, dy) {
    this.x += dx;
    this.y += dy;
  }

  /** @returns {[number, number]} the frame point under canvas point (px, py) */
  toFrame(px, py) {
    return [(px - this.x) / this.scale, (py - this.y) / this.scale];
  }
}
