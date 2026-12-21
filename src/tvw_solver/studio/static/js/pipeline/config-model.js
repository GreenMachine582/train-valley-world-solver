// The pipeline inspector's config state: the three configs from GET /api/defaults, which fields differ
// from the default, and the slider range and step derived from a field's default value. No DOM here.

/** The config groups, in pipeline order: `key` is the key in `ConfigSet` and in `/api/defaults` `configs`. */
export const GROUPS = [
  { key: "grid", title: "Grid detection", stage: "grid", file: "grid-config.json", flag: "--config" },
  { key: "calibration", title: "Calibration", stage: "calibrate", file: "calibration-config.json", flag: "--calibration-config" },
  { key: "cells", title: "Cell classifier", stage: "cells", file: "cell-config.json", flag: "--cell-config" },
];

/** @param {unknown} a @param {unknown} b */
export function sameValue(a, b) {
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => x === b[i]);
  return a === b;
}

/** A tidy step for a slider whose range ends at `max`. @param {number} max */
function niceStep(max) {
  return Math.pow(10, Math.floor(Math.log10(max)) - 2);
}

/**
 * How to edit a field, from its default value `d`: an integer default gives an integer input, a number in
 * (0, 1] a slider over [0, 1], any other positive number a slider over [0, 3 d] (at least 10 for an
 * integer), zero a plain input (a seed, an off switch), a list one input per element.
 * @param {unknown} d
 * @returns {{kind: "int"|"float"|"list"|"other", min?: number, max?: number, step?: number, slider?: boolean}}
 */
export function specFor(d) {
  if (Array.isArray(d)) return { kind: "list", step: 0.1 };
  if (typeof d !== "number") return { kind: "other" };
  if (Number.isInteger(d)) {
    if (d <= 0) return { kind: "int", step: 1, slider: false };
    return { kind: "int", min: 0, max: Math.max(3 * d, 10), step: 1, slider: true };
  }
  if (d > 0 && d <= 1) return { kind: "float", min: 0, max: 1, step: 0.01, slider: true };
  if (d > 0) {
    const max = Math.ceil(3 * d);
    return { kind: "float", min: 0, max, step: niceStep(max), slider: true };
  }
  return { kind: "float", step: 0.1, slider: false };
}

/** Editable copies of the defaults, and the diff from them. */
export class ConfigState {
  /** @param {Record<string, Record<string, any>>} defaults the `configs` of GET /api/defaults */
  constructor(defaults) {
    this.defaults = defaults;
    this.values = JSON.parse(JSON.stringify(defaults));
  }

  /** @param {string} group @param {string} name @param {any} value */
  set(group, name, value) {
    this.values[group][name] = Array.isArray(value) ? [...value] : value;
  }

  /** @param {string} group @param {string} name */
  isChanged(group, name) {
    return !sameValue(this.values[group][name], this.defaults[group][name]);
  }

  /** @param {string} group @param {string} name */
  reset(group, name) {
    const d = this.defaults[group][name];
    this.values[group][name] = Array.isArray(d) ? [...d] : d;
  }

  resetAll() {
    this.values = JSON.parse(JSON.stringify(this.defaults));
  }

  /** The names of the changed fields of a group. @param {string} group */
  changed(group) {
    return Object.keys(this.defaults[group]).filter((n) => this.isChanged(group, n));
  }

  /** The `ConfigSet` to send: only the fields that differ, the server completes the rest. */
  overrides() {
    /** @type {Record<string, Record<string, any>>} */
    const out = {};
    for (const g of GROUPS) {
      out[g.key] = Object.fromEntries(this.changed(g.key).map((n) => [n, this.values[g.key][n]]));
    }
    return out;
  }

  /** A string that changes exactly when the overrides of a group do. @param {string} group */
  signature(group) {
    return JSON.stringify(this.overrides()[group]);
  }
}

/**
 * The `tvw-detect` commands that reproduce the three stages of a frame with the downloaded config files
 * (`GROUPS[i].file`, saved in the current folder). `cells` classifies a frame of a saved calibration
 * profile, so the grid and calibration configs matter to `grid` and `calibrate` only.
 * @param {{frame: string, profile: string, frames: string[], reference: string|null}} a
 */
export function reproduceCommands(a) {
  const flag = (/** @type {string} */ key) => {
    const g = GROUPS.find((x) => x.key === key);
    return g ? `${g.flag} ${g.file}` : "";
  };
  const ref = a.reference ? ` --reference ${a.reference}` : "";
  return [
    `tvw-detect grid ${a.frame} ${flag("grid")} --out out`,
    `tvw-detect calibrate ${a.frames.join(" ")}${ref} ${flag("grid")} ${flag("calibration")} --out out`,
    `tvw-detect cells ${a.frame} --calibration ${a.profile} ${flag("cells")} --out out`,
  ];
}
