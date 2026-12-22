// Client for the studio API (docs/studio-api.md). `?mock=1` swaps in mock.js.

import { MOCK_IMAGE, mockRequest } from "./mock.js";
import { labelsFromView, labelsToView } from "./tiles-compat.js";

export const MOCK = new URLSearchParams(location.search).has("mock");

/** An API error body (`ApiError`) with its HTTP status. */
export class ApiFailure extends Error {
  /** @param {number} status @param {{code?: string, detail?: string}} body */
  constructor(status, body) {
    super(body?.detail ?? `HTTP ${status}`);
    this.status = status;
    this.code = body?.code ?? "error";
  }
}

/**
 * @param {string} method @param {string} path @param {any} [body]
 * @returns {Promise<any>}
 */
async function call(method, path, body) {
  if (MOCK) {
    const r = await mockRequest(method, path, body);
    if (r.status >= 400) throw new ApiFailure(r.status, r.body);
    return r.body;
  }
  const r = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiFailure(r.status, data.detail && data.code ? data : { code: "error", detail: JSON.stringify(data) });
  return data;
}

const q = (/** @type {Record<string,string>} */ p) => "?" + new URLSearchParams(p).toString();

export const api = {
  health: () => call("GET", "/api/health"),
  defaults: () => call("GET", "/api/defaults"),
  sessions: () => call("GET", "/api/sessions"),
  session: (/** @type {string} */ profile) => call("GET", "/api/sessions/frames" + q({ profile })),
  /** @param {string} profile @param {string} frame_id @param {string} [board_map] draw with this map's geometry */
  frameCells: (profile, frame_id, board_map) =>
    call("GET", "/api/frames/cells" + q(board_map ? { profile, frame_id, board_map } : { profile, frame_id })),
  detect: (/** @type {string} */ profile, /** @type {string} */ frame_id) =>
    call("POST", "/api/detect", { profile, frame_id }),
  // The API speaks tiles (schema 2); the v1 label UI sees class cells (tiles-compat.js).
  readLabels: (/** @type {string} */ path) => call("GET", "/api/labels/file" + q({ path })).then(labelsToView),
  writeLabels: (/** @type {string} */ path, /** @type {any} */ document, /** @type {string|null} */ expected_hash) =>
    call("PUT", "/api/labels/file", { path, document: labelsFromView(path, document), expected_hash }),
  /** @param {string} path a frame PNG path */
  imageUrl: (path) => (MOCK ? MOCK_IMAGE : "/api/frames/image" + q({ path })),
};
