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
Opening a cell from elsewhere: `#/label?label_file=<path>&u=<u>&v=<v>` opens the frame of that label file and
outlines the cell in yellow (`FrameCanvas.markCell`). The eval view uses it; the view name is the hash up to `?`.
The Board and Pipeline tabs are placeholders for later tasks.

## Eval view

![The eval view on the EXP-007 test split, with the object to unknown matrix cell selected](images/studio-eval-view.png)

`tvw-detect cells-eval` in the browser, through `POST /api/eval`. Needs the real API (not `?mock=1`).

- **Inputs:** a folder of label files (default: the first folder that has any), a split filter (`test`, `train`
  or `all`), the files to include (default: all of the split) and an optional model path (default: the packaged
  model). The cell config is the default one.
- **Overall:** accuracy, wrong rate and unknown rate as `cells-eval` reports them (cells of a detector class;
  unknown counts against accuracy, not as wrong), computed from the confusion matrix in `eval/metrics.js`, and the
  cell count. A test checks them against the CLI on the EXP-007 labels.
- **Per class:** precision, recall and support. `hill` and `other` have no precision or recall (n/a).
- **Confusion matrix:** truth rows by predicted columns, an HTML table with counts in the cells on a sequential
  blue scale; "normalise each row" shows the share of each truth class. Each cell is a button with a text label
  (`truth X, predicted Y: N cells`). A truth `hill` or `other` predicted `unknown` is right, not a mistake.
- **Mistakes:** click a matrix cell, or a class row (every mistake with that truth), to list the mistaken cells,
  most confident first, each with a crop from `/api/frames/crop`, its frame, `u`, `v`, truth, prediction and
  confidence, and an "open in label view" link (the hash route above).
- **Compare:** tick "compare with a second run" to run again with another model and/or a cells config (JSON of
  `CellClassifierConfig` fields) and see B's overall rates, B's precision and recall and the change per class.
  The matrix and mistake list show run A.

Modules: `eval/eval-view.js` (the page), `eval/eval-api.js` (the calls), `eval/metrics.js` (rates, colour scale,
deltas) and `css/eval.css` (loaded by the view). Only `main.js` knows about the view.

