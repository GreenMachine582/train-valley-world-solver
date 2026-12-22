# 🧰 Studio API

The contract between the studio's server (`src/tvw_solver/studio/`) and its browser UI (`static/`), so the two
can be built in parallel. The request and response models are in
[`studio/models.py`](../src/tvw_solver/studio/models.py); this page says what each endpoint does. Only
`GET /api/health` came with `studio-scaffold`; every endpoint below is implemented by `studio-api`. Design: [ADR-006](decisions.md).

Serve it with `tvw-studio [--root DIR] [--port 8765]`. It binds `127.0.0.1` only and has no authentication, so
it is for the local machine.

## Conventions

- **JSON** bodies, UTF-8. Models serialise **by alias** (`response_model_by_alias=True`, and clients send the
  alias): the label and board-map documents use the key `schema` exactly as the files do.
- **Paths** are strings relative to the studio root (`--root`, default the current folder), `/` separated, for
  example `experiments/evidence/exp-007/pan-001.png`. A path that is absolute, contains a drive, or resolves
  (after `..` and symlinks) outside the root is **rejected with 400 `path-outside-root`**; the server never
  reads or writes outside the root. Writes are allowed only for label files and board-map files (`*.json`
  under the root), never for frames or profiles.
- **Frames** are addressed either by their repo-relative PNG path or, inside a session, by
  `(profile, frame_id)`, where `profile` is a `tvw-board-calibration` file and `frame_id` one of its frames.
- **Board coordinates** `(u, v)` are the profile's: the reference frame's canonical lattice, +u down-right and
  +v up-right on screen (perception/calibration.py). Polygons are in frame pixels, x right, y down.
