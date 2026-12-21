// Key of a board cell and the order its label files list cells in.

/** @param {number} u @param {number} v */
export const cellKey = (u, v) => `${u},${v}`;

/** @param {string} key @returns {[number, number]} */
export function parseKey(key) {
  const [u, v] = key.split(",").map(Number);
  return [u, v];
}
