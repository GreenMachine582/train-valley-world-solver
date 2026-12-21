// A stand-in for the studio API, used with `?mock=1` until studio-api merges. It serves the JSON in
// static/mock/ (real EXP-007 data, shaped like docs/studio-api.md) and keeps saved labels in memory.

const BASE = new URL("../mock/", import.meta.url);
const params = new URLSearchParams(location.search);

let savedHash = null;
let savedDocument = null;

/** @param {string} name */
async function fixture(name) {
  const r = await fetch(new URL(name, BASE));
  if (!r.ok) throw new Error(`mock fixture ${name}: ${r.status}`);
  return r.json();
}

/**
 * Answer an API call from the fixtures. Returns `{status, body}` like a fetch to the real API.
 * `?mock=1&conflict=1` makes every label save fail with 409, to see the conflict message.
 * @param {string} method @param {string} path @param {any} body
 */
export async function mockRequest(method, path, body) {
  const route = `${method} ${path.split("?")[0]}`;
  switch (route) {
    case "GET /api/defaults": {
      const d = await fixture("defaults.json");
      // The fixture adds `hill` (docs/cell-classes.md) so the slope selector can be tried; the real
      // label_classes come from the server.
      if (!d.label_classes.includes("hill")) d.label_classes.push("hill");
      return { status: 200, body: d };
    }
    case "GET /api/sessions":
      return { status: 200, body: await fixture("sessions.json") };
    case "GET /api/sessions/frames":
      return { status: 200, body: await fixture("session.json") };
    case "GET /api/frames/cells":
      return { status: 200, body: await fixture("cells.json") };
    case "POST /api/detect":
      return { status: 200, body: await fixture("detect.json") };
    case "GET /api/labels":
      return { status: 200, body: await fixture("labels.json") };
    case "GET /api/labels/file": {
      const r = await fixture("label.json");
      if (savedDocument) return { status: 200, body: { ...r, file_hash: savedHash, document: savedDocument } };
      savedHash = r.file_hash;
      return { status: 200, body: r };
    }
    case "PUT /api/labels/file": {
      if (params.has("conflict") || (savedHash && body.expected_hash !== savedHash)) {
        return { status: 409, body: { code: "conflict", detail: "expected_hash does not match the file on disk" } };
      }
      savedDocument = { ...body.document, review: "human-reviewed", date: new Date().toISOString().slice(0, 10) };
      savedHash = "sha256:mock" + Date.now().toString(16);
      return { status: 200, body: { path: body.path, file_hash: savedHash } };
    }
    case "GET /api/health":
      return { status: 200, body: { status: "ok", version: "mock", root: "(mock data)" } };
    default:
      return { status: 404, body: { code: "not-found", detail: `mock has no ${route}` } };
  }
}

/** URL of a frame image in mock mode (the real one is /api/frames/image?path=...). */
export const MOCK_IMAGE = new URL("frame.jpg", BASE).href;