- **Errors** are `{"code": ..., "detail": ...}` (model `ApiError`), for every 4xx including the 409s:

  | Status | `code` | When |
  |---|---|---|
  | 400 | `path-outside-root` | a path escapes the root |
  | 404 | `not-found` | a file, profile, frame id or cell does not exist |
  | 409 | `calibration-failed` | the frame did not calibrate (grid not found or registration refused) |
  | 409 | `conflict` | `expected_hash` does not match the file on disk (it changed since it was read), or a hash was sent for a file that does not exist, or none for one that does |
  | 422 | `invalid-document` | a file or body is not a valid document of its kind (bad terrain or flag, duplicate cell, wrong `kind`/`schema`) |
  | 422 | `invalid-config` | a config has an unknown key or an ill-typed value (as each config's `from_dict` refuses) |

  Request bodies that fail pydantic validation also return FastAPI's standard 422 body.
- **Hashes**: `file_hash` is `sha256:<hex>` of the file's bytes. Send it back as `expected_hash` on a write to
  detect a concurrent change; `null` means "I expect the file not to exist".
- **Configs** travel as `ConfigSet` (`grid`, `calibration`, `cells` dicts, the shape of each config's
  `to_dict()`). Omitted keys take the default; unknown keys are refused.

## Endpoints

### Health and defaults

| Method and path | Params | Response | Notes |
|---|---|---|---|
| `GET /api/health` | none | `Health` | `{status: "ok", version, root}`. Implemented. |
| `GET /api/defaults` | none | `Defaults` | Every config default (all fields present), the `terrains` and `flags` of the tile taxonomy ([cell-classes.md](cell-classes.md)), the hill `slopes`, the detector `classes`, `unknown`, and the cells-1 appearance view (the studio UI itself now works on the tile axes): `label_classes` (the classes plus `hill` and `other`) and `map_classes` (adds `unknown`). The UI builds hotkeys and config forms from it. |

### Sessions and frames

| Method and path | Params | Response | Notes |
|---|---|---|---|
| `GET /api/sessions` | none | `list[SessionSummary]` | Calibration profiles found under the root (`kind: tvw-board-calibration`). |
| `GET /api/sessions/frames` | `profile` | `Session` | The profile's frames (id, PNG path, hash, size, `board_to_screen`, label files that name the frame) and failures. 404 for an unknown profile. |
| `GET /api/frames/image` | `path` | `image/png` | The frame's PNG, unmodified. |
| `GET /api/frames/cells` | `profile`, `frame_id`, `board_map` (optional) | `FrameCells` | The board cells the classifier would consider on the frame, each drawn with **its own 4 corners** (see "Overlay geometry" below): `polygon` (frame pixels, in the order (u,v), (u+1,v), (u+1,v+1), (u,v+1)), `geometry_known` (every corner measured or set by a person) and `corners` (per corner the 3-D board point drawn, `linked`, `known` and this frame's `nudge`). `camera` gives the frame's `projection` (3 x 4, board (u, v, h, 1) to pixels) and its `ground_homography`. `geometry` is `board-map` with a map, `frame` without one (the frame's own readings), `flat` if the frame image is not available. 422 for a map of another profile. |
| `GET /api/frames/crop` | `profile`, `frame_id`, `u`, `v`, `pad` (cells, default 0.5), `size` (px, default 128), `board_map` (optional), `geometry_box` (default false) | `image/png` | A crop of one board cell from one frame, upright on screen. With `board_map` or `geometry_box` the box is centred on the cell as drawn (its polygon's bounding box grown by 1 + 2 `pad`), else on the flat cell. 404 if the frame does not show the cell. |

### Overlay geometry

Overlay geometry only, **not a game rule**: a height is where the game draws its grid lines (EXP-008), never a level,
passability or whether a build is valid there; those are found out live in the game. Every cell holds its own 4
corners. Each is a 3-D board point (u + du, v + dv, h), `h` in cell lengths towards the camera, projected through the
frame's pinhole camera, so one edit applies to every frame of the session. A **linked** corner (the default) takes the
value of the shared vertex table (the map's `vertices`), so every cell touching that vertex with a linked corner moves
with it. An **unlinked** corner holds its own point (the cell's `corners`) and distorts only its cell. A vertex the
table lacks is unknown: drawn from the frame's own clear reading if it has one, else interpolated from known vertices
where it is enclosed along u or v, else flat. A **nudge** is a per-frame screen offset of one vertex or one unlinked
corner, set by a person. The perception side is `perception/cell_geometry.py`.

| Method and path | Body | Response | Notes |
|---|---|---|---|
| `POST /api/board-map/geometry` | `GeometryEditRequest` | `GeometryEditResponse` | Applies `edits` to the posted map and returns it (a `BoardMapView`), with `frame`: the cells of `frame_id` drawn from the result (null without `frame_id`). Writes nothing: save with `PUT /api/board-map` and the `expected_hash` read with the file (409 on a stale one). Edits, values absolute except `dh`: `move-vertex` (u, v; any of du, dv, h), `move-corner` (u, v, corner; unlinks the corner and sets its point), `unlink` / `relink` (u, v, corner), `raise` (cells, dh: every corner of the cells, each shared vertex once), `nudge` (frame_id, u, v, corner or null, dx, dy; (0, 0) removes it), `forget-vertex` (u, v). Each sets source `human`. 422 for a malformed edit (a corner outside 0..3, a missing value), 404 for an unknown `frame_id`. |

### Detection

| Method and path | Body | Response | Notes |
|---|---|---|---|
| `POST /api/detect` | `DetectRequest` | `DetectResponse` | The cells detector on one calibrated frame: every `CellObservation` (label, best class, confidence, distance, polygon, features) plus counts and provenance. `configs.cells` overrides the classifier config. 409 `calibration-failed` if the frame is not calibrated. |

### Labels (`tvw-cell-labels` schema 2)

| Method and path | Params or body | Response | Notes |
|---|---|---|---|
| `GET /api/labels` | none | `LabelFileList` | Label files under the root (schema 1 and 2). |
| `GET /api/labels/file` | `path` | `LabelRead` | The document, always as schema 2 (a schema 1 file is read through the mapping in [cell-classes.md](cell-classes.md)), plus `file_hash` of the bytes on disk. 422 `invalid-document` if it is not a valid label file. |
| `PUT /api/labels/file` | `LabelWrite` | `WriteResult` | Validates the document as `cell_labels.load_labels` does, then writes it as schema 2. A body with `schema: 1` is refused (422). The server sets `review` to `human-reviewed` and `date` to today, so a file saved from the studio is marked as human-reviewed. 409 `conflict` on a stale `expected_hash`. The saved file loads with `cell_labels` and passes `tvw-detect cells-eval`. |

A label cell is `{u, v, terrain, slope, flags, ignore}`: `terrain` is one of `terrains` in `/api/defaults` (`ground`,
`hill`, `cliff`, `water`, `unknown`), `flags` a list of `flags` (`locked`, `blocked`; no repeats), `ignore` true when
a building or an icon hides the cell (false when absent from the file). A flagged cell whose terrain is not visible
keeps terrain `unknown`. `ignore` is a flag beside the terrain, not a terrain value: a hidden cell can keep a terrain
or flag known from elsewhere, and the board map merges each axis. `slope` (user-reported, unverified) goes only on
terrain `hill`: `unknown`, `u+`, `u-`, `v+` or `v-`, the board direction the hill rises towards; anywhere else it is
refused (422). It is `null` when absent. The file omits `slope` and `ignore` when they are null or false. The
classifier has no class for `hill`, `cliff`, `water` or a blank cell: its `unknown` is right for those.

Saving: the target must be a `.json` path outside hidden folders; an existing file must be a label file; the
document's `image` and calibration `profile` must stay inside the root, and its `content_hash` must be the
profile frame's, so the saved file can be loaded back. `labeller` becomes `human (tvw-studio)` unless the client
changed it from the file's current value, or the file is already human-reviewed (its labeller is then a name set on
an earlier save, so resending it keeps it). The file is written atomically.

### Board map (`tvw-board-map` schema 3)

The models in `models.py` follow `perception/board_map.py`, which is the source of truth for the file format. A map
has the keys of the file: `solver_version`, `profile`, `detector` (version, model id, config; null if no frame was
detected), `frames` (the source frames: image, content hash, label file, whether detected), the overlay geometry
(`geometry_detector`, null if no frame was measured; `vertices`, each `{u, v, du, dv, h, source, known}` with
source `detector` or `human`; `nudges`, each `{frame_id, u, v, corner, dx, dy}`) and `cells`. A cell's `corners` is
null unless one of its corners is unlinked; then it lists 4, a linked one as `{linked: true}` (nulls in the API) and
an unlinked one with `du`, `dv`, `h` and `source`. A build with `detect` measures each frame's geometry too and
replaces the detector vertices; `base` keeps human vertices, every cell's corners and the nudges. Each cell
has `terrain`, `flags` and `ignore` (as in a label cell), `hill` (`{slope}`, present exactly when the terrain is
`hill`; `null` in the API), `source` (`terrain`, `flags`, `ignore` and, with a hill, `hill`: each `detector`,
`human` or `both`), `notes`, `validated` and `evidence`: per source frame, the frame's `label` (a tile
`{terrain, flags, ignore}`, null if unlabelled), the detector's raw cells-1 label (`detector`) and its `confidence`.
The detector's label is read on the tile axes (plain-ground: ground; padlock-tile: locked; red-tile: blocked;
dark-terrain: unknown terrain; object: ignore); a label and a detector label agree when the label is that tile, or
the detector says `unknown` and the classifier has no class for the tile. `slope` is user-reported and unverified;
`u+`, `u-`, `v+`, `v-` is the board direction the hill rises towards (confirmed by the owner). A labelled hill's slope
(from the label files) becomes the cell's hill attribute with source `human`; differing slopes, or none, give
`unknown`. A schema 1 map (one `class` per cell) loads through the same mapping as a schema 1 label file; schema 1
and 2 maps are returned as schema 3 with no geometry; writes are schema 3 only. Schema 3 is a bump rather than an
optional extension of 2 because the loader refuses unknown keys: a file with geometry is not a valid schema 2 file.

Agreement and conflicts are derived, not stored: every response that carries a map also carries `summary`
(`merge_summary`) and `conflicts` (`conflicting_cells`: per cell the kinds `labels`, `detector`,
`label-detector`).

| Method and path | Params or body | Response | Notes |
|---|---|---|---|
| `GET /api/board-map` | `path` | `BoardMapRead` | `document`, `summary` (cell, conflict and validated counts; `terrains`, `flags` and `ignored` counts; `classes`, the cells-1 appearance view, no longer used by the UI), `conflicts` and `file_hash`. 404 if the file does not exist, 422 if it is not a board map. |
| `POST /api/board-map/build` | `BoardMapBuildRequest` | `BoardMapView` | Merges the label files and detector results of a session into a map (`board_map.build_board_map`). Writes nothing. `detect` (default true) runs the classifier, `frame_ids` picks the source frames, `base` keeps the human edits, hill attributes and validated cells of an existing map. |
| `POST /api/board-map/edit` | `BoardMapEditRequest` | `BoardMapView` | Applies `edits` (`u`, `v` and any of `terrain`, `flags`, `ignore`, `slope`, `notes`, `validated`; `BoardMap.edit`) to the posted document and returns it. Each axis given becomes source `human`; the others keep theirs. Writes nothing. 422 for a bad terrain or flag, or a slope on a cell that is not a hill. |
| `PUT /api/board-map` | `BoardMapWrite` | `WriteResult` | Validates the document as the loader does and saves it. 409 `conflict` as for labels. |
| `GET /api/board-map/cell` | `profile`, `u`, `v`, `label_files` (repeatable), `board_map` (optional) | `CellView` | One board cell across every frame of the session that shows it (or has a label for it): each frame's `label` (a tile), detector label and `confidence`, `agrees`, the cell's `conflicts`, a `crop_urls` entry per frame that shows it (a `GET /api/frames/crop` URL, boxed around the cell as drawn), and `crop_polygons`: per frame the cell's drawn polygon in crop pixels with the crop's `width` and `height` (the geometry of `board_map` if given, else each frame's own; see "Overlay geometry"). Uses the packaged model and default config. |

### Pipeline inspector

Each stage endpoint runs one stage with the given configs and returns its intermediate data. Image artefacts
(`overlay_url`, `patch_url`) are `GET` URLs under `/api/pipeline/artifact/{id}` returning `image/png`, valid
until the server restarts.

| Method and path | Body | Response | Notes |
|---|---|---|---|
| `POST /api/pipeline/grid` | `GridStageRequest` | `GridStageResponse` | Grid detection (`configs.grid`) on one frame, optionally against a grid-off `reference`: the grid model as `tvw-detect grid` prints it, or its refusal, and an overlay of the detected lines. |
| `POST /api/pipeline/calibrate` | `CalibrateStageRequest` | `CalibrateStageResponse` | Places the frames in one board frame (`configs.grid`, `configs.calibration`): the profile document with its residuals and the placed and failed frame ids. Writes nothing. |
| `POST /api/pipeline/cells` | `CellsStageRequest` | `CellsStageResponse` | Per cell: the resampled patch, the features, the per-class posterior and distance, and the decision (`configs.cells`). |
| `POST /api/pipeline/export-config` | `ConfigExportRequest` | `ConfigExport` | Validates the configs and completes them with defaults. `grid` loads with `tvw-detect --config`, `calibration` with `--calibration-config`, `cells` with `--cell-config`. |
| `GET /api/pipeline/artifact/{id}` | none | `image/png` | An overlay or patch named by a stage response. 404 once evicted. |

### Evaluation

| Method and path | Body | Response | Notes |
|---|---|---|---|
| `POST /api/eval` | `EvalRequest` | `EvalResult` | What `tvw-detect cells-eval` computes on the same label files, split and model: per-class precision and recall, the unknown rate, the confusion matrix (`confusion[truth][predicted]`, axes `classes` and `predicted_labels`), per-frame scores, and every `Mistake` (file, frame, cell, truth, predicted, confidence). `classes` is the truth axis (every label class, the cells-1 view: a schema 1 file keeps its class, a schema 2 cell is read as its appearance class), `predicted_labels` the predicted axis (detector classes, then `unknown`). A truth `other` or `hill` predicted `unknown` is not a mistake. `axes` and `per_frame_axes` add the tile view: one entry per axis (`terrain:ground`, `terrain:hill`, `terrain:cliff`, `terrain:water`, `terrain:unknown`, `flag:locked`, `flag:blocked`, `ignore`) with `support`, `predicted`, `tp`, `precision` and `recall` (null for the axes the detector has no class for). What is scored is in [cell-classes.md](cell-classes.md#how-the-cells-1-detector-is-scored-on-the-tile-axes). The UI lists the mistakes of a matrix entry and opens each in the label view by `label_file`, `u`, `v`. |

## Not covered

Live capture, control and run dashboards are later work; this contract only covers saved frames and files.

## Implementation notes

- Reads of frames need a `.png` path; writes go only to `*.json` label and board-map files (above). Label and
  board-map files whose `image`, `profile` or frame paths leave the root are refused with 400.
- Loaded frames, calibration profiles and cell models are cached per process (LRU, keyed by file mtime and
  size), so a repeated detection on a frame takes well under a second.
- Detection and evaluation read each frame through its calibration profile and refuse (409 `calibration-failed`)
  an image whose content hash is not the profile's.
- `POST /api/pipeline/calibrate` writes nothing; frame paths in the returned profile use `/`.
- `POST /api/pipeline/cells` refuses (422) cells that are not classifiable on the frame (outside the HUD margins).
