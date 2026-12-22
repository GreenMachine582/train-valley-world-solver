[← Back to README](../README.md)

# 🖼️ Studio UI

The browser side of `tvw-studio`: plain JavaScript modules and a canvas under
`src/tvw_solver/studio/static/`, with no npm, no build step and no CDN. The API it calls is in
[studio-api.md](studio-api.md). Run `tvw-studio`, then open <http://127.0.0.1:8765/>.

![The label view on an EXP-007 frame, with terrain, flags and ignore painted](images/studio-label-ui-v2.png)

## Mock mode

`http://127.0.0.1:8765/?mock=1` serves the UI from `static/mock/` instead of the API: one real EXP-007 frame
(`pan-mid-003`) with its calibrated cell polygons, the cells detector's observations and the frame's label file,
all shaped like the API responses. Saves stay in memory (`&conflict=1` makes every save fail with 409, to see the
conflict message). Tests check the fixtures against `studio/models.py`.

## Label view

- **Paint:** labels are on the schema 2 axes (terrain, slope, flags, ignore: [cell-classes.md](cell-classes.md)).
  Number keys pick the terrain brush in the order of `terrains` in `GET /api/defaults`: `1` ground, `2` hill, `3` cliff,
  `4` water, `5` unknown. A terrain brush sets the terrain and leaves the cell's flags and ignore alone; on an
  unlabelled cell it makes a label with no flags. `0` is the eraser (the cell becomes unlabelled, which is not the same
  as terrain `unknown`, a label that says the terrain cannot be seen). Click a cell or drag across cells; one click or
  drag is one undo step.
- **Flags and ignore:** `L` (locked), `B` (blocked) and `I` (ignore) toggle that flag on the hovered cell at once, in
  one undo step. The palette's flag and ignore buttons select a brush instead: click or drag, and the first cell of the
  stroke decides whether the stroke adds or removes the flag, so a drag is consistent. On an unlabelled cell a flag or
  ignore makes a label with terrain `unknown`.
- **Drawing:** each cell is drawn from the polygon the API serves for it; the view never assumes a regular lattice.
  Fill colours are the Okabe-Ito colour-blind-safe set, one per terrain, and flags are patterns over the fill so they
  never hide it:

  | Terrain | Fill |   | Flag or ignore | Pattern |
  |---|---|---|---|---|
  | ground | `#009e73` bluish green | | locked | white stripes rising to the right (`///`) |
  | hill | `#e69f00` orange | | blocked | white stripes falling to the right (`\\`) |
  | cliff | `#cc79a7` reddish purple | | locked and blocked | the two crossed (crosshatch) |
  | water | `#0072b2` blue | | ignore | grey cross from corner to opposite corner |
  | unknown | `#bdbdbd` light grey | | | |

  An unlabelled cell is a thin cyan outline only. The outline of a labelled cell is its terrain colour.
- **Pan and zoom:** wheel zooms at the pointer; middle or right drag, or Space and drag, pans; `F` fits.
- **Overlay:** `O` toggles the overlay (off, then back to the last fill or outline-only mode); holding `R` shows the
  raw frame while held (Space is already the pan key). The sidebar's Show box has the mode (fill, outline only, off)
  and an opacity slider. Mode and opacity are kept in the browser (`localStorage` key `tvw-studio-overlay`) and apply
  to every frame and to the board view. Raw and off hide the detector marks and outlines too.

  ![Overlay on (outline only, 70%) and the raw frame while R is held](images/studio-overlay-toggle.png)

- **Detector:** a dot per cell in the cells-1 class colour (hollow for `unknown`), more opaque the more confident,
  with the confidence as text once zoomed in (`D` toggles). The detector is compared with the label on the tile axes
  the way the API scores it (`plain-ground` claims terrain ground, `dark-terrain` terrain unknown, `padlock-tile` flag
  locked, `red-tile` flag blocked, `object` ignore, `unknown` claims nothing; one against the rest per axis). A cell
  that disagrees on any axis has a thick red outline, the axes as letters (`T` terrain, `L` locked, `B` blocked, `I`
  ignore) once zoomed in, and the tooltip names them.
- **Filters:** all, disagreements on any axis or on one (terrain, locked, blocked, ignore), only detector `unknown`,
  only confidence below a threshold. Other cells fade.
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
- **Cell shapes:** each cell is drawn with its own 4 corners from `GET /api/frames/cells`: the session's board map
  geometry when the map exists (default path as in the board view, `board-map-<name>.json` beside the profile), else
  the frame's own readings, so the outlines follow the terraces EXP-008 measured.

### Geometry mode

