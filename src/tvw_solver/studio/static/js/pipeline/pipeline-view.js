// The Pipeline view: pick a frame, see each stage's output, change a setting and watch the stages re-run.

import { MOCK } from "../api.js";
import { h } from "../dom.js";
import { ConfigState, GROUPS, reproduceCommands } from "./config-model.js";
import { pipelineApi } from "./pipeline-api.js";
import { buildSettingsPanel } from "./settings-panel.js";
import { fmt, renderCalibration, renderCellDetail, renderFeatures, renderGrid, renderPatches, renderScores } from "./stage-views.js";

const DEBOUNCE_MS = 400;

/** The tabs; `stage` is the API call whose result a tab shows. */
const TABS = [
  { id: "grid", title: "Grid detection", stage: "grid" },
  { id: "calibration", title: "Calibration", stage: "calibrate" },
  { id: "patches", title: "Cell patches", stage: "cells" },
  { id: "features", title: "Features", stage: "cells" },
  { id: "scores", title: "Scores and decision", stage: "cells" },
];

/** The stages to re-run when a field of `group` changes: that stage and the ones after it that use it. The
 * cells stage reads the saved calibration profile, so grid and calibration settings do not reach it. */
const RERUN = { grid: ["grid", "calibrate"], calibration: ["calibrate"], cells: ["cells"] };

/** @param {HTMLElement} root */
export async function mountPipelineView(root) {
  if (!document.getElementById("pipeline-css")) {
    document.head.append(h("link", { id: "pipeline-css", rel: "stylesheet", href: "css/pipeline.css" }));
  }
  const page = h("div", { class: "pipeline-view" });
  root.append(page);
  if (MOCK) {
    page.append(h("p", { class: "placeholder" }, ["The pipeline inspector runs the real stages, so it needs the API: open the studio without ?mock=1."]));
    return;
  }
  try {
    const [defaults, sessions] = await Promise.all([pipelineApi.defaults(), pipelineApi.sessions()]);
    new Inspector(page, defaults, sessions).start();
  } catch (e) {
    page.append(h("div", { class: "banner" }, [`Could not load the studio data: ${e}`]));
  }
}

class Inspector {
  /** @param {HTMLElement} page @param {any} defaults @param {any[]} sessions */
  constructor(page, defaults, sessions) {
    this.page = page;
    this.sessions = sessions;
    this.classes = defaults.classes;
    this.state = new ConfigState(defaults.configs);
    /** @type {any} */ this.session = null;
    /** @type {string|null} */ this.frameId = null;
    this.allFrames = false;
    this.tab = "grid";
    /** @type {{u:number,v:number}|null} */ this.selected = null;
    /** @type {Record<string, {sort: {key: string, dir: 1|-1}}>} */
    this.tables = { features: { sort: { key: "u", dir: 1 } }, scores: { sort: { key: "u", dir: 1 } } };
    /** @type {Record<string, {status: string, result?: any, ms?: number, error?: string}>} */
    this.stages = { grid: { status: "idle" }, calibrate: { status: "idle" }, cells: { status: "idle" } };
    /** @type {Record<string, number>} */ this.tokens = { grid: 0, calibrate: 0, cells: 0 };
    /** @type {Set<string>} */ this.pending = new Set();
    /** @type {any} */ this.timer = null;
    /** @type {{files: Record<string, any>, commands: string[]}|null} */ this.exported = null;
    this.exportError = "";
    this.buildLayout();
  }

  buildLayout() {
    this.settings = buildSettingsPanel(this.state, (g) => this.onSetting(g));
    this.sessionSelect = /** @type {HTMLSelectElement} */ (h("select", {}, this.sessions.map((s) => h("option", { value: s.profile }, [`${s.profile} (${s.frame_count} frames)`]))));
    this.sessionSelect.addEventListener("change", () => this.loadSession(this.sessionSelect.value));
    this.frameList = h("ul", { class: "frame-list" });
    this.allBox = /** @type {HTMLInputElement} */ (h("input", { type: "checkbox" }));
    this.allBox.addEventListener("change", () => {
      this.allFrames = this.allBox.checked;
      this.rerun(["calibrate"]);
    });
    this.exportBox = h("div", { class: "export-box" });
    const exportBtn = h("button", {}, ["Export config"]);
    exportBtn.addEventListener("click", () => this.exportConfig());

    const side = h("aside", { class: "sidebar pipe-side" }, [
      h("div", {}, [h("h3", {}, ["Session"]), this.sessionSelect]),
      h("div", {}, [h("h3", {}, ["Frame"]), this.frameList]),
      h("label", { class: "row" }, [this.allBox, "Calibrate every frame of the session (slower)"]),
      this.settings.el,
      h("div", {}, [h("h3", {}, ["Export"]), exportBtn, this.exportBox]),
    ]);
    this.tabBar = h("div", { class: "tabs" });
    this.content = h("div", { class: "tab-content" });
    this.detail = h("aside", { class: "detail-pane" });
    const main = h("section", { class: "pipe-main" }, [this.tabBar, h("div", { class: "tab-row" }, [this.content, this.detail])]);
    this.page.append(side, main);
  }

