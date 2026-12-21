// The pipeline endpoints (docs/studio-api.md, "Pipeline inspector"). The inspector needs the real server:
// the stages run the CV code, so there is no mock for them.

import { ApiFailure } from "../api.js";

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
  if (!r.ok) {
    const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail ?? data);
    throw new ApiFailure(r.status, { code: data.code ?? "error", detail });
  }
  return data;
}

/** Runs `fn` and returns its result with the wall time in milliseconds. @template T @param {() => Promise<T>} fn */
async function timed(fn) {
  const t0 = performance.now();
  const value = await fn();
  return { value, ms: performance.now() - t0 };
}

export const pipelineApi = {
  defaults: () => call("GET", "/api/defaults"),
  sessions: () => call("GET", "/api/sessions"),
  session: (/** @type {string} */ profile) => call("GET", "/api/sessions/frames?" + new URLSearchParams({ profile })),
  grid: (/** @type {string} */ image, /** @type {any} */ configs) => timed(() => call("POST", "/api/pipeline/grid", { image, configs })),
  calibrate: (/** @type {string[]} */ frames, /** @type {string|null} */ reference, /** @type {any} */ configs) =>
    timed(() => call("POST", "/api/pipeline/calibrate", { frames, reference, configs })),
  cells: (/** @type {string} */ profile, /** @type {string} */ frame_id, /** @type {any} */ configs) =>
    timed(() => call("POST", "/api/pipeline/cells", { profile, frame_id, configs })),
  exportConfig: (/** @type {any} */ configs) => call("POST", "/api/pipeline/export-config", { configs }),
};