![Geometry mode on pan-mid-004: a dragged shared vertex (top), a raised 2 x 2 block (right) and one cell distorted by an unlinked corner (orange square) beside normal cells](images/studio-geometry.png)

Overlay geometry only, not a game rule: it moves where the overlay draws a cell, so it sits on the picture around
hills, cliffs and water. A height is never a level or a build rule; those are found out live in the game. The geometry
is saved in the session's board map (`tvw-board-map` schema 3), as 3-D board points projected through each frame's
camera, so an edit made on one frame shows in every frame of the session. The Geometry box in the sidebar holds the
map path, **Load**, **New map** (an empty map of the session, when none exists yet; the board view's Build adds labels
and detector vertices), **Save**, **Undo** / **Redo**, **Raise** / **Lower** and **Relink**. `G` toggles the mode.
Corners show as white dots (linked; hollow when unknown, i.e. interpolated or flat) and orange squares (unlinked).

- **Drag a corner:** moves it in board space (du, dv). A linked corner is the shared vertex: every cell touching it
  moves. **Shift+drag** moves it along the camera vertical (h), snapping to 0.5 (**Alt+Shift+drag**: no snapping).
- **Ctrl+drag:** unlinks the corner of the cell under the pointer and moves only that cell's corner. **Relink** (`L`)
  links the last unlinked corner back to its vertex (in geometry mode `L` relinks instead of toggling locked).
- **Alt+drag:** a nudge, a screen offset of that point in this frame only.
- **Clusters:** click a cell to select the connected cells with its terrain label (flood fill), Shift+click adds or removes
  one cell, drag on empty space to lasso cells. `]` / `[` raise / lower the selection by 0.5: each shared vertex once,
  so the selection moves as a block and the cells around it stretch. `Esc` clears the selection.
- Each edit is drawn live while dragging, then applied by `POST /api/board-map/geometry` (a preview; nothing is
  written) and the frame redrawn from its answer. `Ctrl+Z` / `Ctrl+Y` undo and redo geometry edits and `Ctrl+S` saves
  the map (`PUT /api/board-map`, 409 on a stale hash) while the mode is on; the number, slope, `B` and `I` keys do not paint.

Module: `geometry-tool.js`, hooked into the label view by `label-view.js` (it creates the tool, appends its box to the
sidebar, passes the map path to `api.frameCells` and hands each loaded frame to it) and `frame-canvas.js` (an
`afterDraw` hook for the handles).

## Board view

![The board view after editing a cell to water, locked, blocked and ignore](images/studio-board-view-v2.png)

A session's board map in board `(u, v)` space (+u down-right, +v up-right, as the profile defines them): a diamond
per cell, coloured by terrain and patterned for flags and ignore as in the label view. Hills with a known slope are
shaded from dark orange (low) to light (high) with an arrow towards the rising side; a hill with unknown slope shows
`?`. A cell whose frames disagree has a red outline and
`!`; a validated cell has a green dot. Wheel zooms, drag pans, `F` fits; hovering shows a tooltip.

- **Session and map:** pick a calibration profile; the view reads its map from the path shown (default: beside the
  profile, `board-map-<name>.json`, so sessions in one folder do not share one) if the file exists. **Build** merges
  the session's label files and runs the detector on every frame (`POST /api/board-map/build`), keeping the human work
  of the saved map as its `base`. **Load saved** re-reads the file. A built map is unsaved until **Save**.
- **Cell panel:** click a cell. The panel shows its crop in every frame that shows it (`GET /api/board-map/cell`), each
  with the frame's label, the detector's class and confidence, and whether they agree, plus "open in label view". Terrain,
  the locked and blocked flags, ignore, slope (hills only), notes and the **validated** toggle are applied through `POST /api/board-map/edit` (a preview;
  nothing is written) and saved with **Save** / `Ctrl+S` (`PUT /api/board-map` with the `expected_hash` read with the
  file). On 409 a banner says the file changed on disk, keeps the edits and tells you to reload.
- **Overlay on crops:** the crops from `GET /api/frames/crop` are the raw frame, boxed around the cell as drawn. The
  panel draws each frame's label over its crop as the cell's real polygon in the terrain colour (`crop_polygons` of
  the cell view: the saved map's geometry once the map is loaded or saved, else each frame's own readings); a flagged
  label has a dashed outline. The overlay mode, opacity, `O` and held `R` of the label view apply to it too, with the
  controls in the filter bar.
- **Keys:** `N` / `P` next / previous conflicting cell, `V` toggles validated on the selected cell, `F` fit, `Esc`
  closes the panel.
