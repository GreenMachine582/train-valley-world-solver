// The keyboard help overlay (press ?).

import { h } from "./dom.js";

const KEYS = [
  ["1 - 5", "Terrain brush: ground, hill, cliff, water, unknown. Paints the terrain and keeps the cell's flags and ignore"],
  ["0", "Erase brush: clear the cell's label (a cell with no label is unlabelled)"],
  ["L / B", "Toggle locked / blocked on the hovered cell. The palette's flag buttons make a brush: the first cell of a drag decides add or remove"],
  ["I", "Toggle ignore (hidden by a building or icon) on the hovered cell"],
  ["Q E C Z X", "Hill slope: u- (up-left), v+ (up-right), u+ (down-right), v- (down-left), unknown. Also sets the hovered hill cell"],
  ["Click / drag", "Paint the cell / brush across cells"],
  ["Wheel", "Zoom at the pointer"],
  ["Middle or right drag, Space + drag", "Pan"],
  ["F", "Fit the frame to the window"],
  ["O", "Toggle the overlay (the saved fill or outline-only mode comes back); mode and opacity are in the sidebar and are remembered"],
  ["Hold R", "Show the raw frame while held (Space is the pan key)"],
  ["D", "Toggle the detector's class and confidence"],
  ["Ctrl+Z / Ctrl+Shift+Z or Ctrl+Y", "Undo / redo"],
  ["Ctrl+S", "Save"],
  ["?", "This help (Esc closes)"],
];

export function createHelp() {
  const rows = KEYS.map(([k, d]) => h("tr", {}, [h("td", {}, [h("kbd", {}, [k])]), h("td", {}, [d])]));
  const el = h("div", { id: "help", onclick: () => el.classList.remove("open") }, [
    h("div", { class: "box" }, [h("h2", {}, ["Keyboard"]), h("table", {}, rows)]),
  ]);
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") el.classList.remove("open");
  });
  return { el, toggle: () => el.classList.toggle("open") };
}
