# 🧰 Studio API

The contract between the studio's server (`src/tvw_solver/studio/`) and its browser UI (`static/`), so the two
can be built in parallel. The request and response models are in
[`studio/models.py`](../src/tvw_solver/studio/models.py); this page says what each endpoint does. Only
`GET /api/health` exists today (task `studio-scaffold`); the rest is specified here and built by `studio-api`
and the view tasks. Design: [ADR-006](decisions.md).

Serve it with `tvw-studio [--root DIR] [--port 8765]`. It binds `127.0.0.1` only and has no authentication, so
it is for the local machine.

## Conventions

- **JSON** bodies, UTF-8. Models serialise **by alias** (`response_model_by_alias=True`, and clients send the
  alias): the label and board-map documents use the keys `class` and `schema` exactly as the files do.
- **Paths** are strings relative to the studio root (`--root`, default the current folder), `/` separated, for
  example `experiments/evidence/exp-007/pan-001.png`. A path that is absolute, contains a drive, or resolves
  (after `..` and symlinks) outside the root is **rejected with 400 `path-outside-root`**; the server never
  reads or writes outside the root. Writes are allowed only for label files and board-map files (`*.json`
  under the root), never for frames or profiles.
- **Frames** are addressed either by their repo-relative PNG path or, inside a session, by
  `(profile, frame_id)`, where `profile` is a `tvw-board-calibration` file and `frame_id` one of its frames.
- **Board coordinates** `(u, v)` are the profile's: the reference frame's canonical lattice, +u down-right and
  +v up-right on screen (perception/calibration.py). Polygons are in frame pixels, x right, y down.
- **Errors** are `{"code": ..., "detail": ...}` (model `ApiError`):

  | Status | `code` | When |
  |---|---|---|
  | 400 | `path-outside-root` | a path escapes the root |
  | 404 | `not-found` | a file, profile, frame id or cell does not exist |
  | 409 | `calibration-failed` | the frame did not calibrate (grid not found or registration refused) |
  | 409 | `conflict` | `expected_hash` does not match the file on disk (it changed since it was read) |
  | 422 | `invalid-document` | a file or body is not a valid document of its kind (bad class, duplicate cell, wrong `kind`/`schema`) |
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
| `GET /api/defaults` | none | `Defaults` | Every config default (all fields present), the detector `classes`, `label_classes` (adds `other`), `unknown`, and the hill `slopes`. The UI builds hotkeys and config forms from it. |

### Sessions and frames

| Method and path | Params | Response | Notes |
|---|---|---|---|
| `GET /api/sessions` | none | `list[SessionSummary]` | Calibration profiles found under the root (`kind: tvw-board-calibration`). |
| `GET /api/sessions/frames` | `profile` | `Session` | The profile's frames (id, PNG path, hash, size, `board_to_screen`, label files that name the frame) and failures. 404 for an unknown profile. |
| `GET /api/frames/image` | `path` | `image/png` | The frame's PNG, unmodified. |
| `GET /api/frames/cells` | `profile`, `frame_id` | `FrameCells` | The board cells of the frame, each with its 4-corner polygon, from the frame's calibration. |
| `GET /api/frames/crop` | `profile`, `frame_id`, `u`, `v`, `pad` (cells, default 0.5), `size` (px, default 128) | `image/png` | A crop of one board cell from one frame, upright on screen. 404 if the frame does not show the cell. |

### Detection

| Method and path | Body | Response | Notes |
|---|---|---|---|
| `POST /api/detect` | `DetectRequest` | `DetectResponse` | The cells detector on one calibrated frame: every `CellObservation` (label, best class, confidence, distance, polygon, features) plus counts and provenance. `configs.cells` overrides the classifier config. 409 `calibration-failed` if the frame is not calibrated. |

### Labels (`tvw-cell-labels` schema 1)

| Method and path | Params or body | Response | Notes |
|---|---|---|---|
| `GET /api/labels` | none | `LabelFileList` | Label files under the root. |
| `GET /api/labels/file` | `path` | `LabelRead` | The document plus `file_hash`. 422 `invalid-document` if it is not a valid label file. |
| `PUT /api/labels/file` | `LabelWrite` | `WriteResult` | Validates the document as `cell_labels.load_labels` does, then writes it. The server sets `review` to `human-reviewed` and `date` to today, so a file saved from the studio is marked as human-reviewed. 409 `conflict` on a stale `expected_hash`. The saved file loads with `cell_labels` and passes `tvw-detect cells-eval`. |

Hill slopes are a board-map attribute, not part of the label format.

### Board map (`tvw-board-map` schema 1)

> **Reconcile before building.** The board-map models in `models.py` follow the description of the parallel
> task `board-map-model` (`perception/board_map.py`) and were written without importing it. When `studio-api`
> is built, check `BoardMapDocument`, `BoardMapCell`, `FieldSources` and `FrameVote` against that module and
> change `models.py` (and this page) to match it. The module is the source of truth for the file format.

A board map is keyed by `(u, v)` in one calibration profile. Each cell has a `class` from
[cell-classes.md](cell-classes.md), an optional hill `slope` (`unknown`, `u+`, `u-`, `v+`, `v-`; user-reported,
unverified), `notes`, a `validated` flag and a `sources` entry per field (`detector`, `human` or `both`). The document
records its calibration profile and source frames; each cell lists per-frame votes (label, detection,
agreement) and whether its frames conflict.

| Method and path | Params or body | Response | Notes |
|---|---|---|---|
| `GET /api/board-map` | `path` | `BoardMapRead` | The map plus `file_hash`. 404 if the file does not exist. |
| `POST /api/board-map/build` | `BoardMapBuildRequest` | `BoardMapDocument` | Merges the label files and detector results of a session into a map, with per-frame agreement and conflicts. Writes nothing. `base` keeps the human fields and `validated` flags of an existing map. |
| `PUT /api/board-map` | `BoardMapWrite` | `WriteResult` | Saves the map (the validated flags, slopes and notes the user set). 409 `conflict` on a stale `expected_hash`. |
| `GET /api/board-map/cell` | `profile`, `u`, `v`, `label_files` (repeatable) | `CellView` | One board cell across every frame of the session that shows it: each frame's label and detection, and a `crop_urls` entry per frame (a `GET /api/frames/crop` URL). |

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
| `POST /api/eval` | `EvalRequest` | `EvalResult` | What `tvw-detect cells-eval` computes on the same label files, split and model: per-class precision and recall, the unknown rate, the confusion matrix (`confusion[truth][predicted]`, axes `classes` and `predicted_labels`), per-frame scores, and every `Mistake` (file, frame, cell, truth, predicted, confidence). The UI lists the mistakes of a matrix entry and opens each in the label view by `label_file`, `u`, `v`. |

## Not covered

Live capture, control and run dashboards are later work; this contract only covers saved frames and files.
