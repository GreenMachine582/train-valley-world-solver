// Entry point: the top-level nav, hash routing, and the API status chip.

import { api, MOCK } from "./api.js";
import { h } from "./dom.js";
import { mountEvalView } from "./eval/eval-view.js";
import { mountLabelView } from "./label-view.js";
import { mountBoardView } from "./board/board-view.js";
import { mountPipelineView } from "./pipeline/pipeline-view.js";

/** @type {Record<string, {title: string, note?: string, mount?: (root: HTMLElement) => Promise<void>}>} */
const VIEWS = {
  label: { title: "Label", mount: mountLabelView },
  board: { title: "Board", mount: mountBoardView },
  pipeline: { title: "Pipeline", mount: mountPipelineView },
  eval: { title: "Eval", mount: mountEvalView },
};

const view = /** @type {HTMLElement} */ (document.getElementById("view"));
const nav = /** @type {HTMLElement} */ (document.getElementById("nav"));

function route() {
  const name = location.hash.replace(/^#\/?/, "").split("?")[0] || "label"; // "#/label?profile=..." carries params
  const current = name in VIEWS ? name : "label";
  const suffix = MOCK ? "?mock=1" : "";
  nav.replaceChildren(
    ...Object.entries(VIEWS).map(([id, v]) =>
      h("a", { href: `${suffix}#/${id}`, class: id === current ? "current" : "" }, [v.title]),
    ),
  );
  const v = VIEWS[current];
  // A fresh container per navigation: a left view's container is detached, which silences its key handlers.
  const container = h("div", { style: "flex:1;display:flex;min-width:0" });
  view.replaceChildren(container);
  if (v.mount) v.mount(container);
  else container.append(h("p", { class: "placeholder" }, [v.note ?? ""]));
}

window.addEventListener("hashchange", route);
route();

const status = /** @type {HTMLElement} */ (document.getElementById("status"));
api
  .health()
  .then((hh) => (status.textContent = `${MOCK ? "mock data" : "API " + hh.status} (version ${hh.version}, root ${hh.root})`))
  .catch((e) => (status.textContent = `API unreachable: ${e}`));
