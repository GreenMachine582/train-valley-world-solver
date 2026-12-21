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
  saved in the label cell's `slope` (absent when none is set; only hills have one).
- **Labeller:** the Labeller box sets the name saved in the file; it is kept in the browser and sent on every save.
  Empty, the file's labeller is sent, and the server uses `human (tvw-studio)` if that is unchanged and the file was
  not yet human-reviewed.
- **Deep link:** `#/label?profile=..&frame=..&cell=u,v` opens that frame and outlines and centres the cell (the board
  view's "open in label view" uses it).
- **Save:** `Ctrl+S` or Save sends `PUT /api/labels/file` with the `expected_hash` read with the file. On 409 a
  banner says the file changed on disk, keeps the edits and offers a reload. `?` shows the key help.

## Board view

![The board view with a conflicting cell open](images/studio-board-view.png)

A session's board map in board `(u, v)` space (+u down-right, +v up-right, as the profile defines them): a diamond
per cell, coloured as in the label view. Hills with a known slope are shaded from dark (low) to light (high) with an
arrow towards the rising side; a hill with unknown slope shows `?`. A cell whose frames disagree has a red outline and
`!`; a validated cell has a green dot. Wheel zooms, drag pans, `F` fits; hovering shows a tooltip.

- **Session and map:** pick a calibration profile; the view reads its map from the path shown (default: beside the
  profile, `board-map-<name>.json`, so sessions in one folder do not share one) if the file exists. **Build** merges
  the session's label files and runs the detector on every frame (`POST /api/board-map/build`), keeping the human work
  of the saved map as its `base`. **Load saved** re-reads the file. A built map is unsaved until **Save**.
- **Cell panel:** click a cell. The panel shows its crop in every frame that shows it (`GET /api/board-map/cell`), each
  with the frame's label, the detector's class and confidence, and whether they agree, plus "open in label view". Class,
  slope (hills only), notes and the **validated** toggle are applied through `POST /api/board-map/edit` (a preview;
  nothing is written) and saved with **Save** / `Ctrl+S` (`PUT /api/board-map` with the `expected_hash` read with the
  file). On 409 a banner says the file changed on disk, keeps the edits and tells you to reload.
- **Keys:** `N` / `P` next / previous conflicting cell, `V` toggles validated on the selected cell, `F` fit, `Esc`
  closes the panel.
- **Filters and summary:** only conflicts, only unvalidated, one class; other cells fade. The summary bar shows the
  counts of `summary` (cells, frames, labelled, detected, in several frames, agreeing, conflicting by kind, validated,
  per class).
- **Deep link:** `#/board?profile=..&cell=u,v` opens that session with the cell selected.

The board view needs the real API: it does not work in mock mode. The screenshot is the EXP-007 session
(`calibration-session.json`, 8 frames) built with its label files and the detector.

Modules: `api.js` (client), `mock.js`, `label-state.js` (labels, undo, dirty), `frame-canvas.js` (drawing and
pointer), `viewport.js`, `cells-model.js`, `filters.js`, `colors.js`, `label-view.js` (the page), `main.js` (nav).
The board view is in `js/board/` (`board-view.js` the page, `board-canvas.js`, `board-model.js` geometry and filters,
`cell-panel.js`, `board-api.js`) with `css/board.css`. The Pipeline and Eval tabs are placeholders for later tasks.
