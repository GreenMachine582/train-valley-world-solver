// The settings panel: one collapsible group per config, a row per field generated from the defaults.

import { h } from "../dom.js";
import { GROUPS, specFor } from "./config-model.js";

/** @param {string} name */
const pretty = (name) => name.replace(/_/g, " ");

/**
 * @param {import("./config-model.js").ConfigState} state
 * @param {(group: string) => void} onChange called after a field of `group` changed (the caller debounces)
 * @returns {{el: HTMLElement, refresh: () => void}}
 */
export function buildSettingsPanel(state, onChange) {
  /** @type {(() => void)[]} */
  const syncers = [];
  /** @type {Record<string, HTMLElement>} */
  const counts = {};

  const root = h("div", { class: "settings" });
  const resetAll = h("button", { title: "Back to every default" }, ["Reset all"]);
  resetAll.addEventListener("click", () => {
    const touched = GROUPS.filter((g) => state.changed(g.key).length);
    state.resetAll();
    refresh();
    for (const g of touched) onChange(g.key);
  });
  root.append(h("div", { class: "row settings-head" }, [h("h3", {}, ["Settings"]), resetAll]));

  for (const g of GROUPS) {
    const defaults = state.defaults[g.key] ?? {};
    const count = h("span", { class: "dim" });
    counts[g.key] = count;
    const body = h("div", { class: "fields" });
    for (const name of Object.keys(defaults)) body.append(fieldRow(state, g.key, name, onChange, syncers));
    const open = g.key === "cells";
    const details = h("details", open ? { open: "" } : {}, [h("summary", {}, [g.title + " ", count]), body]);
    root.append(details);
  }

  function refresh() {
    for (const s of syncers) s();
    for (const g of GROUPS) {
      const n = state.changed(g.key).length;
      counts[g.key].textContent = n ? `(${n} changed)` : "";
      counts[g.key].className = n ? "changed-count" : "dim";
    }
  }
  refresh();
  return { el: root, refresh: () => refresh() };
}

/**
 * @param {import("./config-model.js").ConfigState} state @param {string} group @param {string} name
 * @param {(group: string) => void} onChange @param {(() => void)[]} syncers
 */
function fieldRow(state, group, name, onChange, syncers) {
  const def = state.defaults[group][name];
  const spec = specFor(def);
  const label = h("label", { title: `${name} (default ${JSON.stringify(def)})` }, [pretty(name)]);
  const reset = h("button", { class: "reset", title: `Reset ${name} to ${JSON.stringify(def)}` }, ["↺"]);
  const row = h("div", { class: "field" + (spec.kind === "list" ? " list" : "") });
  /** @type {(() => void)} */
  let sync = () => {};

  /** @param {any} v */
  const commit = (v) => {
    state.set(group, name, v);
    mark();
    onChange(group);
  };
  const mark = () => {
    const changed = state.isChanged(group, name);
    row.classList.toggle("changed", changed);
    reset.style.visibility = changed ? "visible" : "hidden";
  };
  reset.addEventListener("click", () => {
    state.reset(group, name);
    sync();
    mark();
    onChange(group);
  });

  if (spec.kind === "list") {
    const inputs = /** @type {number[]} */ (def).map((_, i) => numberInput(spec, (v) => {
      const next = [...state.values[group][name]];
      next[i] = v;
      commit(next);
    }));
    sync = () => inputs.forEach((inp, i) => (inp.value = String(state.values[group][name][i])));
    row.append(label, h("div", { class: "list-inputs" }, inputs), reset);
  } else if (spec.kind === "other") {
    row.append(label, h("span", { class: "dim" }, [JSON.stringify(def)]), reset);
  } else {
    const num = numberInput(spec, (v) => {
      commit(v);
      if (slider) slider.value = String(v);
    });
    /** @type {HTMLInputElement|null} */
    let slider = null;
    if (spec.slider) {
      slider = /** @type {HTMLInputElement} */ (
        h("input", { type: "range", min: spec.min, max: Math.max(spec.max ?? 0, Number(def)), step: spec.step })
      );
      slider.addEventListener("input", () => {
        const v = spec.kind === "int" ? Math.round(Number(slider?.value)) : Number(slider?.value);
        state.set(group, name, v);
        num.value = String(v);
        mark();
        onChange(group);
      });
    }
    sync = () => {
      num.value = String(state.values[group][name]);
      if (slider) slider.value = String(state.values[group][name]);
    };
    row.append(label, ...(slider ? [slider] : []), num, reset);
  }
  syncers.push(() => {
    sync();
    mark();
  });
  return row;
}

/** @param {{kind: string, step?: number}} spec @param {(v: number) => void} onValue */
function numberInput(spec, onValue) {
  const inp = /** @type {HTMLInputElement} */ (h("input", { type: "number", step: spec.step ?? "any", class: "num" }));
  inp.addEventListener("input", () => {
    const v = Number(inp.value);
    if (inp.value.trim() === "" || !Number.isFinite(v)) return; // keep the last good value while typing
    onValue(spec.kind === "int" ? Math.round(v) : v);
  });
  return inp;
}
