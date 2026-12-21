// Pure helpers for the eval view: the overall rates, the matrix colour scale, row-normalising, deltas.
// The overall rates follow `Evaluation` in perception/cell_labels.py (known classes only; unknown is a miss).

const UNKNOWN = "unknown";

/**
 * Accuracy, wrong rate and unknown rate over the cells of a detector class, as `tvw-detect cells-eval`
 * reports them. `hill` and `other` rows are left out: the detector has no such class.
 * @param {{classes: string[], predicted_labels: string[], confusion: number[][], unknown_rate: number, cell_count: number}} res
 */
export function overall(res) {
  const known = res.predicted_labels.filter((p) => p !== UNKNOWN);
  let n = 0;
  let right = 0;
  let wrong = 0;
  res.classes.forEach((truth, i) => {
    if (!known.includes(truth)) return;
    res.predicted_labels.forEach((p, j) => {
      const c = res.confusion[i][j];
      n += c;
      if (p === truth) right += c;
      else if (p !== UNKNOWN) wrong += c;
    });
  });
  return {
    cells: res.cell_count,
    accuracy: n ? right / n : null,
    wrong: n ? wrong / n : null,
    unknown: res.cell_count ? res.unknown_rate : null,
  };
}

/** @param {number[][]} m @returns {number[][]} each row divided by its sum (empty rows stay 0) */
export function rowNormalise(m) {
  return m.map((row) => {
    const s = row.reduce((a, b) => a + b, 0);
    return row.map((x) => (s ? x / s : 0));
  });
}

/** Sequential scale, light to dark blue. @param {number} t 0..1 @returns {{bg: string, fg: string}} */
export function scale(t) {
  const x = Math.min(Math.max(t, 0), 1);
  const lerp = (/** @type {number} */ a, /** @type {number} */ b) => Math.round(a + (b - a) * x);
  return { bg: `rgb(${lerp(244, 8)},${lerp(248, 69)},${lerp(252, 148)})`, fg: x > 0.5 ? "#fff" : "#111" };
}

/** @param {number|null|undefined} x @param {boolean} [pct] */
export function fmt(x, pct = true) {
  if (x === null || x === undefined) return "n/a";
  return pct ? `${(x * 100).toFixed(1)}%` : x.toFixed(3);
}

/** @param {number|null|undefined} a @param {number|null|undefined} b */
export function delta(a, b) {
  if (a === null || a === undefined || b === null || b === undefined) return null;
  return b - a;
}

/** @param {number|null} d a delta in 0..1 @returns {string} */
export function fmtDelta(d) {
  if (d === null) return "n/a";
  const p = d * 100;
  return `${p > 0 ? "+" : ""}${p.toFixed(1)} pts`;
}
