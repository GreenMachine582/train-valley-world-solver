[← Back to README](../README.md)

# 🖼️ Studio UI

The browser side of `tvw-studio`: plain JavaScript modules and a canvas under
`src/tvw_solver/studio/static/`, with no npm, no build step and no CDN. The API it calls is in
[studio-api.md](studio-api.md). Run `tvw-studio`, then open <http://127.0.0.1:8765/>.

![The label view on an EXP-007 frame](images/studio-label-ui.png)

## Mock mode

`http://127.0.0.1:8765/?mock=1` serves the UI from `static/mock/` instead of the API: one real EXP-007 frame
(`pan-mid-003`) with its calibrated cell polygons, the cells detector's observations and the frame's label file,
all shaped like the API responses. Saves stay in memory (`&conflict=1` makes every save fail with 409, to see the
conflict message). Tests check the fixtures against `studio/models.py`. The fixture's `label_classes` gains
`hill` so the slope selector can be tried; the real list comes from `GET /api/defaults`.

## Label view

- **Paint:** pick a class (number keys, `0` clears the label), then click a cell or drag across cells. One click or
  drag is one undo step. A cell with no label is unlabelled: the label format has no `unknown`, so
  `unknown / erase` is one tool.
- **Pan and zoom:** wheel zooms at the pointer; middle or right drag, or Space and drag, pans; `F` fits.
- **Detector:** a dot per cell in the detector's class colour (hollow for `unknown`), more opaque the more
  confident, with the confidence as text once zoomed in (`D` toggles). A labelled cell whose detector label differs
  (a detector `unknown` counts) has a thick red outline.
- **Filters:** all, only disagreements, only detector `unknown`, only confidence below a threshold. Other cells fade.
- **Hill slope:** `Q E C Z X` pick `u-`, `v+`, `u+`, `v-`, `unknown` (the screen diagonals, since +u is down-right
  and +v up-right), and set the hovered hill cell. Slopes are shown as an arrow towards the rising side and are
  kept in the browser only: the label file has no slope, it belongs to the board map.
- **Save:** `Ctrl+S` or Save sends `PUT /api/labels/file` with the `expected_hash` read with the file. On 409 a
  banner says the file changed on disk, keeps the edits and offers a reload. `?` shows the key help.

Modules: `api.js` (client), `mock.js`, `label-state.js` (labels, undo, dirty), `frame-canvas.js` (drawing and
pointer), `viewport.js`, `cells-model.js`, `filters.js`, `colors.js`, `label-view.js` (the page), `main.js` (nav).
The Board, Pipeline and Eval tabs are placeholders for later tasks.