- **Filters and summary:** only conflicts, only unvalidated, one terrain, one flag (or ignore); other cells fade. The summary
  bar shows the counts of `summary` (cells, frames, labelled, detected, in several frames, agreeing, conflicting by
  kind, validated, per terrain, per flag, ignored).
- **Deep link:** `#/board?profile=..&cell=u,v` opens that session with the cell selected.

The board view needs the real API: it does not work in mock mode. The screenshot is the EXP-007 session
(`calibration-session.json`, 8 frames) built with its label files and the detector.

Modules: `api.js` (client), `mock.js`, `label-state.js` (tile labels, undo, dirty), `frame-canvas.js` (drawing and
pointer), `viewport.js`, `cells-model.js`, `filters.js`, `colors.js`, `tile-palette.js` (tools and the palette), `tile-draw.js` (terrain fill, flag hatching, ignore cross), `tile-compare.js` (the detector on the tile axes), `overlay-settings.js` (overlay mode, opacity, raw key), `geometry-tool.js` (geometry mode), `label-view.js` (the page), `main.js` (nav).
The board view is in `js/board/` (`board-view.js` the page, `board-canvas.js`, `board-model.js` geometry and filters,
`cell-panel.js`, `board-api.js`) with `css/board.css`.

Opening a cell from elsewhere: `#/label?label_file=<path>&u=<u>&v=<v>` opens the frame of that label file and
outlines the cell in yellow (`FrameCanvas.focusCell`). The eval view uses it, and the board view links with `#/label?profile=..&frame=..&cell=u,v`; the view name is the hash up to `?`.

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

## Pipeline view

![The pipeline inspector on an EXP-007 frame, with min confidence raised to 0.95](images/studio-pipeline-inspector.png)

Pick a calibration profile and a frame; each stage of the CV pipeline shows its output in a tab, with the time the
stage took on the tab:

- **Grid detection** (`POST /api/pipeline/grid`): the detected lines over the frame, the confidence measurements
  and the lattice region, or the refusal with its reason and measurements.
- **Calibration** (`/calibrate`): per frame, the grid RMS, the registration offset, inliers, residual (cells and
  px) and margin, or the failure reason. It places the reference frame and the chosen frame; tick "every frame"
  for the whole session (slower).
- **Cell patches** (`/cells`): the resampled patch of every classifiable cell, framed in its decision's class
  colour (white for `unknown`). Click one for its patch, features, posterior and distance per class.
- **Features**: a table with each feature shaded by its z-score over the cells shown, sortable by column.
- **Scores and decision**: the posterior per class, the decision, the unknown reason (`low-confidence` or
  `far-from-classes`) and the smallest distance, sortable, with the decision and reason counts.

The settings panel is generated from `GET /api/defaults`: one group per config (`GridDetectionConfig`,
`CalibrationConfig`, `CellClassifierConfig`), a row per field. A number field gets a number input and a slider
whose range comes from the default (`[0, 1]` for a default in (0, 1], else `[0, 3 x default]`; integers stay
integers; a default of `0`, such as a seed, has no slider; `std_floor` has one input per element). A field that
differs from its default is orange and has a reset button; each group says how many fields changed, and "Reset
all" restores every default. Changing a field re-runs, after 400 ms without further edits, the stage it belongs to
and the stages after it: grid settings re-run grid detection and calibration, calibration settings calibration,
cell settings the cells stage. The cells stage reads the frame's saved calibration profile (`/api/pipeline/cells`
takes a profile, not the calibration stage's output), so grid and calibration settings do not reach it, as with
`tvw-detect cells --calibration`. A stale response (a newer run of the stage started meanwhile) is dropped.
Only the changed fields are sent; the server completes the rest.

**Export config** posts the changed fields to `POST /api/pipeline/export-config` and offers the validated, complete
configs as three downloads, `grid-config.json`, `calibration-config.json` and `cell-config.json`, with the
`tvw-detect` commands that load them (`--config`, `--calibration-config`, `--cell-config`), for example
`tvw-detect cells <frame> --calibration <profile> --cell-config cell-config.json --out out`. Saved in one folder,
the commands give the studio's result: `tests/unit/test_studio_pipeline_export.py` checks it on an EXP-007 frame
(the same label and unknown reason for every cell, and the same grid).

The inspector runs the real stages, so it does not work in mock mode. Modules: `js/pipeline/pipeline-view.js`
(page, stage runs, export), `config-model.js` (config state, diff, slider ranges), `settings-panel.js`,
`stage-views.js`, `pipeline-api.js`, and `css/pipeline.css` (loaded by the view).
