[← Back to README](../README.md)

# 🏗️ Architecture

The proposed system boundaries. Nothing here is final until the game's mechanics are observed and recorded
([project-context.md](project-context.md#-key-unknowns-to-investigate)).

## 🔁 Design

Use a closed-loop architecture:

`Capture → Perception → State Model → Planner → Action Executor → Verification → Capture`

The loop should be able to pause, retry perception, re-plan or request human intervention.

## 🧩 Components

### Capture

Responsibilities:

- Locate the target application/window.
- Capture screenshots and timestamps.
- Provide a consistent image format and coordinate reference.
- Detect capture failures and stale frames.

Implemented in `src/tvw_solver/capture/` (pulled forward from Phase 1 as a Phase 0 recon aid). The backend
choice is [ADR-004](decisions.md#-adr-004--screen-capture-backend-mss).

Interface:

- `find_window(title_substring, system=None) -> WindowInfo | None`: the one visible window whose title
  contains the text (case-insensitive), skipping this process's own windows. If several match and one
  matches exactly, that one wins; otherwise it raises `AmbiguousWindowError` rather than guess. Cloaked
  windows are skipped unless they are minimised: Windows 11 reported a minimised game window as DWM-cloaked
  (at -32000,-32000), and it must be found so `capture_frame` can refuse it as minimised rather than report
  "not found". A cloaked window that isn't minimised (on another virtual desktop, or a suspended app's) is
  not on this desktop, so it stays excluded.
- `capture_frame(window, *, grabber=None, session=None, region=CLIENT, require_foreground=True) -> Frame`
- `environment_info(window=None, system=None, *, process_name=None, user_version=None) -> dict`: Windows
  version, monitors, primary resolution, DPI scaling, process DPI awareness, the game executable's facts and
  the game version (below), Python and solver versions.
- `CaptureSession(last_hash)`: remembers the previous frame's content hash for stale-frame checks.

The game facts (`environment.game`, `capture/environment.py` and `capture/steam.py`):

- `located_by`: `window` (the matched window's process), `process-name` (no window matched, but exactly one
  process has that exe file name; Toolhelp snapshot plus `QueryFullProcessImageNameW`), or `none`. `pid`.
- `exe_path`, and the exe's version resource as the exe's: `exe_file_version` and `exe_product_version` (the
  `StringFileInfo` strings, in the first language listed under `\VarFileInfo\Translation`),
  `exe_product_name`, `exe_company_name`, and `exe_fixed_file_version` (`VS_FIXEDFILEINFO`, secondary: each
  part is 16 bits, so a larger build number is cut). On the Steam install checked on 2026-12-20 these are
  the **Unity player's**, not the game's: FileVersion `2022.3.49.5090843` (fixed info `2022.3.49.44571`, as
  5090843 mod 65536 = 44571), ProductVersion `2022.3.49f1 (4dae1bb8668d)`, no ProductName or CompanyName.
- `engine`: `unity` only when both `UnityPlayer.dll` and a `<exe stem>_Data/` folder sit next to the exe
  (`engine_evidence` lists what was found), else `unknown`.
- `steam`: when the exe is under `steamapps/common/<dir>`, the `steamapps/appmanifest_*.acf` whose
  `installdir` is `<dir>` gives `appid`, `buildid` and `name` (a small KeyValues reader; the owner's account
  id in the manifest is never recorded). Else `unknown`.
- `version`: `{"value", "source"}` with source `user` (`--game-version`), else `steam-appmanifest` (the build
  id, plus `steam_appid`), else `unknown`. The build id identifies a Steam build, not the version number shown
  in the game; record that one with `--game-version` when it has been read from the game.

Data contracts (frozen dataclasses in `capture/models.py`):

- `WindowGeometry`: `rect` (DWM extended frame bounds, else `GetWindowRect`), `client_rect` (client area in
  screen coordinates, if readable), `dpi` and `scale` (`dpi / 96`).
- `WindowInfo`: `hwnd`, `title`, `pid`, `geometry`, `minimised`, `foreground`.
- `Frame`: `captured_at` (UTC), `geometry`, `region` and `region_rect`, `content_hash` (`sha256:` over size and
  RGB bytes), `image` (`RgbImage`) and/or `path` once saved.

Coordinates are physical pixels in the virtual-desktop space: the Win32 layer makes the process per-monitor
DPI-aware (`SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)`) before it queries any window, and records the
awareness in effect. That has been checked only at 100% scaling so far (ADR-004).

Failures are typed (`capture/errors.py`, all `CaptureError`) and nothing is saved when one is raised: window
not found, ambiguous match, minimised, zero-size region, not in the foreground (a screen grab copies whatever
covers the window), a flat single-colour grab, a grab of the wrong size, and a stale frame identical to the
session's previous one.

Seams for testing: `WindowSystem` (Win32 queries; `capture/win32.py`, `ctypes` only, imported lazily so the
package imports on Linux), `Grabber` (`MssGrabber`) and `HotkeySource` (`capture/win32_hotkeys.py`). Unit
tests use fakes for all three; Windows-only smoke tests read real windows and register and release one unusual
hotkey (no keys are pressed or simulated).

`tvw-recon` (`src/tvw_solver/recon_cli.py`) wraps these for Phase 0: `tvw-recon capture` saves
`<UTC timestamp>-<label>.png` and a JSON sidecar (frame metadata, window, environment, capture backend, solver
version) into `experiments/recon/<session>/`, and `tvw-recon env` prints the environment as JSON. The default
window title `Train Valley World` is an unverified assumption; pass `--window-title` to override it. `env`
falls back to the exe name `Train Valley World.exe` (`--process-name`) when no window matches. That name was
seen on one Steam install and is unverified as a default.

`tvw-recon hotkey` captures on a global hotkey (`capture/hotkeys.py`). It registers the capture key (default
Ctrl+Alt+S) and the quit key (default Ctrl+Alt+Q) with `RegisterHotKey` (`MOD_NOREPEAT`, no window) and reads
`WM_HOTKEY` in a `GetMessageW` loop on the same thread; a 250 ms thread timer lets Ctrl+C through. A
registered hotkey is consumed system-wide, so the game never sees it: the defaults carry modifiers, and a
bare letter, digit or space is refused. A key that another program holds fails with an error naming the key.
Each press runs the same path as `capture` (find the window, foreground, blank and stale checks, the same
session folder and sidecar), prints the saved path or the refusal, and beeps (`winsound.MessageBeep`, a
different sound for a refusal; `--quiet` turns it off). A refusal never ends the session and doesn't advance
the label: `--label p` gives `p-001`, `p-002`, ...; `--labels grid-off,grid-on` alternates `grid-off-001`,
`grid-on-001`, `grid-off-002`, ... (with `--label` as a prefix if given). There is no `--allow-background`
in hotkey mode. The quit key, Ctrl+C and errors all unregister both keys.

Sidecar schema 2 (from schema 1): `environment.game` replaces `file_version` with the fields above, and the
sidecar gains `sequence` (`index`, plus `cycle`, `cycle_position` and `pair_index` for a label cycle; `null`
for `capture`). Schema 1 sidecars' `file_version` was the exe's 16-bit fixed file version, i.e. the Unity
player's, cut.

### Perception

Responsibilities:

- Detect board boundaries and coordinate transforms.
- Detect and classify game objects.
- Read relevant text/UI values where feasible.
- Return observations with confidence and provenance.

Interface concept for the whole component (not built yet):

- `perceive(frame: Frame) -> Observation`

Keep classical CV, OCR and neural inference interchangeable behind this boundary.

#### Grid detection (implemented)

`src/tvw_solver/perception/` fits the grid the game draws in build modes. The evidence for every design choice
is [EXP-003](../experiments/experiment-log.md#-exp-003--grid-characterisation-and-lattice-detection-on-saved-pairs);
the image library is [ADR-005](decisions.md#-adr-005--image-processing-numpy-and-opencv-headless).

Interface (`perception/__init__.py`):

- `detect_grid(image, reference=None, config=None, *, image_path=None, reference_path=None)
  -> GridModel | GridNotFound`. `image` is an RGB `uint8` (or grey) numpy array. Without `reference` the
  method is `single-frame`; with one it is `pair-diff`: phase correlation first, refusing a weak peak
  (`not-same-view`) or a shift above `max_shift_px` (`camera-moved`) and correcting a smaller one by
  translation. Both polarities of the difference are tried, because capture labels do not say which frame has
  the lines (EXP-003); `grid_frame` reports the one that did.
- `cell_at(model, x, y) -> (u, v)`, `grid_coordinates(model, x, y) -> (u, v)` (continuous) and
  `cell_polygon(model, u, v) -> four (x, y) corners` in the order (u, v), (u+1, v), (u+1, v+1), (u, v+1).
- `GridDetectionConfig`: every threshold (frozen dataclass; `from_dict` refuses unknown keys). The HUD margins
  in it are calibration data for a 1440 x 1080 client area.
- `GridModel`: `homography` (3 x 3, grid (u, v, 1) to image pixels), `region` (convex hull of the matched
  crossings, image px) and `region_uv`, `confidence` (`points`, `inlier_ratio`, `rms_px`, `lines_u`, `lines_v`,
  `line_contrast`, `coverage`, `axis_angle_error_deg`, `neighbour_coverage`, `step_ratio`), `method`,
  `grid_frame`, `alignment`, and `provenance`
  (input paths and content hashes, the config, the solver version). The content hash is the capture sidecar's
  (`sha256:` over size and RGB bytes), so a model can be matched to its `tvw-recon` frame.
- `GridNotFound`: `reason` (`camera-moved`, `not-same-view`, `size-mismatch`, `no-line-families`,
  `too-few-candidates`, `no-spacing`, `no-lattice`, `below-threshold`), a `detail` sentence and the `measured`
  values. Any failed acceptance test gives `GridNotFound`; there is no fallback guess.

Pipeline (`grid.py`): dark-ridge filter (Hessian of a Gaussian) → the two strongest line directions → each
family's strength smoothed along its direction, their geometric mean peaking at crossings → crossing candidates
→ the step along each family from pairwise distances → breadth-first lattice growth from a seed with four
neighbours → RANSAC homography → rounds of predict, match and refit → a parity check that doubles a step
estimated at half the spacing → acceptance on points, lines per family, inlier ratio, RMS, neighbour
coverage, axis angle, line contrast and step ratio. Neighbour coverage (matched over the predicted points
whose 8 lattice neighbours are at least half matched) replaced hull coverage as the half-step guard in EXP-006:
hull coverage also counts crossings hidden by buildings, hills, clouds and locked ground, and fell to 0.49–0.58
on correct wide-zoom lattices. A half-step lattice scores 0 on neighbour coverage. The step ratio (longer over
shorter lattice step, at most 1.25) refuses a basis that mixes the line families, such as (u + v, v). It has the
same crossings, so no coverage test sees it. Hull coverage is still reported (`min_coverage` defaults to 0).
OpenCV calls are confined to `filters.py` (and drawing to `overlay.py`); the geometry
in `lattice.py` is pure numpy. Each run logs `grid_detect_start`, `grid_pair_alignment`, and `grid_found` or
`grid_not_found` events.

Grid coordinates: integer (u, v) are crossings and cell (u, v) is [u, u+1] x [v, v+1]. The lattice is only
defined up to an integer shift and the square's symmetries, so the canonical choice is: u runs along the line
family that goes down-right on screen, v along the one that goes up-right, both increasing towards screen +x,
and the smallest matched u and v are 0. The same board cell gets different (u, v) once the camera moves, and
nothing identifies cells in the game's own terms. In one frame the blue occupied cells sat on lattice cells
(EXP-003); that the lattice is the game's placement grid is otherwise unverified.

`tvw-detect grid <image> [--reference <frame>] [--config file.json] [--out DIR]` (`detect_cli.py`) prints the
model or the refusal as JSON, writes `<stem>.grid.json` (plus the raw frame's path) and, when found,
`<stem>.grid-overlay.png` into `--out` (default `experiments/annotations/`, git-ignored), and exits 0 when
found, 2 when not found, 1 on bad input.

#### Board calibration (implemented)

`perception/calibration.py` gives one board coordinate frame per session, so a cell keeps its (u, v) when the
camera pans or zooms. Evidence:
[EXP-004](../experiments/experiment-log.md#-exp-004--board-calibration-across-camera-moves) and
[EXP-005](../experiments/experiment-log.md#-exp-005--calibration-end-to-end-pan-zoom-ladder-and-terrain) and
[EXP-006](../experiments/experiment-log.md#-exp-006--calibration-on-build-mode-frames-pan-loop-zoom-ladder-and-terrain).
Every frame given to calibration must show the build-mode grid lines: a frame without them is refused with
`grid-not-found`, never placed from the scenery alone.

- `canonicalise(model, config=None) -> GridModel` fixes the axes from screen geometry alone: of the eight
  symmetries of the square lattice that keep the origin, the one with +u down-right and +v up-right at the
  centre of the board region, both at least `min_axis_margin_deg` from screen horizontal and vertical. The origin
  stays. `CanonicalAxesError` when no symmetry qualifies. `detect_grid` already returns canonical models (all 17
  grid frames in EXP-004); this makes it a checked property.
- `register(model_a, frame_a, model_b, frame_b, config=None) -> LatticeOffset | RegistrationFailed`. ORB
  features in both frames (HUD margins masked), Lowe's ratio test, a seeded OpenCV RANSAC homography for the
  screen motion. Each inlier match is mapped into both lattices; on the ground plane the two lattice coordinates
  of one point differ by the integer (du, dv). The rounded offsets are voted on; the result carries the evidence
  (`matches`, `inliers`, `votes`, the runner-up and its votes, `supporting`, the fractional offset and
  `margin_cells` to halfway, `residual_cells` and `residual_px` as medians over the inliers, the lattice-to-lattice
  `axis_matrix`, the screen homography). Refusal reasons: `axes-not-canonical`, `too-few-matches`,
  `no-screen-motion`, `too-few-inliers`, `axes-disagree` (the lattice-to-lattice map is not a translation, as
  for a rotated or mirrored lattice), `ambiguous-offset` (a split vote, or a median offset near halfway),
  `too-few-supporting`, `residual-too-high`. A repeating texture fails the ratio test, so it cannot vote.
- `screen_motion(gray_a, gray_b, config=None) -> ScreenMotion | RegistrationFailed` is registration's first
  stage on its own (features, ratio test, RANSAC, the `min_matches` and `min_inliers` gates): it needs no grid
  lines, so it measures whether two frames overlap enough before calibration is tried. `ScreenMotion` has the
  screen homography and the inlier point pairs. Under a pan the homography is only right near its inliers
  (parallax, EXP-005), so it is not used to carry a lattice into a frame without grid lines.
- `BoardCalibration(config, grid_config)`: board (u, v) are the canonical lattice coordinates of the reference,
  the first frame added that calibrates. `add_frame(frame, frame_id=, path=) -> FrameCalibration |
  CalibrationFailed` detects, canonicalises, and registers against the reference, then against the last frame
  that calibrated (so a camera can travel further than one view's overlap). `FrameCalibration` has the frame's
  `offset` (lattice − board), `board_to_screen(u, v)`, `screen_to_board(x, y)`, `board_cell_at(x, y)`,
  `board_cell_polygon(u, v)` and the registration evidence. `CalibrationFailed.reason` is `grid-not-found`,
  `axes-ambiguous`, `registration-failed` (with every attempt), `anchor-unavailable` or `duplicate-frame-id`.
  `retry_failed(images)` tries the `registration-failed` frames again, pass after pass, until a pass places
  none. Anchors are unchanged, so each newly placed frame opens the next, and a frame can be reached through
  frames added after it. A frame that is placed loses its failure record; logs `calibration_retry_pass`.
- `save(path)` / `load(path)` write and read the calibration profile (JSON, `kind: tvw-board-calibration`,
  schema 1): both configs, the reference, each frame's path, content hash, `board_to_screen`, lattice
  homography, offset and evidence, and the failures. After `load`, `add_frame` re-reads the anchor frames from
  their paths and refuses if their content hash changed. No transform is hard-coded.
- `CalibrationConfig`: every threshold (`from_dict` refuses unknown keys). The HUD margins and the count
  thresholds (`min_inliers`, `min_supporting`) are calibration data for a 1440 x 1080 frame and 4000 ORB
  features.
- `overlay.render_board_overlay(image, frame, stride=5)` draws the lattice in board coordinates and labels
  every cell whose u and v are multiples of `stride` with "u,v", so overlays of different frames can be
  compared by eye.

Feature matching lives in `filters.py` (`orb_features`, `match_descriptors`, `ransac_homography`), with the
other OpenCV calls. Events: `registration_found`, `registration_failed`, `calibration_frame_added`,
`calibration_failed`.

`tvw-detect calibrate <frames...> [--reference F] [--config grid.json] [--calibration-config cal.json]
[--no-retry] [--out DIR]` processes the reference first (default: the first frame listed), then the others in
order, then runs `retry_failed` unless `--no-retry`. It writes `calibration.json` and a
`<stem>.board-overlay.png` per placed frame into `--out`, prints a summary as JSON, and exits 0 when all frames
were placed, 2 when some were not (listed on stderr; an explicit reference that fails stops the run), 1 on bad
input, 64 on a usage error.

What is verified, and what is not:

- Verified on grid frames (EXP-004): frames at one camera position, and one real pan-and-zoom (pair 17, offset
  (6, 2) from four pairs, consistent under composition and with a landmark read by eye).
- Verified on grid frames (EXP-006): a zoom ladder of 16 steps, from a 55 px to a 15.6 px cell. Every adjacent
  pair registers, direct jumps reach 1.7–2.4x, and all 78 non-adjacent offsets equal the chain's. Pans combined
  with zooms also register (a middle-zoom pan frame against nine ladder steps, consistent with the chain; the
  wide pan's first frame against the widest step). So does a pan loop's return frame against its start (offset
  (3, 0), residual 0.057 cells). Board labels sit on the same ground across all of these (overlay crops).
  Detection holds at the widest zoom.
- Verified without grid lines, screen motion only (EXP-005): adjacent zoom steps register over most of the
  zoom range, and same-zoom pan steps of about 410–700 px registered with 36–67% of the search area in common.
- Refused, as designed (EXP-006): same-zoom pan steps of 500–800 px whose matches sit on buildings. The
  features move 1–2% further than the ground (parallax; inference), which puts the median offset error at
  0.16–0.33 cells, over the 0.15 limit. Their votes composed correctly wherever a check existed, but the error
  grows with the step. Also refused: pairs matched on town nameplates and resource badges across a zoom (they
  shrink less than the ground: `axes-disagree`), and zooming in from a much wider anchor (registration is not
  symmetric: 5 → 13 passes, 13 → 5 does not).
- Not verified: chained offsets around a closed same-zoom loop (long steps refused, and four loop frames
  refused by detection), a sub-cell nudge (not captured), and detection at the closest zoom steps (pitch about
  67–180 px: the step estimate fails) and over locked ground (a padlock icon tiled over the grid), hills or
  clouds. At the widest zoom, views with hills fit with RMS 1.05–1.11 px against 1.2: little margin.
- Camera rotation: the user reports the game has none (pan by right-drag or the arrow keys, zoom with the
  wheel). `canonicalise` and the `axes-disagree` check still refuse a rotated lattice, as a safety check.
- A frame's homography is one plane. On terraces the game draws its grid higher or lower, and those crossings
  are off it (EXP-008, below). One frame in EXP-006/007, `pan-001`, was fitted partly on terrace crossings: its
  homography is off by up to 3.9 px (0.25 cells) against a fit on its flat ground alone.

#### Terrain offsets (measured; per-cell geometry not built yet)

`perception/terrain.py` measures where the game's grid crossings sit against a frame's flat homography.
Evidence: [EXP-008](../experiments/experiment-log.md#-exp-008--terrain-offsets-of-the-games-grid-against-the-flat-homography).

- `fit_camera(homography, principal_point) -> CameraFit | None`: the pinhole camera behind a board homography
  (square pixels, given principal point; the u and v axes must be orthogonal in camera space, which fixes the
  focal length). `CameraFit.project(u, v, z)` adds a height in cell lengths, positive towards the camera. On
  every EXP-006/007 frame with the client-area centre as principal point: focal length 4069–4130 px, elevation
  54.7–54.8 degrees at every zoom step.
- `crossing_points(score, level)` lists the crossing-score maxima (`grid.crossing_score`, the detector's own
  steps 2–4); `plane_patches(points, weights, homography)` groups crossings one board step apart that share a
  lattice phase; `fit_patch_height(patch, camera)` tries integer relabellings and fits one height each, and
  returns the best with the runner-up's residual (a screen offset alone is ambiguous by about two cells of
  height); `vertex_heights` gives each crossing's own vertex and height.
- Not used by calibration or classification yet: the per-cell geometry task builds on it.

#### Cell classification (implemented)

`perception/cells.py` turns object and tile detection into per-cell classification on a calibrated frame. Evidence:
[EXP-007](../experiments/experiment-log.md#-exp-007--cell-classification-on-the-calibrated-grid). Classical CV only:
numpy and OpenCV (ADR-005), no new dependency.

- Classes are named by appearance, not by game meaning: `plain-ground`, `padlock-tile`, `red-tile`, `dark-terrain`,
  `object`, plus the output `unknown`. Deferred: hatched tiles, track (none in the frames), roads, water, clouds and
  the resource badges. Label files mark such cells `other`, and the classifier should report them as unknown.
  The class catalogue, with the candidates still to add, is [cell-classes.md](cell-classes.md).
- `candidate_cells(frame, config)`: board cells whose whole polygon lies inside the frame minus the HUD margins, and
  that are at least `min_cell_px` across on screen.
- `cell_patches` resamples each cell through the board-to-screen homography to a `patch_size` square, leaving out an
  `inset` band at the edges (grid lines, neighbours). `patch_features` measures seven features (`FEATURES`): mean
  L\*, a\*, b\*, the standard deviation of L\* and of chroma, the mean Sobel gradient of L\*, and the 10–90
  percentile range of L\*.
- `CellModel`: one diagonal Gaussian per class (means, standard deviations with a per-feature floor `std_floor`),
  fitted by `fit_cell_model` on labelled cells. `trained_on` lists the label files and content hashes, and
  `model_id` is a hash of the model. The packaged `cell_model.json` (`default_model()`) is the fit on the EXP-007
  train split.
- `classify_cells(image, frame, model, config) -> CellClassification`: per cell an observation with (u, v), `label`
  (a class or `unknown`), `best_class`, `confidence` (posterior over the classes, tempered by `temperature`),
  `distance` (squared standardised distance to the best class), the polygon, the features and `unknown_reason`
  (`low-confidence` below `min_confidence`, `far-from-classes` beyond `max_distance`). Provenance: frame id, image
  path and content hash (checked against the calibration), calibration reference (profile, offset, anchor),
  detector version, model id, features, config, solver version. Logs `cells_classified`.
- `CellClassifierConfig`: every threshold (`from_dict` refuses unknown keys). The margins are calibration data for
  1440 x 1080. The decision thresholds were chosen by leave-one-frame-out on the train split only.
- `cell_labels.py`: the label format (`tvw-cell-labels`, schema 2: frame id, image and content hash, calibration
  profile and frame, split, labeller, review status, date, cells as {u, v, terrain, slope?, flags, ignore?} in board
  coordinates; terrain, flags and `ignore` are described in [cell-classes.md](cell-classes.md)). Schema 1 files
  (one `class` per cell) still load through `tile_of_class` and are written back as schema 2. Also
  `fit_from_labels`, `evaluate` (the cells-1 class view: confusion matrix; per-class precision and recall, where an
  unknown prediction is a miss for recall and not counted for precision; unknown rate; wrong rate) and
  `evaluate_axes` (the same predictions on the tile axes: the five detector classes read as ground, unknown
  terrain, locked, blocked and ignore, each axis scored one against the rest).
- `overlay.render_cell_overlay` tints each cell by class (unknown: outline only) and writes the tag and confidence
  where a cell is at least 28 px across.

`tvw-detect cells <image> [--calibration profile.json] [--config grid.json] [--calibration-config cal.json]
[--cell-config cells.json] [--model model.json] [--out DIR]` finds the frame in the profile by content hash, else
registers it against the profile's anchors. Without a profile it calibrates the frame alone, so board (u, v) is
then that frame's own canonical lattice. It writes `<stem>.cells.json` and `<stem>.cells-overlay.png` and exits 0
when classified, 2 when the frame did not calibrate, 1 on bad input and 64 on a usage error. `tvw-detect cells-fit
<labels...> [--split train]` writes a model, and `tvw-detect cells-eval <labels...> [--split test] [--model M]`
prints the measures overall and per frame (the class view under `overall` and `per_frame`, the tile view under
`tiles`). Paths in label files are relative to `--root` (default: the current
folder).

What is verified, and what is not (EXP-007):

- On the held-out frames, `plain-ground` and `padlock-tile` are reliable (recall 0.99 and 0.96, precision 1.00 and
  0.92). `object` is never confused with another class when it is claimed (precision 1.00), but is found in only
  42% of object cells. `dark-terrain` is poor (recall 0.23, precision 0.20): dark hills, night-time buildings and a
  dark ridge inside the padlock area look alike in these features.
- Three of the four test frames see the same board area as the train frames at another zoom or position. Only
  `pan-mid-009` is a separate area. The labels were made by an agent and are not reviewed.
- One level, night-time lighting, one resolution. Nothing here says what a class means in the game.

#### Board map

`perception/board_map.py` keeps one record per board cell of a session: the file `tvw-board-map`, schema 3, keyed
by board (u, v) in one calibration profile. It records the profile path, the detector (version, model id, config)
and the source frames (frame id, image, content hash, label file, whether detected). Each cell has `terrain`,
`flags` and `ignore` (the tile axes of [cell-classes.md](cell-classes.md)), a `hill` attribute
`{slope: unknown | u+ | u- | v+ | v-}` present only on a hill, `notes`, `validated`, a source per axis and for the
hill (`detector`, `human`, `both`) and its per-frame evidence: each frame's label as a tile (if labelled) and the
detector's raw cells-1 label and confidence. Schema 1 maps (one `class` per cell) load through the same mapping as
label files. Loading refuses unknown keys, terrains, flags, slopes and sources, duplicate cells or frames, and
evidence from a frame the map does not list.

- `build_board_map(root, profile, label_files, detect=True, existing=None)` checks each label file names the profile
  and the profile frame's content hash, runs `classify_cells` on each frame through its `FrameCalibration`, and
  calls `merge_board_map`, which needs no files.
- Precedence: a validated cell keeps its tile; then a person's edit of an axis of the map (`BoardMap.edit`); then
  the labels (unanimous labels give the tile, labels that differ give the blank tile: unknown terrain, no flag);
  then the detector's known labels, the same way. Rebuilding with `existing` keeps validated cells, map edits, hill
  attributes and notes, and replaces the evidence. A label file counts as `human` whoever made it: the EXP-007
  labels were made by an agent and are not reviewed yet.

#### Overlay geometry (per-cell corners)

`perception/cell_geometry.py` says where each board cell is drawn in a frame, so the studio's overlay sits on the
picture around hills, cliffs and water (EXP-008). **It is overlay geometry only, not a game rule:** a height says
where the game draws its grid lines, never which level a cell is on, whether it is passable or whether a build is
valid there. Those are found out live in the game, and nothing downstream may read a height as one.

- Every cell holds its own 4 corners. Each corner is a 3-D board point (u + du, v + dv, h), h in cell lengths
  towards the camera, projected through the frame's pinhole camera (`terrain.fit_camera` on the frame's ground
  homography, refitted on its flat crossings only). One edit therefore applies to every frame of the session.
- A **linked** corner (the default) takes the value of the shared vertex table, keyed by board vertex, so the
  neighbours' matching corners move together and a terrace cluster moves as one. An **unlinked** corner holds its own
  point and distorts only its cell. A cliff is a cell like any other, drawn stretched between its neighbours. A
  per-frame 2-D **nudge** (human only) moves one point in one frame.
- The detector fills the vertex table: per frame, the crossing patches of `terrain.py`, each patch's height snapped
  to 0.5 when the fit is clear (RMS at most 1 px, the next-best relabelling at least twice worse); a vertex is known
  when every frame that reads it clearly agrees. Unknown vertices are interpolated from known ones where enclosed
  along u or v, else drawn flat, and flagged unknown.
- The board map (schema 3) stores the vertex table (`vertices`), each cell's unlinked corners (`corners`, only when
  one is unlinked) and the `nudges`. A rebuild keeps human vertices, every cell's corners and the nudges, and
  measures the detector vertices again.
- Conflicts are kept in the evidence, never resolved silently: `CellRecord.conflicts()` reports `labels` (frames'
  labels differ), `detector` (the detector's known labels differ between frames) and `label-detector` (a known
  detector label is not the label's tile). A label and a detector label agree when the label is the tile the
  detector label stands for, or the detector says `unknown` and the classifier has no class for the tile (hill,
  cliff, water, a flagged ground, the blank tile).
- `hill` is user-reported and unverified ([cell-classes.md](cell-classes.md)): only a person sets it.

`tvw-detect board-map <profile> [labels...] [--root DIR] [--no-detect] [--frame ID] [--existing map.json] --out
map.json` writes a map and prints its summary. On the EXP-007 session (seven label files, eight frames) the labels
alone cover 546 cells. Under schema 1 they differed at one, (23, 5): `other` in `zoom-ladder-009`,
`dark-terrain` in `zoom-ladder-013`; both load as the blank tile, so under the tile mapping they agree. With the
detector the map has 5653 cells, 496 where labels and detector agree, and 66 with a conflict (35 between the
detector's frames, 37 between a label and the detector).

#### Studio (scaffold)

`tvw_solver.studio` is a local web GUI over perception, to label cells, cross-check the board map and tune
detector configs ([ADR-006](decisions.md), contract in [studio-api.md](studio-api.md)). It is a FastAPI app
behind the optional `gui` extra, served on 127.0.0.1 by `tvw-studio`, with plain-JS static files. It reuses
`tvw_solver.perception` and holds no perception logic.

### State and mapping

Responsibilities:

- Convert observations into a world model.
- Maintain static map geometry and dynamic game state separately.
- Represent rail connectivity as a graph when supported by game mechanics.
- Track unknown or uncertain cells explicitly.

Possible entities:

- `LevelState`
- `Board`
- `Cell` or `Position`
- `Station`
- `TrackSegment`
- `Train`
- `Cargo`
- `Objective`
- `ResourceState`
- `ObservationConfidence`

Do not finalise these schemas until actual game mechanics are inspected.

### Planning

Responsibilities:

- Validate candidate actions and network configurations.
- Search for feasible solutions.
- Optimise against configurable criteria.
- Return an ordered plan and predicted state transitions.

Candidate techniques:

- BFS/Dijkstra/A* for pathfinding.
- Minimum spanning tree or Steiner-tree approximations where appropriate.
- Constraint programming or mixed-integer optimisation for network design.
- Time-expanded graphs or scheduling methods for dynamic train conflicts.
- Heuristics and learned policies only when baselines expose a meaningful gap.

> [!NOTE]
> The correct formulation depends on the game's actual rules. A simple shortest-path problem may not capture track
> construction costs, shared segments, timing or operational constraints.

### Control

Responsibilities:

- Convert abstract actions into input events.
- Calibrate board coordinates to screen coordinates.
- Support action pacing, retries and cancellation.
- Avoid issuing the next action until the previous action is verified where required.

Abstract action examples (not confirmed game controls):

- Select tool
- Select tile/position
- Build or remove connection
- Confirm dialog
- Pause/resume

### Verification

Responsibilities:

- Compare expected and observed state.
- Detect failed or partial actions.
- Validate objective completion and constraints.
- Emit structured success/failure evidence.

### Learning and data

Responsibilities:

- Store labelled screenshots and state annotations.
- Version datasets and models.
- Record training/evaluation splits.
- Compare learned methods against deterministic baselines.

## 📁 Suggested repository layout

```text
train-valley-world-solver/
├── AGENTS.md
├── CLAUDE.md
├── README.md
├── TODO.md
├── tasks.toml
├── pyproject.toml
├── config/
│   └── criteria.example.yaml
├── docs/
│   ├── project-context.md
│   ├── architecture.md
│   ├── roadmap.md
│   └── decisions.md
├── experiments/
│   └── experiment-log.md
├── src/
│   └── tvw_solver/
│       ├── capture/
│       ├── perception/
│       ├── state/
│       ├── mapping/
│       ├── planning/
│       ├── control/
│       ├── verification/
│       ├── learning/
│       └── evaluation/
└── tests/
    ├── unit/
    └── integration/
```

## 📐 Architectural principles

- Keep game-specific assumptions at the edges and in documented rule models.
- Use typed data contracts between components.
- Make perception and planning runnable offline from saved observations.
- Make the executor replaceable and independently testable.
- Store raw screenshots alongside derived annotations when practical.
- Keep the first working vertical slice small: one level, one objective, one verified action sequence.
