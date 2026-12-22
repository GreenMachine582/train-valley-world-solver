// The board view's calls to the studio API (docs/studio-api.md, "Board map"). Real API only: the mock
// fixtures (`?mock=1`) have no board map.

import { ApiFailure } from "../api.js";
import { cellViewToClasses, editToApi } from "../tiles-compat.js";

/**
 * @param {string} method @param {string} path @param {any} [body]
 * @returns {Promise<any>}
 */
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

const q = (/** @type {Record<string, string|string[]>} */ p) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) for (const x of Array.isArray(v) ? v : [v]) s.append(k, x);
  return "?" + s.toString();
};

export const boardApi = {
  /** @param {string} path a saved map */
  read: (path) => call("GET", "/api/board-map" + q({ path })),
  /** @param {string} profile @param {string[]} label_files @param {string|null} base an existing map to keep the human work of */
  build: (profile, label_files, base) => call("POST", "/api/board-map/build", { profile, label_files, detect: true, base }),
  /** @param {any} document @param {any[]} edits */
  edit: (document, edits) => call("POST", "/api/board-map/edit", { document, edits: edits.map(editToApi) }),
  /** @param {string} path @param {any} document @param {string|null} expected_hash */
  write: (path, document, expected_hash) => call("PUT", "/api/board-map", { path, document, expected_hash }),
  /** @param {string} profile @param {number} u @param {number} v @param {string[]} label_files @param {string|null} [board_map] a saved map to draw the cell with */
  cell: (profile, u, v, label_files, board_map) => call("GET", "/api/board-map/cell" + q({ profile, u: String(u), v: String(v), label_files, ...(board_map ? { board_map } : {}) })).then(cellViewToClasses),
};
