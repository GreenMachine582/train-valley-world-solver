// The two calls the eval view makes beyond api.js (kept here so the shared client stays untouched).

/** @param {string} method @param {string} path @param {any} [body] */
async function call(method, path, body) {
  const r = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${r.status}: ${JSON.stringify(data)}`);
  return data;
}

export const evalApi = {
  /** @returns {Promise<{files: {path: string, frame_id: string, split: string, review: string, cell_count: number}[]}>} */
  labels: () => call("GET", "/api/labels"),
  /** @param {string} path */
  labelFile: (path) => call("GET", "/api/labels/file?" + new URLSearchParams({ path })),
  /** @param {{label_files: string[], split: string|null, model: string|null, configs: {cells: object}}} req */
  evaluate: (req) => call("POST", "/api/eval", req),
  /** A small crop of one cell. @param {string} profile @param {string} frameId @param {number} u @param {number} v */
  cropUrl: (profile, frameId, u, v) =>
    "/api/frames/crop?" + new URLSearchParams({ profile, frame_id: frameId, u: String(u), v: String(v), size: "96" }),
};