  async start() {
    if (!this.sessions.length) {
      this.content.append(h("p", { class: "placeholder" }, ["No calibration profile found under the studio root."]));
      return;
    }
    await this.loadSession(this.sessions[0].profile);
  }

  /** @param {string} profile */
  async loadSession(profile) {
    this.session = await pipelineApi.session(profile);
    this.frameList.replaceChildren();
    const usable = this.session.frames.filter((/** @type {any} */ f) => f.path);
    for (const f of usable) {
      const li = h("li", { "data-id": f.frame_id }, [f.frame_id, h("span", { class: "dim" }, [f.frame_id === this.session.reference ? "reference" : ""])]);
      li.addEventListener("click", () => this.selectFrame(f.frame_id));
      this.frameList.append(li);
    }
    const first = usable.find((/** @type {any} */ f) => f.frame_id !== this.session.reference) ?? usable[0];
    if (first) this.selectFrame(first.frame_id);
  }

  /** @param {string} id */
  selectFrame(id) {
    this.frameId = id;
    this.selected = null;
    for (const li of this.frameList.children) li.classList.toggle("current", li.getAttribute("data-id") === id);
    this.rerun(["grid", "calibrate", "cells"]);
  }

  get frame() {
    return this.session?.frames.find((/** @type {any} */ f) => f.frame_id === this.frameId);
  }

  /** @param {string} group */
  onSetting(group) {
    for (const s of RERUN[/** @type {keyof typeof RERUN} */ (group)]) this.pending.add(s);
    this.exported = null;
    this.renderExport();
    this.renderTabs();
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      const stages = [...this.pending];
      this.pending.clear();
      this.rerun(stages);
    }, DEBOUNCE_MS);
  }

  /** Runs the given stages in pipeline order; an older run of a stage is ignored once a newer one starts. @param {string[]} stages */
  rerun(stages) {
    if (!this.frame) return;
    const frame = this.frame;
    const configs = this.state.overrides();
    for (const name of ["grid", "calibrate", "cells"].filter((s) => stages.includes(s))) {
      const token = ++this.tokens[name];
      this.stages[name] = { status: "running" };
      this.run(name, frame, configs).then(
        (r) => token === this.tokens[name] && this.finish(name, { status: "ok", result: r.value, ms: r.ms }),
        (e) => token === this.tokens[name] && this.finish(name, { status: "error", error: String(e.message ?? e) }),
      );
    }
    this.renderTabs();
    this.renderContent();
  }

  /** @param {string} name @param {any} frame @param {any} configs */
  run(name, frame, configs) {
    if (name === "grid") return pipelineApi.grid(frame.path, { grid: configs.grid });
    if (name === "calibrate") return pipelineApi.calibrate(this.calibrationFrames(frame), this.referencePath(), { grid: configs.grid, calibration: configs.calibration });
    return pipelineApi.cells(this.session.profile, frame.frame_id, { cells: configs.cells });
  }

  referencePath() {
    return this.session.frames.find((/** @type {any} */ f) => f.frame_id === this.session.reference)?.path ?? null;
  }

  /** @param {any} frame */
  calibrationFrames(frame) {
    const paths = this.allFrames ? this.session.frames.map((/** @type {any} */ f) => f.path) : [this.referencePath(), frame.path];
    return [...new Set(paths.filter(Boolean))];
  }

  /** @param {string} name @param {any} outcome */
  finish(name, outcome) {
    this.stages[name] = outcome;
    this.renderTabs();
    this.renderContent();
  }

  renderTabs() {
    this.tabBar.replaceChildren(...TABS.map((t) => {
      const s = this.stages[t.stage];
      const note = s.status === "running" ? "running..." : s.status === "error" ? "error" : s.ms !== undefined ? `${fmt(s.ms / 1000, 2)} s` : "";
      const b = h("button", { class: "tab" + (t.id === this.tab ? " active" : "") + (s.status === "error" ? " err" : "") }, [t.title, h("span", { class: "dim" }, [note])]);
      b.addEventListener("click", () => {
        this.tab = t.id;
        this.renderTabs();
        this.renderContent();
      });
      return b;
    }));
  }

  /** @param {string} key */
  onSort(key) {
    const t = this.tables[this.tab].sort;
    if (t.key === key) t.dir = /** @type {1|-1} */ (-t.dir);
    else this.tables[this.tab].sort = { key, dir: 1 };
    this.renderContent();
  }

  /** @param {any} cell */
  onSelect(cell) {
    this.selected = { u: cell.u, v: cell.v };
    this.renderContent();
  }

  renderContent() {
    const tab = TABS.find((t) => t.id === this.tab) ?? TABS[0];
    const s = this.stages[tab.stage];
    const changed = GROUPS.flatMap((g) => this.state.changed(g.key).map((n) => `${g.key}.${n}`));
    const note = h("p", { class: "dim diff" }, [changed.length ? `Changed from default: ${changed.join(", ")}` : "All settings are the defaults."]);
    let body;
    if (s.status === "error") body = h("div", { class: "banner" }, [`${tab.title}: ${s.error}`]);
    else if (s.status !== "ok") body = h("p", { class: "placeholder" }, [s.status === "running" ? "Running..." : "Pick a frame."]);
    else if (tab.id === "grid") body = renderGrid(s.result);
    else if (tab.id === "calibration") body = renderCalibration(s.result, this.frameId ?? "");
    else {
      const res = s.result;
      const select = (/** @type {any} */ c) => this.onSelect(c);
      if (tab.id === "patches") body = h("div", { class: "stage-body" }, [renderPatches(res.cells, this.selected, select)]);
      else {
        const table = this.tables[tab.id];
        const ctx = { sort: table.sort, selected: this.selected, onSelect: select, onSort: (/** @type {string} */ k) => this.onSort(k) };
        body = tab.id === "features" ? renderFeatures(res, ctx) : renderScores(res, ctx);
      }
    }
    this.content.replaceChildren(note, body);
    const cellsOk = this.stages.cells.status === "ok" && ["patches", "features", "scores"].includes(tab.id);
    if (cellsOk) {
      const sel = this.selected;
      const cell = sel ? this.stages.cells.result.cells.find((/** @type {any} */ c) => c.u === sel.u && c.v === sel.v) : null;
      this.detail.replaceChildren(renderCellDetail(cell ?? null, this.stages.cells.result.classes));
      this.detail.style.display = "";
    } else this.detail.style.display = "none";
  }

  async exportConfig() {
    this.exportError = "";
    try {
      const out = await pipelineApi.exportConfig(this.state.overrides());
      const files = Object.fromEntries(GROUPS.map((g) => [g.key, out[g.key]]));
      const frame = this.frame;
      const commands = reproduceCommands({
        frame: frame?.path ?? "<frame.png>",
        profile: this.session?.profile ?? "<profile.json>",
        frames: frame ? this.calibrationFrames(frame) : [],
        reference: this.referencePath(),
      });
      this.exported = { files, commands };
    } catch (e) {
      this.exported = null;
      this.exportError = String(/** @type {any} */ (e).message ?? e);
    }
    this.renderExport();
  }

  renderExport() {
    this.exportBox.replaceChildren();
    if (this.exportError) this.exportBox.append(h("div", { class: "banner" }, [this.exportError]));
    if (!this.exported) return;
    const { files, commands } = this.exported;
    const links = GROUPS.map((g) => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(files[g.key], null, 2) + "\n"], { type: "application/json" }));
      return h("a", { href: url, download: g.file }, [g.file]);
    });
    this.exportBox.append(
      h("p", { class: "dim" }, ["Download the files into one folder, then run (each loads with the flag shown):"]),
      h("div", { class: "row" }, links),
      h("pre", { class: "cmd" }, [commands.join("\n")]),
    );
  }
}
