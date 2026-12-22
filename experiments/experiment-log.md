[← Back to README](../README.md)

# 🧪 Experiment log

Use one entry per experiment. Keep failed experiments; they are useful evidence.

## 📋 Entry template

### EXP-XXX — Short title

- **Date:**
- **Game version:**
- **Level / scenario:**
- **Environment:** Windows version, resolution, scaling, graphics settings
- **Question / hypothesis:**
- **Setup:**
- **Procedure:**
- **Observed result:**
- **Screenshots / artefacts:**
- **Conclusion:**
- **Follow-up:**

---

## 🔍 EXP-001 — Initial reconnaissance

- **Status:** First observation session done. It left gaps: see [Screens not yet captured](#screens-not-yet-captured).
- **Date:** 2026-12-20, 11:54–12:14 local time (UTC+11). Frames are timestamped in UTC (`20261220T01…Z`).
- **Game version:** unknown. The executable is a Unity player: its version resource reads FileVersion
  `2022.3.49.5090843` and ProductVersion `2022.3.49f1 (4dae1bb8668d)`, with an empty ProductName and CompanyName
  (read from the file with PowerShell `VersionInfo`). That is the Unity engine version, not the game's. The
  sidecars record `environment.game.file_version` as `2022.3.49.44571`, the fixed-size version field, where the
  last part is 16 bits wide (5090843 mod 65536 = 44571). Steam install:
  `C:\Program Files (x86)\Steam\steamapps\common\Train Valley World\Train Valley World.exe`.
- **Level / scenario:** one level with a "HOLLYWOOD" sign in the scenery, start date January 1915, start money
  264,000 ([05](evidence/exp-001/05-level-hud-objective-tooltip.png)). The level's name and how it was chosen were
  not captured.
- **Environment:**
  - Windows 11 Pro 10.0.26300.
  - Two monitors, each 3440 x 1440 at 96 DPI (100% scaling), primary at x 0..3440, second at x -3440..0. The
    process is per-monitor DPI-aware (`tvw-recon env` and every sidecar).
  - Game window: user-reported as **windowed on the primary monitor**. The sidecars confirm it: the window frame
    is 1442 x 1112 at (500, 123), the client area is 1440 x 1080 at (501, 154), so there is an OS title bar
    about 31 px tall, and the window lies inside the primary monitor (e.g.
    [05](evidence/exp-001/05-level-hud-objective-tooltip.json)).
  - In-game graphics settings, as displayed ([02](evidence/exp-001/02-settings-graphics.png)): Window Mode
    "Exclusive fullscreen", Display "LG ULTRAGEAR", Resolution "3440 x 1440 @ 143.92Hz", MSAA2x, VSync "Every
    frame (143 FPS)", Interface Scale slider with no number shown. **These do not match the observed windowed
    1440 x 1080 client area.** Perhaps the settings were changed but not applied (uncertain). The frame-rate
    counter in the frames reads about 142–144 FPS.
  - Window title "Train Valley World" and process name "Train Valley World" (pid 3532), both confirmed.
  - `tvw-recon` from solver 0.0.0, capture backend mss 10.2.0, Python 3.12.16.
- **Question / hypothesis:** What are the game's board representation, available player actions and level success
  conditions?
- **Setup:** the user played the game by hand while an agent sent no input of any kind to the game (no keys,
  clicks or window changes). It only ran `tvw-recon env` and `tvw-recon capture`. `--allow-background` was not
  used, so every saved frame was taken with the game in the foreground.
- **Procedure:**
  1. `tvw-recon env --window-title "Train Valley World"` at 11:53. The game was minimised then, so the window was
     not found and the `game` block was all `"unknown"`.
  2. Run 1, 11:54:13–11:57:13: `tvw-recon capture --window-title "Train Valley World" --label auto --session
     exp-001` every 5 s. 37 attempts, 0 saved: every attempt failed with `no visible window title contains 'Train
     Valley World'`. The window was minimised and reported as DWM-cloaked. The loop stopped on its rule of no
     success for 3 minutes after at least 30 attempts.
  3. Run 2, 12:03:07–12:14:02: the same command every 5 s, after the user restored the game. 132 attempts,
     **20 saved**, 112 refused with `window 'Train Valley World' is not in the foreground`, and no stale, blank or
     wrong-size refusals. Frames were saved 12:03:17–12:04:42 and 12:08:52–12:08:57. The loop stopped on its rule
     of no success for 5 minutes. 40 files (20 PNG + 20 JSON), 25.7 MB.
  4. Contact sheets of all frames (built with the standard library only) were reviewed. Consecutive frames were
     compared by eye, and money values were read from the HUD. Grid spacing was measured from luminance profiles
     of [09](evidence/exp-001/09-track-removed-refund-grid-on.png) (grid on) against
     [08](evidence/exp-001/08-track-before-removal-grid-off.png) (grid off, same camera position).
- **Observed result:** 12 key frames are curated with a per-frame list of what each confirms in
  [evidence/exp-001/index.md](evidence/exp-001/index.md). In summary:
  - **Screens seen:** in-level game menu ([01](evidence/exp-001/01-in-level-game-menu.png)), Settings Graphics
    and Controls tabs ([02](evidence/exp-001/02-settings-graphics.png),
    [03](evidence/exp-001/03-settings-controls.png)), loading screen with a tip
    ([04](evidence/exp-001/04-loading-screen.png)), in-level play view with HUD
    ([05](evidence/exp-001/05-level-hud-objective-tooltip.png)), building views with grid lines (06, 07, 09, 11),
    train management panel ([10](evidence/exp-001/10-train-management-panel.png)).
  - **Action sequence the player performed, inferred from consecutive frames:** opened the game menu, then
    Settings (Graphics, then Controls). A loading screen followed, then the level at start state (264,000, no
    track). Probably Restart; the click itself was not seen. Then: placed a station at the paper mill (06),
    laid track (07), removed part of the bend (08 → 09), added a train with an order to load paper at "San
    Fernando - Paper mill" (10). The train was not seen moving.
  - **Money changes**, each read from the HUD of consecutive frames:

    | Change | From → to | Floating label | Evidence |
    |---|---|---|---|
    | Station placed | 264,000 → 254,000 | "-10,000" | 05 → 06 |
    | Track laid (one or more pieces) | 254,000 → 209,500 | "-41,000" (only one label seen) | 06 → 07 |
    | Part of a track bend removed | 209,500 → 209,750 | "+250" | 08 → 09 |
    | Train added | 209,750 → 179,750 | fading "30,000" | 09 → 10 |

    The track change (44,500) is more than the one label seen (41,000). Either another piece was laid between
    captures or there is another cost. Uncertain.
  - **Grid overlay:** see [Grid overlay](#grid-overlay).
- **Screenshots / artefacts:** curated frames and sidecars in [evidence/exp-001/](evidence/exp-001/index.md). All
  20 frames are in the git-ignored `experiments/recon/exp-001/` of the worktree that recorded them (not
  committed).
- **Conclusion:** the play view is a fixed-perspective 3D scene. While building, the game draws a diamond grid,
  and track and stations occupy grid cells ([11](evidence/exp-001/11-occupied-cells-highlighted-grid-on.png)).
  That supports a grid-based board model (unknown 1), but only from this one level, one zoom and one camera
  position. Building actions cost money and show a floating amount, which is a candidate completion signal.
  Removing track refunded a little. The objectives are on screen as text. Results screens, train movement,
  camera control and pause semantics were not observed.
- **Follow-up:**
  - Capture deliberate grid-on/grid-off pairs at a fixed camera position for each building mode (station,
    track, bridge, signal), and again at a second zoom level. Measure cell size against screen position.
  - Take the screens listed under [Screens not yet captured](#screens-not-yet-captured), with deliberate single
    captures (`--label <screen> --delay 5`) rather than the 5 s loop.
  - Resolve the Settings vs actual window-mode mismatch: after the session, record what the game actually runs
    in, and whether the settings were unapplied.
  - Find the real game version (in-game menu, Steam build ID). The executable's version is Unity's.
  - `tvw-recon` issues found, not fixed here:
    1. A minimised game window is reported as DWM-cloaked, and `find_window` drops cloaked windows before
       anything checks for minimised. So the user gets `no visible window title contains 'Train Valley World'`
       instead of the typed `WindowMinimisedError` (run 1).
    2. `tvw-recon env` reads the game version only through a found window. With the game minimised it returned
       `"unknown"` for title, path and version, although the process (and its executable path) was running. It
       could fall back to finding the process.
    3. `environment.game.file_version` is the Unity player's version, not the game's. It also comes from the
       fixed-size version field, so it reads `2022.3.49.44571` where the file's version string is
       `2022.3.49.5090843`.

#### Key unknowns

Status of the ten key unknowns in [project-context.md](../docs/project-context.md), from this session only.

| # | Unknown | Status | Evidence and notes |
|---|---|---|---|
| 1 | Grid-based, freeform or both? | Partially observed | A diamond grid is drawn while building ([06](evidence/exp-001/06-station-placed-grid-on.png), [07](evidence/exp-001/07-track-built-cost-label-grid-on.png), [09](evidence/exp-001/09-track-removed-refund-grid-on.png), [11](evidence/exp-001/11-occupied-cells-highlighted-grid-on.png)), and track and station occupy highlighted grid cells (11). Whether every placement snaps to cells, and how curves map to cells, is unknown. |
| 2 | Player actions and how they are triggered | Partially observed | Seen: place a station (06), lay track (07), remove track (08 → 09), add a train and give it an order (10). Exactly how each was triggered (clicks, drags) was not seen. Toolbar: 5 icons, the first labelled "Station building mode" ([12](evidence/exp-001/12-station-mode-tooltip-grid-off.png)). The others are unlabelled in the frames. Key bindings as displayed in Settings ([03](evidence/exp-001/03-settings-controls.png)) are listed in the index. None was tested. |
| 3 | Reversibility and costs | Partially observed | Station -10,000, track -41,000 label (44,500 total change), removal +250, train 30,000 (table above). Removal is possible but refunds far less than the cost (one sample). No undo was seen. The game menu has Restart, Save, Quick Save and Load ([01](evidence/exp-001/01-in-level-game-menu.png)). |
| 4 | Stations, destinations, cargo, schedules | Partially observed | Industries show resource icons with in/out arrows ([05](evidence/exp-001/05-level-hud-objective-tooltip.png)). After the station was built, the paper mill shows "0/15" (06). A train has orders, e.g. "San Fernando - Paper mill / Paper / Load", plus speed "41 mph" and "7.5 mph/s" (10). The loading-screen tip says hovering an industry or city shows dotted lines for resource flows ([04](evidence/exp-001/04-loading-screen.png)); not observed in play. |
| 5 | Win/fail conditions and scoring | Partially observed | Objectives on screen: "Before Jan 1927", "Deliver 110 or more Film" (0 of 110), and a "#" objective "0 of 6" whose text was not captured. Each has a star; a purple medal shows "0" (05). What the stars and medal mean, the fail conditions and the results screen are unknown. |
| 6 | Camera pan/zoom; full observability | Still unknown | Every in-level frame has the same camera position. The view is a perspective 3D scene: grid rows get taller lower on the screen ([Grid overlay](#grid-overlay)). A padlock region lies at the bottom right (09, 11). Whether the board extends beyond the view is unknown. |
| 7 | Level-specific mechanics | Still unknown | One level only. The padlock region and the red cells near buildings and hills while building (06, 07) may be special terrain; unknown. |
| 8 | Can the game be paused? | Partially observed | Settings shows Pause = Space and Speed 1x/2x/4x = Z/X/C ([03](evidence/exp-001/03-settings-controls.png)). The pause speed button is highlighted in most in-level frames, and the date stayed "January 1915" in every frame over about 6 minutes, while building went ahead (06, 07, 09). So building appears possible while paused (inference). The play button is highlighted in [10](evidence/exp-001/10-train-management-panel.png), but within 5 s no date change was visible. |
| 9 | Reliable sign that an action completed | Partially observed | Each building action was followed within one 5 s interval by a floating money label and a changed money counter (06, 07, 09, 10). An explosion-like effect followed a removal (`20261220T010426.925Z-auto`, recon only). How long these signals last, and what a rejected action looks like, are unknown. |
| 10 | Resolutions, UI scales, versions | Partially observed | One configuration seen: 1440 x 1080 client, windowed, 100% Windows scaling, on a 3440 x 1440 monitor. The in-game settings disagree (02). Game version unknown (see above). |

#### Grid overlay

The user reports that grid lines appear while building track, bridges or stations, and thinks they are the main
thing to detect. What the frames show:

- **When the grid lines appear:** confirmed visible in [06](evidence/exp-001/06-station-placed-grid-on.png),
  [07](evidence/exp-001/07-track-built-cost-label-grid-on.png),
  [09](evidence/exp-001/09-track-removed-refund-grid-on.png) and
  [11](evidence/exp-001/11-occupied-cells-highlighted-grid-on.png); confirmed absent in
  [05](evidence/exp-001/05-level-hud-objective-tooltip.png), [08](evidence/exp-001/08-track-before-removal-grid-off.png)
  and [12](evidence/exp-001/12-station-mode-tooltip-grid-off.png). Which tool was active in each frame was not
  visible, so the link to particular building modes (track, bridge, station) is **user-reported only**. Bridges
  were not built in any frame. In 08 part of the track is tinted red with no grid lines, so the grid lines do not
  appear in every editing state.
- **Shape:** confirmed a lattice of diamonds: the lines run diagonally on screen, crossing in small "+" marks (09,
  11).
- **Cell size at this zoom** (measured from 09, approximate): about 19–20 px horizontally between columns of
  crossings, so a diamond is about 37–39 px wide. The vertical spacing between rows of crossings grows down the
  screen: about 14 px near y ≈ 225, 16 px near y ≈ 550 and 18 px near y ≈ 890. So diamonds are about 28–36 px
  tall. That height-to-width ratio is not the 1:2 of a standard isometric projection. Square cells seen through a
  tilted perspective camera would fit (inference): a detector must not assume a constant cell size in screen
  space.
- **Colour and contrast:** confirmed thin dark lines of low contrast. Over x 840–1200, y 460–640 the mean
  luminance of 09 is only 1.3 levels (of 255) below 08. More visible than the lines is how the whole scene's
  shading changes in grid mode: hills are drawn dark, terrain shows flat hatched tiles, and some cells are tinted
  red (compare 05 with 06, or 08 with 09). In 11 the occupied cells are filled solid blue.
- **Coverage:** confirmed over all open ground in view, including the padlock region at the bottom right (09,
  11). The lines are not clearly visible over the dark hills. Beyond the visible area is unknown, because the
  camera never moved.

#### Screens not yet captured

There is no frame of the following, often because a screen came and went between 5 s captures or while the game
was not in the foreground:

- the title / main menu at launch, and level or map selection
- a pause overlay, if pausing shows one (only the highlighted pause button was seen)
- a results screen: level won, level failed, or objective progress screens
- a moving train, a delivery and a change in an objective counter
- bridge building and signal placing (the user reports the grid shows for bridges too)
- tooltips for toolbar icons 2–5, the "0 of 6" objective, the purple medal and the top-left "0" counter
- the hover dotted lines that the loading-screen tip describes
- Settings: the Gameplay and Sound tabs, and the Controls list below "Signal placing mode"
- camera pan and zoom, and the level at a second zoom level
- a rejected action (e.g. track that cannot be placed)

#### Recording

- **Recording:** use `tvw-recon` (`.venv\Scripts\tvw-recon` on Windows). Check the environment first (every
  sidecar records it too), then capture each screen with a label saying what it shows:

  ```powershell
  tvw-recon env --window-title "<game window title>"
  tvw-recon capture --window-title "<game window title>" --label main-menu --delay 5
  tvw-recon capture --window-title "<game window title>" --label level-01-start --delay 5 --session exp-001
  ```

  `--delay` gives time to bring the game to the front: the capture is refused if the game isn't in the
  foreground. Each capture writes `<UTC timestamp>-<label>.png` and a `.json` sidecar into
  `experiments/recon/<session>/` (default session: today's UTC date). That folder is git-ignored: reference the
  files from this entry, and commit chosen screenshots elsewhere deliberately. The window title
  `Train Valley World` was confirmed in this session. The sidecar's `environment.game.file_version` is read from the game
  executable, or is `"unknown"`.

---

## 🧩 EXP-002 — Grid-on/grid-off pairs

- **Status:** Captured. Not analysed here; the grid-detection spike (EXP-003) uses these frames.
- **Date:** 2026-12-20, 01:46:39–01:49:36 UTC.
- **Game version:** Steam build 16681853 (app 2244470), from `tvw-recon env`'s appmanifest reading. The in-game
  version is still not captured.
- **Level / scenario:** the same session as EXP-001's level is assumed but not confirmed.
- **Environment:** as EXP-001: Windows 11 Pro 10.0.26300, primary monitor 3440 x 1440 at 100% scaling. Same
  1440 x 1080 client area, though the window had moved to (229, 63) (sidecars).
- **Question / hypothesis:** the grid lines the game draws in build modes (user-reported, partly seen in EXP-001)
  can anchor board detection if a frame without them is available at the same camera position.
- **Setup:** `tvw-recon hotkey --labels grid-off,grid-on`. Ctrl+Alt+S alternates the label and records
  `sequence.pair_index` in each sidecar.
- **Procedure:** the user pressed the hotkey with no build tool selected, entered a build mode, and pressed it
  again, at several camera positions.
- **Observed result:** 18 grid-off and 17 grid-on frames (17 complete pairs, `grid-off-018` unpaired), 1440 x 1080,
  about 50 MB in all. Pair intervals were 1.5–17.8 s. Whether the camera stayed still within each pair, and which
  build mode each grid-on frame used, was not recorded.
- **Screenshots / artefacts:** six pairs in [evidence/exp-002](evidence/exp-002/index.md). The rest stay in the
  git-ignored `experiments/recon/2026-12-20/` on the capture machine.
- **Conclusion:** enough paired data to start grid detection offline.
- **Follow-up:** EXP-003 measures, per pair, whether the camera moved and how strong the grid signal is.
  Record the build mode in the label next time (for example `--labels grid-off,grid-on-track`).

---

## 📐 EXP-003 — Grid characterisation and lattice detection on saved pairs

- **Status:** Done. The detector (`tvw-detect grid`, [architecture.md](../docs/architecture.md#perception)) is
  built on these findings; results on all 17 pairs are below.
- **Date:** 2026-12-20. Offline: no input was sent to the game and nothing was captured.
- **Game version:** Steam build 16681853 (from EXP-002's sidecars). In-game version unknown.
- **Level / scenario:** the EXP-002 frames: a night-time level with "Las Vegas" (pairs 1–12 and 13's
  grid-off frame) and a "HOLLYWOOD" sign (pairs 16–17) in view. Whether that is one level or EXP-001's is not confirmed.
- **Environment:** frames are the 1440 x 1080 client area, Windows 11 Pro 10.0.26300, 100% scaling (sidecars).
  Analysis: Python 3.12.16, numpy 2.5.5, opencv-python-headless 5.1.0.95 (ADR-005), solver 0.1.0, default
  `GridDetectionConfig` (every threshold is in the JSON `provenance.config` that `tvw-detect` writes).
- **Question / hypothesis:** Did the camera stay still within each pair? What do the grid lines look like (line
  families, perspective, pitch, contrast)? What else changes between the frames? Can a lattice be fitted
  reliably, from a pair or from one frame?
- **Setup:** the 35 frames (17 complete pairs) in the git-ignored `experiments/recon/2026-12-20/`, six pairs of
  which are committed in [evidence/exp-002](evidence/exp-002/index.md). Scratch scripts called the functions in
  `tvw_solver.perception`; the detection columns below are reproducible with `tvw-detect grid <frame>` and
  `tvw-detect grid <grid-on> --reference <grid-off>` on the same frames.
- **Procedure:**
  1. Camera motion: phase correlation (`cv2.phaseCorrelate`, Hanning window) between the grey grid-off and
     grid-on frames of each pair, raw and band-passed (Gaussian 1–4 px and 3–20 px differences). The three gave
     the same shifts to 0.02 px, so the table gives the raw one.
  2. Difference statistics inside the search area (frame minus an 80 px top and bottom and 100 px left and right
     margin, which holds the HUD rows and toolbars): mean |grid-on − grid-off| and the share of pixels that
     changed by more than 10 grey levels.
  3. Line orientation: strength-weighted histogram of dark-ridge directions (Hessian of a Gaussian, σ = 1 px).
  4. Looked at 2x crops of every one of the 34 frames to record by eye whether the thin grid lines are drawn.
  5. Fitted the lattice (method in [architecture.md](../docs/architecture.md#perception)) on each frame alone and
     on each pair, and compared the fitted homographies: affine against projective residuals, step length per
     screen band, and agreement between lattices fitted to different frames of one camera position.
- **Observed result:**

  **The labels do not say which frame shows the grid.** By eye, grid lines are drawn in 17 of the 34 frames, and
  that set does not follow the `grid-off`/`grid-on` labels: in pairs 1, 2 and 6 only the `grid-off` frame has
  them, in pairs 3, 4, 5, 7, 8 and 17 both frames do, in pairs 9–15 neither does, and only pair 16 matches its
  labels ([crops of the committed pairs](evidence/exp-003/committed-pairs-grid-visibility-crops.png)). Pair 4's
  `grid-off` frame shows a track being laid, with its cost label, so a build mode was active in a frame labelled
  grid-off. Pair 16's `grid-on` frame has the "Track building mode" tooltip. In pair 10's `grid-off` frame a
  pink track preview is drawn with no grid lines, so a track preview does not imply grid lines (one frame).
  The detector therefore takes no label at face value: in a pair it tries both polarities and reports which
  frame had the lines (`grid_frame`).

  **Camera motion.** In 15 pairs the phase-correlation shift is at most 0.04 px with a peak of 0.81–1.00: the
  camera did not move. In pairs 13 and 17 the peak is 0.04 and 0.11 and the frames show different views (pair
  13's grid-on frame shows another part of the map, pair 17's a wider view), so the "shift"
  values there are meaningless. Pair 9's two frames do not differ inside the search area (mean 0.00).

  **Line families and perspective.** The ridge histogram has two peaks in every frame with lines: +40.6° and
  −41.6° from screen horizontal in pairs 1–8, +40.6° and −40.7° in pair 16's grid-on frame (image axes, y down).
  The families converge: on the ~1,250 matched crossings of a pair 1–8 frame a homography leaves 0.34–0.36 px RMS,
  a best affine map 15.1–15.3 px; on pair 16, 0.38 px against 16.9 px. The projective terms are equal and opposite
  (h31 ≈ −2.63e-3, h32 ≈ +2.64e-3 in pairs 1–8; ∓5.04e-3 in pair 16), so the vanishing direction is screen
  vertical: consistent with a camera pitched down with no roll (inference). Step between neighbouring crossings
  along a line, from the fitted homography, averaged over lattice points in each screen band:

  | Frames | y 80–330 | y 330–580 | y 580–830 | y 830–1000 |
  |---|---|---|---|---|
  | pairs 1–8 (one camera position) | 23.1 px | 24.5–24.6 | 25.9–26.1 | 27.0–27.7 |
  | pair 16 grid-on, pair 17 grid-off | 42.8–43.4 | 45.7–46.1 | 48.5–49.1 | 51.0–51.5 |
  | pair 17 grid-on | 26.4–27.8 | 28.3–29.0 | 30.4–30.5 | 31.9–32.1 |

  The step grows by about 20% from the top band to the bottom band at each zoom. Pairs 16 and 17-off are at
  about 1.8 times the scale of pairs 1–8, so the camera zoomed in between them (inference from the scale).

  **Contrast.** The lines themselves are faint, the crossings are not. In the pair difference (grid frame minus
  the other), sampled at the fitted lattice: crossings −11.0 (pair 1) and −19.6 (pair 16) grey levels, line
  midpoints −1.2 and −1.8, cell centres −0.6 and −0.6. So a line is only 0.6–1.2 grey levels darker than the
  cells beside it, but each crossing carries a dark "x" mark about 10–19 levels darker, also visible in the raw
  frames. The detector's `line_contrast` (median of side minus on-line samples, crossings left out) is 1.07–1.25
  in pairs 1–8 and 1.6–2.1 at the closer zoom.

  **What else changes with the grid** ([pair 16 difference, x8](evidence/exp-003/pair-016-difference-x8.png)).
  Where the grid state changes within a pair (1, 2, 6, 16), 3.2–3.8% of the search area changes by more than
  10 grey levels (9.2% in pair 16), and 19–22% by more than 3. The large changes: hills and slopes drawn dark
  or hatched, cells near buildings and hills tinted red, track cells filled blue, the track preview and floating
  cost labels, tooltips. In pair 16 the grass texture detail also differs between the frames. Pairs with no
  change in grid state differ on 0.0–1.7% of pixels (track previews, labels), and pairs 14 and 15 on 3.0–3.4%
  (objective tooltips at the right edge, and in pair 14's grid-off frame the dotted hover lines of an industry).

  **Grid cells and the game's cells.** In pair 4's grid-on frame, the blue cells along the track have edges that
  fall on the fitted lattice lines, by eye
  ([overlay](evidence/exp-003/pair-004-grid-on-single-frame-overlay.png)). So the lattice cells look like the
  cells the game marks as occupied. One frame; not measured.

  **Detection on all 17 pairs** (default config; "pts" are matched crossings, RMS in px, "inl" inlier ratio,
  "cov" coverage, "contrast" in grey levels; for pair-diff, "grid in" names the frame that had the lines):

  | Pair | In repo | Interval (s) | Shift dx, dy (px) | Peak | abs diff mean / >10 grey | Grid lines seen (off, on) | Single-frame off | Single-frame on | Pair-diff |
  |---|---|---|---|---|---|---|---|---|---|
  | 1 | yes | 10.7 | +0.00, −0.04 | 0.90 | 2.18 / 3.2% | yes, no | **found** 1275 pts, RMS 0.35, inl 0.89, cov 0.75, contrast 1.23 | not found: points 13 < 100 | **found** 1322 pts, RMS 0.42, inl 0.94, cov 0.83, contrast 1.10, grid in off |
  | 2 |  | 2.1 | −0.00, −0.02 | 0.91 | 2.38 / 3.8% | yes, no | **found** 1251 pts, RMS 0.34, inl 0.90, cov 0.79, contrast 1.25 | not found: points 9 < 100 | **found** 1301 pts, RMS 0.40, inl 0.93, cov 0.81, contrast 1.11, grid in off |
  | 3 |  | 4.5 | −0.00, +0.00 | 0.89 | 0.35 / 0.7% | yes, yes | **found** 1265 pts, RMS 0.35, inl 0.89, cov 0.75, contrast 1.21 | **found** 1257 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.21 | not found: points 25 < 100 |
  | 4 | yes | 2.9 | +0.00, +0.01 | 0.82 | 0.84 / 1.4% | yes, yes | **found** 1251 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.20 | **found** 1246 pts, RMS 0.36, inl 0.88, cov 0.74, contrast 1.20 | not found: points 12 < 100 |
  | 5 |  | 1.9 | +0.00, −0.00 | 0.96 | 0.09 / 0.2% | yes, yes | **found** 1259 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.19 | **found** 1258 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.19 | not found: no line families |
  | 6 |  | 4.4 | −0.00, −0.02 | 0.86 | 2.21 / 3.3% | yes, no | **found** 1259 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.19 | not found: points 20 < 100 | **found** 1317 pts, RMS 0.43, inl 0.94, cov 0.82, contrast 1.07, grid in off |
  | 7 |  | 4.3 | +0.00, +0.00 | 0.86 | 0.88 / 1.7% | yes, yes | **found** 1257 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.19 | **found** 1240 pts, RMS 0.35, inl 0.89, cov 0.73, contrast 1.19 | not found: points 34 < 100 |
  | 8 | yes | 2.5 | −0.00, +0.01 | 0.86 | 0.75 / 1.2% | yes, yes | **found** 1241 pts, RMS 0.36, inl 0.89, cov 0.73, contrast 1.19 | **found** 1247 pts, RMS 0.35, inl 0.89, cov 0.74, contrast 1.18 | not found: points 15 < 100 |
  | 9 |  | 17.8 | −0.00, +0.00 | 1.00 | 0.00 / 0.0% | no, no | not found: points 18 < 100 | not found: points 18 < 100 | not found: no line families |
  | 10 |  | 3.0 | +0.01, +0.01 | 0.81 | 0.23 / 0.3% | no, no | not found: points 6 < 100 | not found: points 15 < 100 | not found: points 29 < 100 |
  | 11 | yes | 5.4 | +0.00, +0.02 | 0.81 | 0.24 / 0.3% | no, no | not found: points 15 < 100 | not found: points 15 < 100 | not found: points 30 < 100 |
  | 12 |  | 3.3 | +0.00, −0.00 | 0.94 | 0.04 / 0.1% | no, no | not found: points 15 < 100 | not found: points 23 < 100 | not found: points 19 < 100 |
  | 13 |  | 12.6 | (+109.29, +185.46) | 0.04 | 15.86 / 54.3% | no, no | not found: points 13 < 100 | not found: lattice growth reached 6 points | refused: not the same view |
  | 14 | yes | 3.9 | +0.01, +0.00 | 0.85 | 1.79 / 3.0% | no, no | not found: points 16 < 100 | not found: points 6 < 100 | not found: no consistent homography |
  | 15 |  | 1.5 | +0.00, +0.00 | 0.90 | 1.67 / 3.4% | no, no | not found: points 6 < 100 | not found: points 6 < 100 | not found: points 25 < 100 |
  | 16 | yes | 3.1 | +0.00, +0.00 | 0.81 | 3.49 / 9.2% | no, yes | not found: points 8 < 100 | **found** 409 pts, RMS 0.38, inl 0.83, cov 0.87, contrast 2.10 | **found** 389 pts, RMS 0.36, inl 0.85, cov 0.76, contrast 1.70, grid in on |
  | 17 |  | 7.2 | (−313.24, +111.47) | 0.11 | 19.53 / 52.8% | yes, yes | **found** 414 pts, RMS 0.38, inl 0.84, cov 0.88, contrast 2.10 | **found** 651 pts, RMS 0.37, inl 0.79, cov 0.72, contrast 1.60 | refused: not the same view |

  - **Single frame** agrees with the eye on all 34 frames: found in the 17 with lines, not found in the 17
    without. Found: 409–1275 points, RMS 0.34–0.38 px, inlier ratio 0.79–0.90, coverage 0.72–0.88, contrast
    1.18–2.10. Not found: at most 23 points (at most 34 across both methods). The point threshold (100) sits
    between the two groups.
  - **Pair difference** finds the lattice in the 4 pairs where exactly one frame has lines and the camera stayed
    still (1, 2, 6, 16), refuses the 2 pairs where the view changed (13, 17), and finds nothing in the 5 pairs
    where both frames have lines (the lines cancel) and the 6 where neither does. Where both methods found a
    lattice for the same camera, they agree: 95th percentile distance between lattice points 0.08–0.10 px
    (pairs 1, 2, 6, against pair 1's single-frame lattice) and 0.18 px (pair 16, against its grid-on frame).
    Pair-diff matches a few more points at this zoom and has a higher inlier ratio, but a slightly higher RMS and
    lower contrast, probably because the build-mode shading changes leave edges in the difference.
  - All lattices fitted to frames of the pairs 1–8 camera position (16 frames, both methods) agree within 0.10 px
    (95th percentile) with the one from pair 1's grid-off frame, and pair 17's grid-off with pair 16's grid-on
    within 0.01 px: the detection is repeatable across frames.

  **What did not work, or needed a fix:**
  - Trusting the labels (above).
  - The first version accepted a wrong lattice on pair 16's difference: grass texture in the difference made the
    spacing histogram pick a step of 11.5 px, the fit settled at half the true step on one axis, and 257 points
    still fitted with 0.48 px RMS, because every second predicted point is a real crossing. It passed the
    thresholds of the time; its overlay was plainly wrong. Fixed by a parity check (if 85% or more of the matched
    points share one parity on an axis, the step is doubled and the fit repeated) plus two acceptance gates:
    coverage (a half-step lattice matches at most about half its predictions; real ones 0.72–0.88) and the angle
    between each fitted axis and its line family. Pair 16's pair-diff now matches 389 points at coverage 0.76.
  - Strength-weighted orientation histograms were outvoted by a single strong edge (an occluder in the synthetic
    tests); the weights are now clipped at their 90th percentile.
  - On synthetic frames, 1 px lines 2 grey levels dark over 1-grey-level noise were not detectable without
    crossing marks (4 of 4 seeds failed); 4 grey levels were enough. The real frames carry the crossing marks, so
    the synthetic tests draw them too (10 levels), and this limit is recorded rather than hidden.
  - Canny + HoughLinesP was only the ADR-005 feasibility call. Line-segment detection was not tried as the
    detector's front end: the lines are about 1 grey level, far below usual Canny thresholds (inference, not
    tested).
- **Screenshots / artefacts:** four diagnostic images in [evidence/exp-003](evidence/exp-003/index.md).
- **Conclusion:** the grid is a projective square lattice: two families of straight lines at about ±41° that
  converge towards screen vertical, with a step growing about 20% down the screen. Lines are faint (about 1 grey
  level) but crossings are marked strongly, which makes them the anchor. Single-frame detection works on every
  frame where the lines are drawn and refuses every frame where they are not; pair difference adds nothing when
  one frame suffices, and needs exactly one of the two frames to have the lines. The camera stayed still in 15
  of 17 pairs.
- **Follow-up:**
  - Only two zoom levels and one level (or two) were seen. Check other zoom levels, a day-time level, and the
    lines over water, hills and other terrain.
  - The 100-point threshold was set where these frames separate (34 against 389); a frame with little open ground
    in view could have fewer real crossings. Watch for it.
  - The HUD margins are fixed pixels for a 1440 x 1080 client area (calibration data): other resolutions need
    new margins or UI detection.
  - Confirm with more frames that lattice cells are the game's placement cells (one frame so far).
  - Record which build mode is active when capturing (EXP-002 follow-up), and whether the lines appear in every
    build mode.

---

## 🧭 EXP-004 — Board calibration across camera moves

- **Status:** Done, with gaps. The calibration module (`tvw-detect calibrate`,
  [architecture.md](../docs/architecture.md#board-calibration-implemented)) is built on these findings. Only one
  real pan-and-zoom was available; a deliberate pan and zoom sequence is still to be captured (follow-up).
- **Date:** 2026-12-20. Offline: no input was sent to the game and nothing was captured.
- **Game version:** Steam build 16681853 (EXP-002's sidecars). In-game version unknown.
- **Level / scenario:** the EXP-002 frames (night-time level, "Las Vegas" and "HOLLYWOOD" in view; EXP-003).
- **Environment:** 1440 x 1080 client area, Windows 11 Pro 10.0.26300, 100% scaling (sidecars). Python 3.12.16,
  numpy 2.5.5, opencv-python-headless 5.1.0.95, solver 0.1.0, default `GridDetectionConfig` and
  `CalibrationConfig` (both are written into every calibration profile).
- **Question / hypothesis:** `detect_grid`'s lattice origin is arbitrary per frame, so after a pan or zoom the same
  cell gets different (u, v). (1) Can the two line families be ordered and signed from screen geometry alone?
  (2) Can two frames be registered to an integer lattice offset (du, dv), unambiguously, from the scenery? (3) Does
  that work across zoom levels?
- **Setup:** all 35 frames in the git-ignored `experiments/recon/2026-12-20/`. The frames that matter here are
  committed: pair 16's grid-on and pair 1's grid-off frames in [evidence/exp-002](evidence/exp-002/index.md), and
  pair 17's two frames plus the unpaired `grid-off-018` in [evidence/exp-004](evidence/exp-004/index.md). Scratch
  scripts first, then `tvw_solver.perception.calibration`; the numbers below are what the module gives.
- **Procedure:**
  1. Single-frame `detect_grid` on all 35 frames. On each found model, the screen angle of the +u and +v steps at
     the centre of the board region.
  2. Registration of every pair of grid frames (136 pairs): ORB (4000 features, scale 1.2, 8 levels, FAST 10) in
     each frame with the HUD margins masked (80 px top and bottom, 100 px left and right); Hamming matching with
     Lowe's ratio test at 0.75; OpenCV RANSAC homography (3 px, seeded) for the screen motion; each inlier match
     mapped into both lattices, the rounded difference voted on. Recorded per pair: matches, inliers, votes for
     the winner and the runner-up, matches within 0.25 cells of the winner ("supporting"), median fractional
     offset and its margin to halfway, median residual in cells and in pixels, and the linear part of an affine fit
     from one lattice to the other.
  3. Checked the offsets against each other: the direct lattice-to-lattice map for frames of one camera position,
     and composition through the same-view frames for the cross-zoom pairs.
  4. Read by eye a ground landmark in pair 17's two frames and in `grid-off-018` and compared its board cell.
  5. Looked at board overlays (labels every 5 cells) of the calibrated frames side by side.
- **Observed result:**

  **Canonical axes from screen geometry: yes, on all 17 grid frames.** Grid lines were found in 17 of the 35
  frames: pairs 1–8 (13 frames, one camera position, "zoom A"), pair 16's grid-on and pair 17's grid-off ("zoom
  B", one camera position), pair 17's grid-on and the unpaired `grid-off-018` ("zoom C", one camera position).
  (EXP-003's 17-of-34 count lists 16 frames in its table; `grid-off-018`, unpaired, is the 17th.) In every one
  the +u step points down-right at +38.6° to +39.8° and the +v step up-right at −38.2° to −39.4° (image axes, y
  down), so the families are 38–40° from horizontal and 50–52° from vertical: "down-right" and "up-right" are
  never close to ambiguous. `detect_grid` already returned this orientation every time; `canonicalise` now
  checks it, with a 10° margin. That the game's board has no other orientation (camera rotation) is not known:
  no rotation was seen.

  **Registration, every pair of grid frames:**

  | Frames | Pairs | Result | Matches | Inliers | Supporting | Runner-up votes | Margin (cells) | Residual (cells / px, medians) |
  |---|---|---|---|---|---|---|---|---|
  | zoom A, same camera (pairs 1–8) | 78 | offset found: (0, 0) in 66, (0, ±6) in 12 | 2300–3905 | 2271–3899 | 2271–3899 | 0 | ≥ 0.499 | ≤ 0.001 / ≤ 0.02 |
  | zoom B, same camera (16-on, 17-off) | 1 | (0, 0) | 3595 | 3585 | 3585 | 0 | 0.500 | 0.0001 / 0.003 |
  | zoom C, same camera (17-on, 18-off) | 1 | (0, 0) | 3238 | 3187 | 3187 | 0 | 0.499 | 0.0006 / 0.018 |
  | zoom B to zoom C, pan and zoom | 4 | (6, 2) in all four | 397–443 | 200–207 | 190–206 | 0 | 0.42–0.44 | 0.087–0.109 / 2.5–3.2 |
  | zoom A to B or C (different map areas) | 52 | refused: `too-few-matches` 41, `too-few-inliers` 11 | 11–60 | ≤ 33 | — | — | — | — |

  - Same camera: the screen homography is the identity to 0.02, and every inlier votes for one offset. The 12
    pairs with (0, ±6) all involve `grid-off-002`, whose lattice origin sits 6 rows from the others' because its
    matched crossings stop 6 rows earlier (`region_uv` v 0–42 against 0–48). The direct lattice-to-lattice map of
    `grid-off-001` and `grid-off-002` is a translation of exactly (0, −6): the arbitrary per-frame origin that
    calibration exists to remove, shown on real frames without any camera move.
  - **Cross-zoom works on this one pan-and-zoom.** 16-on and 17-off (zoom B) against 17-on and 18-off (zoom C,
    about 0.65–0.77 times the scale by the screen homographies' diagonal terms, panned): all four give (6, 2) with no runner-up at all. The offsets compose:
    (16-on → 17-on) = (16-on → 17-off) + (17-off → 17-on), and (17-off → 18-off) = (17-off → 17-on) +
    (17-on → 18-off). The lattice-to-lattice linear part is the identity within 0.015, so the two canonical
    lattices agree in orientation and scale. The residuals are 30–100 times the same-view ones: the median match
    sits 0.09–0.11 cells (2.5–3.2 px) from the integer offset, against 0.001 for a still camera. Features on the
    factory and the hills are off the ground plane, so they move differently under a camera move (parallax;
    inference); the ground matches agree.
  - **Independent check, read by eye** ([crops](evidence/exp-004/pair-017-board-overlay-crops.png)): the centre of
    the blue occupied cell just below the green signal on the paper mill's track is at about (1335, 927) in
    17-off and (955, 927) in 17-on and in 18-off. Under the calibration all three fall in board cell (31, 16), at
    (31.55, 16.45), (31.56, 16.49) and (31.56, 16.49): the same cell, near its centre, at both zooms. In the
    overlay crops the labelled board cells sit on the same ground at both zooms (25,20 just right of the paper
    mill's "0/15" marker in each).
  - Frames of different map areas: pair 1–8 frames (Las Vegas) against 17-on and 18-off (Hollywood) share no
    ground. They had at most 60 matches and 33 inliers and were all refused.
  - **Pair 13 cannot be registered through the grid:** neither of its frames shows grid lines (EXP-003; single
    frame finds 13 and 6 points). Screen motion alone: `grid-off-013` is the pair 1 view (identity homography
    with pair 1's grid-off frame, 2334 inliers), and `grid-on-013` is a much wider view. ORB matched 203 of them
    and 75 agree on one homography, which maps the factory in the middle of `grid-off-013` to about where it is in
    `grid-on-013` (spot check by eye). So that zoom-out is trackable on screen, but 75 inliers is below the
    `min_inliers` of 80 that the module now uses. A jump that large may need an intermediate frame.
  - Synthetic boards (tests): a known textured board under a pan beyond half a cell, a sub-cell pan, a zoom in,
    a pan with a zoom out and a 7-cell pan all give the exact offset; a 14-cell pan (little overlap) and a texture
    that repeats every cell are refused; a lattice moved by half a cell, a rotated lattice and a non-canonical
    model are refused.

  **What did not work, or needed a fix:**
  - The first residual statistic was the RMS over the supporting matches (those within 0.25 cells). On the
    cross-zoom pairs it read 0.139–0.145 against a 0.15 limit, but it is bounded by the 0.25 window itself, so it
    says little. It is now the median over all inliers (0.087–0.109); the 0.15 limit is unchanged.
  - With `min_inliers` at 30, one zoom A to zoom C pair (`grid-on-003`, `grid-off-018`), which shares no ground,
    reached 33 inliers and was stopped only by the axis check (lattice-to-lattice scale 1.10). `min_inliers` and
    `min_supporting` are now 80, between the 33 of unrelated frames and the 190 of the weakest real overlap, as
    EXP-003 placed its point threshold. These counts scale with frame size and feature count: calibration data
    for 1440 x 1080 and 4000 features.
  - The build-mode shading (EXP-003) is not masked: both frames of a calibration show the grid, so both are in a
    build mode. Whether shading differences between build modes hurt registration was not tested.
- **Screenshots / artefacts:** [evidence/exp-004](evidence/exp-004/index.md): pair 17's two frames and
  `grid-off-018` with sidecars, and the board-overlay crops. `tvw-detect calibrate` writes the profile and
  overlays into the git-ignored `experiments/annotations/`.
- **Conclusion:** the axes can be ordered and signed from screen geometry on every frame seen. Registration through
  scenery features, mapped into both lattices and voted, gives an unambiguous integer offset for frames at one
  camera position (identity) and for the one real pan-and-zoom available (zoom B to C, offset (6, 2) from four
  pairs, consistent under composition and with a ground landmark read by eye), and refuses frames that share no
  ground. That is enough to build calibration on; it is not yet enough to call cross-zoom solved in general.
- **Follow-up:** capture these, in a build mode so the grid lines show (task `capture-missing-screens`), with
  labels that say the step (for example `tvw-recon hotkey --labels pan-00,pan-01,…`):
  1. **Same-zoom pan sequence:** hold the zoom, then pan in steps of about a quarter screen, 5–6 frames one way and
     back to the start, including one tiny nudge (well under a cell) and one step of more than half the screen.
     There is no same-zoom pan between grid frames in the current set. The return frame checks that chained
     offsets close back to (0, 0).
  2. **Zoom ladder at one spot:** without panning, one frame at every zoom step from the closest to the widest.
     That gives the inlier count against the zoom ratio, and shows where a jump like pair 13's (75 inliers) needs
     an intermediate frame.
  3. **The widest zoom with grid lines:** a build-mode frame at pair 13's wide `grid-on` view, to see whether the
     lines are drawn there at all (none were in pair 13).
  4. **Pans over hills, water and dense buildings,** to measure the parallax residual where little flat ground
     is in view.
  5. **Camera rotation,** only if the game has it: the Controls list below "Signal placing mode" (an EXP-001 gap)
     would say. If it exists, a before and after pair; calibration refuses a rotated lattice today.

---

## 🔭 EXP-005 — Calibration end to end: pan, zoom ladder and terrain

- **Status:** Done, with a capture gap. 32 of the 33 frames show no grid lines, so board calibration placed one
  frame and refused the rest, correctly. What could be measured without grid lines (screen motion between
  frames) is below. The pan, ladder and terrain sequences need capturing again in a build mode (follow-up).
- **Date:** 2026-12-20. Frames captured 06:15:07–06:17:43 UTC (17:15–17:17 local, UTC+11) with `tvw-recon
  hotkey`. Analysis offline: no input was sent to the game and nothing was captured.
- **Game version:** Steam build 16681853 (sidecars). In-game version unknown.
- **Level / scenario:** the night-time level of EXP-003/EXP-004 by its landmarks ("HOLLYWOOD", "San Fernando",
  "Las Vegas", "Long Beach" labels; inference). The HUD date reads January 1915 in the pan frames, May 1915 in
  the build-mode frames and July 1915 in the pan-over frames, so game time ran between the sequences.
- **Environment:** 1440 x 1080 client area, Windows 11 Pro 10.0.26300, 100% scaling (sidecars). Python 3.12.16,
  numpy 2.5.5, OpenCV 5.1.0 (opencv-python-headless), solver 0.1.0, default `GridDetectionConfig` and
  `CalibrationConfig`.
- **Question / hypothesis:** (1) Does calibration place a same-zoom pan, close the loop back to the start, and
  register a sub-cell nudge and a step of more than half a screen? (2) Along a zoom ladder at one spot: which
  steps show a grid, at what pitch, which adjacent steps register, and what is the widest zoom jump that still
  registers directly? (3) Are grid lines drawn at the widest view in build mode, and does detection work there?
  (4) Over hills, water and dense buildings: how many inliers, what residuals, any parallax?
- **Setup:** 33 frames in the git-ignored `experiments/recon/2026-12-20/`, each with a sidecar: `pan-001..006`
  (intended: a same-zoom pan in quarter-screen steps out and back, with one sub-cell nudge and one step over half a
  screen), `zoom_ladder-001..020` (intended: one frame per zoom step, no panning), `build_mode-001..002`
  (intended: the widest view in build mode) and `pan_over-001..005` (intended: pans over hills, water and dense
  buildings). Camera controls, **user-reported**: no camera rotation; pan by right-click drag or the arrow keys;
  zoom with the scroll wheel. Eight frames are committed in [evidence/exp-005](evidence/exp-005/index.md).
- **Procedure:**
  1. Baseline, code unchanged: `detect_grid` on every frame, and `tvw-detect calibrate` on all 33, once with
     `--reference build_mode-002` and once with the default (first frame listed).
  2. Looked at 2x crops of all 33 frames for the thin grid lines with dark crossing marks (EXP-003).
  3. Screen motion, which needs no grid lines: registration's first stage (ORB, ratio test, seeded RANSAC, the
     `min_matches` 30 and `min_inliers` 80 gates; now callable as `screen_motion`) for every pair within each
     sequence (15 pan, 190 ladder, 10 pan-over, 1 build-mode pair) and for pairs across sequences. Per pair: a
     similarity fit on the inliers for the scale and where the frame centre moves, the share of frame a's search
     area that lands inside frame b's ("overlap"), and the median inlier residual under the homography.
  4. Scratch only, not in the module: build_mode-002's lattice carried down the ladder by chaining the adjacent
     screen homographies, for an estimated pitch per step, and compared with the lattice carried by each direct
     pair that registers. Triangle checks: a chain of two pairs against the direct pair.
  5. Ground tint: high-passed grey at lattice-cell centres correlated with the checker sign (−1)^(u+v).
- **Observed result:**

  **Grid lines are drawn in one frame of 33.** By eye only `build_mode-002` shows the thin lines with crossing
  marks. The other 32 show only a faint diamond tint on the ground (below), not lines. `build_mode-001` is the
  same camera position as `build_mode-002` (screen motion: 2776 inliers, identity to 0.01 px) without the lines or
  the build-mode shading of hills, so it was taken before build mode showed or in another mode (unknown).
  `detect_grid` agrees with the eye on all 33: found only in `build_mode-002`; every refusal has at most 32
  matched points against `min_points` 100, as in EXP-003 (at most 34).

  **Calibration:** both `tvw-detect calibrate` runs place `build_mode-002` as the reference (offset (0, 0), board
  region u 0–84, v 0–90) and refuse the other 32 with `grid-not-found` (exit 2). So none of the four questions
  about integer registration could be answered on these frames. Nothing was loosened to make them pass.

  **Per frame** ("next" is the screen motion to the next frame of the sequence; "pitch" is the cell step at the
  frame centre, measured from the lines for `build_mode-002` and, for the ladder, estimated by carrying that
  lattice down the chain of screen homographies, step 4; an estimate, not a measurement):

  | Frame | Grid lines by eye | `detect_grid` | Calibration | Next: result (matches / inliers) | Pitch (px) |
  |---|---|---|---|---|---|
  | pan-001 | no | not found: points 13 < 100 | grid-not-found | passes (658 / 477) | — |
  | pan-002 | no | not found: points 12 < 100 | grid-not-found | passes (373 / 207) | — |
  | pan-003 | no | not found: points 21 < 100 | grid-not-found | passes (532 / 339) | — |
  | pan-004 | no | not found: points 25 < 100 | grid-not-found | passes (387 / 205) | — |
  | pan-005 | no | not found: points 13 < 100 | grid-not-found | refused: too-few-inliers (82 / 41) | — |
  | pan-006 | no | not found: points 13 < 100 | grid-not-found | — | — |
  | zoom_ladder-001 | no | not found: points 19 < 100 | grid-not-found | refused: too-few-matches (2) | — |
  | zoom_ladder-002 | no | not found: points 28 < 100 | grid-not-found | refused: too-few-matches (1) | — |
  | zoom_ladder-003 | no | not found: points 27 < 100 | grid-not-found | passes (139 / 123) | 88.2 |
  | zoom_ladder-004 | no | not found: points 31 < 100 | grid-not-found | passes (230 / 217) | 69.1 |
  | zoom_ladder-005 | no | not found: points 28 < 100 | grid-not-found | passes (596 / 568) | 56.5 |
  | zoom_ladder-006 | no | not found: points 22 < 100 | grid-not-found | passes (1203 / 999) | 48.1 |
  | zoom_ladder-007 | no | not found: points 19 < 100 | grid-not-found | passes (1457 / 1180) | 41.9 |
  | zoom_ladder-008 | no | not found: points 20 < 100 | grid-not-found | passes (1332 / 1099) | 37.0 |
  | zoom_ladder-009 | no | not found: points 19 < 100 | grid-not-found | passes (1615 / 1381) | 33.1 |
  | zoom_ladder-010 | no | not found: points 5 < 100 | grid-not-found | passes (1584 / 1399) | 29.9 |
  | zoom_ladder-011 | no | not found: points 7 < 100 | grid-not-found | passes (1765 / 1625) | 27.3 |
  | zoom_ladder-012 | no | not found: points 7 < 100 | grid-not-found | passes (1726 / 1616) | 25.0 |
  | zoom_ladder-013 | no | not found: points 32 < 100 | grid-not-found | passes (1762 / 1654) | 23.2 |
  | zoom_ladder-014 | no | not found: points 5 < 100 | grid-not-found | passes (1618 / 1536) | 21.5 |
  | zoom_ladder-015 | no | not found: points 15 < 100 | grid-not-found | passes (1821 / 1717) | 20.1 |
  | zoom_ladder-016 | no | not found: points 27 < 100 | grid-not-found | passes (1873 / 1787) | 18.9 |
  | zoom_ladder-017 | no | not found: points 25 < 100 | grid-not-found | passes (1850 / 1751) | 17.8 |
  | zoom_ladder-018 | no | not found: points 10 < 100 | grid-not-found | passes (1946 / 1836) | 16.8 |
  | zoom_ladder-019 | no | not found: points 19 < 100 | grid-not-found | passes (2217 / 2111) | 15.9 |
  | zoom_ladder-020 | no | not found: points 7 < 100 | grid-not-found | — (to build_mode-002: 988 / 918) | 15.7 |
  | build_mode-001 | no | not found: points 23 < 100 | grid-not-found | passes (2799 / 2776), identity | — |
  | build_mode-002 | **yes** | **found** 2748 pts, RMS 1.105, inl 0.80, cov 0.601, contrast 0.73 | **reference** | — | 15.7 (measured) |
  | pan_over-001 | no | not found: points 18 < 100 | grid-not-found | passes (317 / 170) | — |
  | pan_over-002 | no | not found: lattice growth reached 6 points | grid-not-found | passes (278 / 128) | — |
  | pan_over-003 | no | not found: lattice growth reached 7 points | grid-not-found | refused: too-few-inliers (69 / 42) | — |
  | pan_over-004 | no | not found: points 26 < 100 | grid-not-found | passes (716 / 450) | — |
  | pan_over-005 | no | not found: points 13 < 100 | grid-not-found | — | — |

  **The pan is not a loop, and has no nudge.** Steps, by screen motion (overlap is the share of the search area
  in common; scale and centre move from a closed-form least-squares similarity fit on the inliers):

  | Pair | Result | Matches | Inliers | Inlier ratio | Median residual (px) | Overlap | Scale | Centre moves (px) |
  |---|---|---|---|---|---|---|---|---|
  | pan-001 → pan-002 | passes | 658 | 477 | 0.72 | 1.34 | 0.67 | 0.977 | (−412, −22) |
  | pan-002 → pan-003 | passes | 373 | 207 | 0.55 | 1.25 | 0.58 | 0.999 | (−592, +16) |
  | pan-003 → pan-004 | passes | 532 | 339 | 0.64 | 1.28 | 0.50 | 1.001 | (−681, +115) |
  | pan-004 → pan-005 | passes | 387 | 205 | 0.53 | 1.48 | 0.36 | 1.067 | (+389, +448) |
  | pan-005 → pan-006 | refused: too-few-inliers | 82 | 41 | — | — | — | — | — |
  | pan-001 → pan-006 | refused: too-few-matches | 22 | — | — | — | — | — | — |

  - The steps are 410–690 px, not quarter-screen (360 px) on average, and the smallest is 412 px: there is no
    sub-cell nudge in the set. The scene moves left three times, then down-right; `pan-006` shares no ground with
    `pan-001` (22 matches), so there is no return frame and no loop to close.
  - The largest step that registers is `pan-003 → pan-004`: 691 px, 47% of the frame width, half the search area
    in common, 339 inliers. `pan-005 → pan-006` was refused with 41 inliers, though its unaccepted homography
    puts the overlap at about 44%. Why is not known (a zoom change between the two would be one cause; not
    checked). So overlap alone does not predict a refusal.
  - Scale between neighbours is 0.98–1.00 for the sideways steps and 1.07 for the step down (a view moved down
    a perspective board sees larger cells; inference), so the pan held its zoom as far as `pan-005`. Against the
    widest zoom, `pan-001` is at 1.55x and `pan-002` at 1.58x (`zoom_ladder-020` → pan, 158 and 155 inliers), and
    `pan-001 → pan_over-005` gives 0.635 (1/1.57): a pitch of about 24–25 px at the pan's zoom (estimate).

  **Zoom ladder.** `zoom_ladder-001` is the closest zoom and `-020` the widest; the screen centre stays within
  2 px between neighbours, so the camera did not pan. Lattice pitch from 88.2 px (step 3) to 15.7 px (step 20),
  5.6x over 17 steps; each step zooms out by 1.02x (wide end) to 1.28x (close end). `zoom_ladder-020` is the
  same zoom as `build_mode-002` (scale 0.996, 918 inliers) and `pan_over-005` (0.997, 1731 inliers). The
  pan-over frames are at that zoom too (0.99–1.10 against `build_mode-002`, the spread following how far the
  view moved up or down the screen).
  - Steps 1 and 2 (closest, plain ground, almost no features) matched nothing: 0–2 matches against any frame.
    Every adjacent pair from step 3 to step 20 registers, with 123–2111 inliers and inlier ratios 0.81–0.95.
  - Widest direct jump that registers, per start, with the pitch ratio: step 3 → 4 (1.28x), 4 → 7 (1.65x),
    5 → 11 (2.07x), 6 → 14 (2.24x), 7 → 16 (2.22x), 8 → 17 (2.08x), 9 → 20 (2.11x; 93 inliers against the gate of
    80); every start from step 9 reaches step 20. Registrable jumps are contiguous (no gaps). So a direct zoom jump
    of about 2x registers at the middle and wide zooms, and needs an intermediate frame beyond that; at the close
    end, where ground is plain, the limit is 1.3–1.65x.
  - Of the 190 ladder pairs, 102 register directly. Carrying a lattice by screen homographies is not precise:
    for the 85 non-adjacent pairs that register
    directly, the lattice carried by the chain and the one carried by the direct pair differ by a median of
    0.3–23 px over the frame, a 95th percentile of 0.06–1.9 cells, worse for pairs that span close zooms.

  **Build mode at the widest view: the lines are drawn and detected, with little margin.** `build_mode-002` is at
  the widest zoom and the grid is found with 2748 points, 89 and 80 lines per family, RMS 1.105 px (limit 1.2),
  inlier ratio 0.80 (0.7), coverage 0.601 (0.6) and contrast 0.73 (0.6). Axes +38.9° and −39.6° (canonical).
  Step 15.7 px at the frame centre. Predicted crossings sit on the marks and on the stair-step cell edges of the
  hills, by eye (3x crops). A slightly harder frame at this zoom may well fail coverage or RMS: watch for it.
  So the lines are not suppressed at this zoom; why pair 13's wide `grid-on` frame (EXP-003) had none is not
  known.

  **Terrain (pan-over).** Same screen-motion measurements:

  | Pair | Result | Matches | Inliers | Inlier ratio | Median residual (px) | Overlap | Scale | Centre moves (px) |
  |---|---|---|---|---|---|---|---|---|
  | pan_over-001 → 002 (water, dark-blue area) | passes | 317 | 170 | 0.54 | 1.42 | 0.40 | 1.024 | (−622, +126) |
  | pan_over-002 → 003 | passes | 278 | 128 | 0.46 | 1.20 | 0.40 | 1.101 | (−24, +551) |
  | pan_over-003 → 004 | refused: too-few-inliers | 69 | 42 | — | — | 0.28 | — | — |
  | pan_over-004 → 005 (hills, buildings) | passes | 716 | 450 | 0.63 | 1.72 | 0.54 | 0.932 | (+196, −360) |
  | build_mode-002 → pan_over-003 | passes | 299 | 171 | 0.57 | 1.16 | 0.44 | 1.007 | (−664, +6) |
  | build_mode-002 → pan_over-004 | passes | 488 | 362 | 0.74 | 1.39 | 0.57 | 1.082 | (+112, +325) |
  | build_mode-002 → pan_over-005 | passes | 700 | 519 | 0.74 | 1.38 | 0.72 | 0.986 | (+306, −62) |

  (The overlap of the refused pair comes from its unaccepted 42-inlier homography.)
  - Where the matches are, by eye on `pan_over-001 → 002`: on the industries and their resource badges, and on
    buildings; the sea and the large dark-blue area give almost none. Water and plain ground carry few features.
  - Inlier ratio: 0.99 for one camera position, 0.81–0.95 for adjacent zoom steps, 0.46–0.74 for pans. Median
    inlier residual: 0.01 px for one camera position, 0.9–1.6 px for the zoom pairs checked, 1.2–1.7 px for pans.
    Features on buildings, badges and hill tops are not on the ground plane, so under a pan they move unlike the
    ground (parallax; inference). The RANSAC threshold (3 px) admits them, which is why registration votes per
    match and uses medians (EXP-004).
  - **Screen homographies are only locally right under a pan.** Triangle checks (chain of two pairs against the
    direct pair, on the direct pair's inliers that the middle frame also sees): `build_mode-002 → zoom_ladder-020
    → pan_over-005` closes to a median of 0.66 px (95th percentile 1.89 px), `zoom_ladder-009 → 015 → 020` to
    1.03 px (2.02 px), `pan_over-004 → build_mode-002 → pan_over-005` to 1.38 px (14.5 px), but
    `build_mode-002 → pan_over-005 → pan_over-004` to 13.1 px (49.5 px) and `zoom_ladder-020 → pan-001 →
    pan_over-005` to 2.3 px (113 px). Registration does not depend on this (each match is mapped through each
    frame's own lattice), but it rules out carrying a lattice into a frame without grid lines by screen motion.

  **A faint per-cell checker on the ground, outside build mode too.** With `build_mode-002`'s lattice, the
  high-passed grey at cell centres correlates with (−1)^(u+v) by +0.14 in `build_mode-002` and +0.13 in
  `build_mode-001` (no lines), against −0.05 to +0.04 at crossings and edge midpoints and at most 0.045 for
  2-, 3- and 4-cell checkers. Carried down the ladder, the correlation rises from +0.11 (step 20) to +0.54
  (step 3). So the diamond tint seen in every frame looks like a checker of single lattice cells. Weak evidence
  (a correlation, not a measured pattern); it might let the lattice be found outside build mode. Not tested.

  **What did not work, or needed a fix:**
  - No threshold or algorithm was changed: the evidence shows a capture gap, not a defect in detection or
    registration. Every refusal above is the configured behaviour.
  - Code change, behaviour-neutral: registration's first stage is now a public function, `screen_motion`, so
    frames without grid lines can be measured with the same thresholds; `register` calls it. The existing tests
    and the EXP-004 numbers are unchanged.
  - Measuring scale and centre move took three tries. The homography's Jacobian at the frame centre misled for
    pans (0.68 for `pan-002 → pan-003`, whose inliers lie in a narrow band, y 292–424). OpenCV's
    `estimateAffinePartial2D` runs its own unseeded RANSAC: it gave 0.970 for `pan-001 → pan-002` on Windows and
    1.042 in CI on Linux, and 1.22x against 1.57x for two pan frames at the same zoom. A first scratch formula
    for the centre move also had a sign error. The tables use a closed-form least-squares similarity over the
    inliers, which is deterministic and gives consistent pan zooms (1.55x, 1.58x, 1/0.635).
- **Screenshots / artefacts:** [evidence/exp-005](evidence/exp-005/index.md): eight frames with sidecars and a
  crop image of board labels carried by screen motion. Scratch scripts were not kept; the numbers are reproducible
  with `detect_grid`, `tvw-detect calibrate` and `screen_motion` on the frames named.
- **Conclusion:** calibration behaved as designed on this session: it placed the one frame with grid lines and
  refused the 32 without, so it is still not verified across a same-zoom pan, a zoom ladder or terrain. Without
  grid lines the overlap can still be measured: pans registered at 36–67% overlap and were refused at 28% (and
once at about 44%, cause unknown); adjacent zoom
  steps register except at the two closest; a direct zoom jump of about 2x registers at middle and wide zooms;
  and build mode does draw the grid at the widest zoom, where detection passes narrowly. Camera rotation is
  closed by the user's report (none); `canonicalise` keeps refusing a rotated lattice as a safety check.
- **Follow-up:** capture again, **in a build mode with the grid lines visible in every frame** (check one frame
  at 2x before going on), labels as before:
  1. Same-zoom pan loop at a middle zoom (pitch about 25–35 px): 4–6 steps of about a quarter screen, back to the
     exact starting view, one nudge well under a cell (a few pixels; right-drag, since an arrow-key step may be
     larger), and one step over half a screen. Keep the zoom fixed.
  2. Zoom ladder at one spot, every step from closest to widest, with some buildings in view at the close end
     (steps 1–2 here matched nothing on plain ground).
  3. Pans over water, hills and dense buildings in build mode, overlapping by about half a screen.
  4. Optional: the same view in and out of build mode at a close zoom, to test whether the per-cell tint gives
     the lattice without build mode.

---

## 🪜 EXP-006 — Calibration on build-mode frames: pan loop, zoom ladder and terrain

- **Status:** Done, with gaps. **All 38 frames show the build-mode grid lines by eye; `detect_grid` finds 29 of
  them with the code changed here (22 before).** The zoom ladder calibrates from step 5 to step 20, and its
  offsets agree along every path tried. The pan loop's return frame registers straight back to the start. The
  pan loop does not close through chained offsets: long pan steps are refused on parallax, and four loop frames
  are refused by detection. There is no sub-cell nudge in the set. Two changes: a neighbour-coverage
  acceptance test (with a step-ratio check), and a retry pass in calibration.
- **Date:** 2026-12-20. Frames captured 06:59:58–07:01:54 UTC (17:59–18:01 local, UTC+11) with `tvw-recon
  hotkey`. Analysis offline: no input was sent to the game and nothing was captured.
- **Game version:** Steam build 16681853 (sidecars). In-game version unknown.
- **Level / scenario:** the night-time level of EXP-003 to EXP-005, by its landmarks ("HOLLYWOOD", "San
  Fernando"; inference). The 06:15 session (EXP-005) used the same labels (`pan-00N`, `zoom_ladder-0NN`), so
  frames here are picked by timestamp (`20261220T065958` or later), never by label.
- **Environment:** 1440 x 1080 client area, Windows 11 Pro 10.0.26300, 100% scaling (sidecars). Python 3.12.16,
  numpy 2.5.5, OpenCV 5.1.0 (opencv-python-headless), solver 0.1.0, default `GridDetectionConfig` and
  `CalibrationConfig` (with the changes below).
- **Question / hypothesis:** EXP-005's questions again, on frames with grid lines. (1) Does calibration place a
  same-zoom pan, close the loop back to the start, and register a sub-cell nudge and a step of more than half a
  screen? (2) Along a zoom ladder: which steps show a grid, at what pitch, which steps register, and what is the
  widest direct jump? (3) Does detection hold at the widest zoom (EXP-005: coverage 0.601 against 0.6, RMS
  1.105 px against 1.2)? (4) Over hills, water and dense buildings: inliers, residuals, refusals?
- **Setup:** 38 frames in the git-ignored `experiments/recon/2026-12-20/`, each with a sidecar. The labels say
  what the user intended, all in build mode: `pan-001..004` (06:59:58–07:00:04), `zoom_ladder-001..020`
  (07:00:18–07:00:42, closest to widest), and `pan-mid-001..014` (07:01:23–07:01:54, a middle-zoom pan loop back
  to the start, with a sub-cell nudge and a step over half a screen; 11 s pass between `pan-mid-006` and
  `-007`). There are no `pan_over` frames; terrain is in `pan-mid`. Camera controls, **user-reported**: no
  rotation; pan by right-drag or the arrow keys; zoom with the scroll wheel. Eight frames are committed in
  [evidence/exp-006](evidence/exp-006/index.md).
- **Procedure:**
  1. Triage: 2x crops of every frame for the thin lines with dark crossing marks (EXP-003), and `detect_grid`
     on every frame.
  2. Code unchanged: `tvw-detect calibrate` on each sequence, and the module API (`detect_grid`,
     `canonicalise`, `register`, `screen_motion`) on every pair within each sequence: 91 pan-mid, 6 pan and 190
     ladder pairs, plus pairs across sequences. Per pair, the closed-form similarity fit of EXP-005 for the scale
     and the centre move.
  3. Diagnostics, scratch only: where the inliers lie and how their lattice offsets spread; the detector's own
     refused fits (pitch, matched points); the coverage of a correct lattice against the same points indexed as
     a half-step lattice.
  4. Changed acceptance and calibration (below), and ran `detect_grid` on all 106 recon frames (EXP-002, EXP-005
     and this session) before and after. Then `tvw-detect calibrate` on each sequence and on all 38 frames in
     capture order.
  5. Board overlays (labels every 5 cells, from the calibration profile) cropped around one board point per
     panel, each crop covering the same number of cells.
- **Observed result:**

  **Triage: grid lines in all 38 frames.** By eye every frame shows the lines with crossing marks, including the
  closest ladder steps (lines and long "x" marks around large cells) and the dark-blue areas, where the lines
  are faint under a tiled padlock icon. With the code as it was, `detect_grid` found 22: ladder steps 5–16 and
  ten pan-mid frames. It refused 16: 8 on hull coverage (0.48–0.58) at the widest zoom, 4 at the closest ladder
  steps, and 4 over terrain. After the change it finds 29.

  **Per frame** (code after the changes; "session" is `tvw-detect calibrate` on all 38 frames in capture order,
  reference `pan-001`, with the retry; "next" is `screen_motion` to the next frame of the sequence, with the
  centre move from the similarity fit; pitch is the mean cell step at the frame centre from the frame's own
  lattice):

  | Frame | `detect_grid` | Pitch (px) | Session calibration | Next: screen motion (matches / inliers, move px) |
  |---|---|---|---|---|
  | pan-001 | found: 2449 pts, nbr cov 0.89 (hull 0.55), RMS 1.11; **refused before** (hull coverage) | 15.6 | placed, reference | passes (284 / 131, (−627, +9)) |
  | pan-002 | found: 2373 pts, nbr cov 0.85 (hull 0.54), RMS 1.11; **refused before** | 15.7 | registration-failed (too-few-supporting) | passes (1029 / 555, (+30, +339)) |
  | pan-003 | found: 2193 pts, nbr cov 0.87 (hull 0.56), RMS 1.05; **refused before** | 15.7 | registration-failed (axes-disagree) | passes (389 / 150, (−226, −538)) |
  | pan-004 | refused: step ratio 1.54 > 1.25 (before: hull coverage 0.48) | — | grid-not-found | — |
  | zoom_ladder-001 | refused: points 8 < 100 | (about 180, by eye) | grid-not-found | refused: too-few-inliers (208 / 70) |
  | zoom_ladder-002 | refused: points 4 < 100 | (124, estimate) | grid-not-found | passes (688 / 185, (−1, 0)) |
  | zoom_ladder-003 | refused: lattice growth reached 6 points | (86, estimate) | grid-not-found | passes (1106 / 869, (+1, −4)) |
  | zoom_ladder-004 | refused: points 24 < 100 | (67, estimate) | grid-not-found | passes (1605 / 1358, (0, −2)) |
  | zoom_ladder-005 | found: 354 pts, nbr cov 0.98 (hull 0.93), RMS 0.20 | 55.1 | placed (−33, −23) via pan-mid-002 | passes (1634 / 1338, (0, −1)) |
  | zoom_ladder-006 | found: 495 pts, nbr cov 0.97 (hull 0.90), RMS 0.23 | 46.8 | placed (−31, −20) via 005 | passes (1617 / 1372, (0, 0)) |
  | zoom_ladder-007 | found: 623 pts, nbr cov 0.98 (hull 0.93), RMS 0.24 | 40.7 | placed (−28, −18) via 006 | passes (1609 / 1426, (0, 0)) |
  | zoom_ladder-008 | found: 779 pts, nbr cov 0.97 (hull 0.88), RMS 0.27 | 36.0 | placed (−25, −16) via 007 | passes (1520 / 1369, (+1, −1)) |
  | zoom_ladder-009 | found: 910 pts, nbr cov 0.97 (hull 0.86), RMS 0.25 | 32.3 | placed (−23, −14) via 008 | passes (1562 / 1397, (+1, −1)) |
  | zoom_ladder-010 | found: 1088 pts, nbr cov 0.96 (hull 0.85), RMS 0.25 | 29.3 | placed (−20, −12) via 017 | passes (1622 / 1493, (0, −1)) |
  | zoom_ladder-011 | found: 1241 pts, nbr cov 0.96 (hull 0.79), RMS 0.33 | 26.8 | placed (−18, −11) via 010 | passes (1561 / 1432, (0, −1)) |
  | zoom_ladder-012 | found: 1379 pts, nbr cov 0.95 (hull 0.76), RMS 0.35 | 24.6 | placed (−15, −9) via 011 | passes (1692 / 1549, (0, −1)) |
  | zoom_ladder-013 | found: 1512 pts, nbr cov 0.94 (hull 0.73), RMS 0.38 | 22.8 | placed (−12, −7) via 020 | passes (1694 / 1554, (0, −1)) |
  | zoom_ladder-014 | found: 1622 pts, nbr cov 0.94 (hull 0.73), RMS 0.39 | 21.3 | placed (−9, −6) via 013 | passes (1736 / 1590, (0, −1)) |
  | zoom_ladder-015 | found: 1739 pts, nbr cov 0.93 (hull 0.72), RMS 0.39 | 19.9 | placed (−8, −5) via 014 | passes (1853 / 1708, (0, 0)) |
  | zoom_ladder-016 | found: 1846 pts, nbr cov 0.92 (hull 0.66), RMS 0.42 | 18.7 | placed (−7, −2) via 015 | passes (1885 / 1756, (0, −1)) |
  | zoom_ladder-017 | found: 1909 pts, nbr cov 0.91 (hull 0.58), RMS 0.43; **refused before** | 17.7 | placed (−3, 0) via 016 | passes (1975 / 1778, (0, 0)) |
  | zoom_ladder-018 | found: 1987 pts, nbr cov 0.90 (hull 0.56), RMS 0.46; **refused before** | 16.7 | placed (−1, 0) via pan-001 | passes (1951 / 1626, (0, 0)) |
  | zoom_ladder-019 | found: 2075 pts, nbr cov 0.90 (hull 0.53), RMS 0.51; **refused before** | 15.9 | placed (−1, 0) via pan-001 | passes (2273 / 2164, (0, 0)) |
  | zoom_ladder-020 | found: 2084 pts, nbr cov 0.89 (hull 0.49), RMS 0.53; **refused before** | 15.6 | placed (−1, 0) via pan-001 | — |
  | pan-mid-001 | found: 916 pts, nbr cov 0.95 (hull 0.81), RMS 0.27 | 31.2 | registration-failed (axes-disagree) | passes (320 / 244, (−505, −16)) |
  | pan-mid-002 | found: 1093 pts, nbr cov 0.97 (hull 0.93), RMS 0.22 | 31.2 | placed (−11, −15) via ladder-012 | passes (567 / 256, (−530, −29)) |
  | pan-mid-003 | found: 985 pts, nbr cov 0.96 (hull 0.92), RMS 0.27 | 31.2 | placed (−25, −25) via ladder-009 | passes (306 / 168, (−697, −40)) |
  | pan-mid-004 | found: 638 pts, nbr cov 0.95 (hull 0.87), RMS 0.34 | 31.2 | placed (−41, −40) via pan-mid-003 | passes (274 / 162, (−784, −62)) |
  | pan-mid-005 | found: 934 pts, nbr cov 0.93 (hull 0.82), RMS 0.33 | 31.4 | registration-failed (too-few-inliers) | passes (620 / 259, (−564, +24)) |
  | pan-mid-006 | found: 790 pts, nbr cov 0.88 (hull 0.82), RMS 0.34 | 31.4 | registration-failed (too-few-matches) | passes (546 / 296, (+192, −330)) |
  | pan-mid-007 | found: 985 pts, nbr cov 0.91 (hull 0.84), RMS 0.29 | 31.4 | registration-failed (too-few-matches) | refused: too-few-inliers (79 / 67) |
  | pan-mid-008 | refused: line contrast −2.06 < 0.6 (locked ground) | — | grid-not-found | passes (125 / 102, (+578, −204)) |
  | pan-mid-009 | found: 200 pts, nbr cov 0.85 (hull 0.73), RMS 0.35 | 31.4 | registration-failed (too-few-matches) | passes (390 / 228, (+762, −145)) |
  | pan-mid-010 | refused: line contrast −0.15 < 0.6 (locked ground) | — | grid-not-found | refused: too-few-inliers (129 / 77) |
  | pan-mid-011 | refused: points 36 < 100 (hills, buildings) | — | grid-not-found | passes (333 / 185, (+515, +277)) |
  | pan-mid-012 | refused: axis angle error 26.0° > 6 (cloud, buildings) | — | grid-not-found | passes (128 / 82, (+56, +441)) |
  | pan-mid-013 | found: 858 pts, nbr cov 0.94 (hull 0.79), RMS 0.27 | 31.2 | registration-failed (axes-disagree) | passes (1496 / 1120, (−160, +329)) |
  | pan-mid-014 | found: 819 pts, nbr cov 0.92 (hull 0.79), RMS 0.33 | 31.2 | registration-failed (axes-disagree) | — |

  (Session refusals name the reason against the reference `pan-001`; the attempt against the last placed frame
  failed too. The pitches in brackets for ladder steps 2–4 are carried from step 5 by the adjacent screen scales;
  step 1's is read by eye from the crossings' spacing, because 1 → 2 was refused.)

  **The pan-mid loop.** The pitch is 31.1–31.5 px in all ten frames with a grid, so the zoom held. Steps between
  consecutive frames are 366–787 px; the two that `screen_motion` refused (007 → 008, 67 inliers; 010 → 011, 77)
  cross locked ground.
  - **Return frame:** `pan-mid-013` against `pan-mid-001` registers directly: offset **(3, 0)**, 2346
    supporting matches of 2346 inliers, no runner-up, fractional offset (3.043, 0.026), margin 0.457 cells,
    median residual **0.057 cells / 1.78 px**, lattice-to-lattice linear part the identity within 0.0007. The
    screen moved (+80, +15) px between them (2.6 cells), so the camera came back to within about three cells of
    the start, not exactly.
  - **The loop does not close through chained offsets.** Of the seven consecutive pairs where both frames have
    a grid, two register (003 → 004: (−16, −15), residual 0.046; 006 → 007: (−4, 13), 0.112). Five are refused,
    with `residual-too-high` (001 → 002 0.258, 002 → 003 0.164, 005 → 006 0.330, 013 → 014 0.292) or
    `too-few-supporting` (004 → 005: 8 of 162). The other link frames (008, 010, 011, 012) have no detected
    grid. So no chain of accepted registrations joins 001 to 013 through the loop.
  - **The refused votes still compose.** Each refused step's vote is unanimous or nearly so (runner-up 0–32
    votes), and the winners agree wherever a check exists: 001 → 002 (−6, −10) plus 002 → 013 (9, 10) is (3, 0),
    the direct return; 001 → 013 (3, 0) plus 013 → 014 (1, −9) is (4, −9), the direct 001 → 014; 005 → 006
    (−11, −12) plus 006 → 007 (−4, 13) is (−15, 1), the accepted direct 005 → 007 (residual 0.053). In the session
    profile, pan-mid-002, 003 and 004 sit at (−11, −15), (−25, −25) and (−41, −40), placed through the ladder, and
    the differences are 002 → 003's refused winner (−14, −10) and 003 → 004's accepted (−16, −15).
  - **Why the long steps are refused: parallax (inference).** The inliers of each long step cluster on one or two
    buildings or industries (for 001 → 002, x 1026–1197, y 96–211 in frame a). Mapped through the two lattices,
    each cluster is off the integer offset by a consistent amount, not by noise. As a screen vector in frame b,
    the median offset error points along the pan in 12 of 13 pairs checked (cosine to the centre move +0.99 to
    +1.00). Its size is 0.2–2.2% of the pan distance: 1.1–2.9 px on accepted pairs and 3–12 px on refused ones
    (3 px is 0.2 cells at the widest zoom).
    In every case the features moved further than the ground under them. Features above the ground plane do
    that under a perspective camera when it moves. The exception, 004 → 005 (787 px, cosine 0.27), is the
    refused split vote.
  - **Nudge: none.** No consecutive pair moved by less than 366 px. The smallest move between any two pan-mid
    frames is the return, 81 px (2.6 cells). A sub-cell nudge was not captured; the 007 → 008 and 010 → 011
    moves are unknown (refused), but a nudge would share almost all features and pass easily.
  - **Step over half a screen:** 003 → 004 moved 698 px (48% of the width) and registers cleanly (residual
    0.046, all 168 inliers supporting). 004 → 005 moved 787 px (55%): screen motion passes (162 inliers, 35% of
    the search area in common), and registration refuses it (`too-few-supporting`, 8). 009 → 010 moved 762 px,
    but 010 has no grid.

  **The wide pan (`pan-001..004`).** At the widest zoom (pitch 15.6–15.7 px, the same as ladder step 20). It is
  not a loop: `pan-004` sits (−796, −226) px from `pan-001`. With steps of 340–627 px (22–40 cells), 001 → 002 is
  refused `too-few-supporting` (31 of 131), 002 → 003 `residual-too-high` (0.23, vote (8, −11)), and 001 → 003
  `axes-disagree`. `pan-004`, mostly locked ground, is refused (step ratio, below). `pan-001` registers to
  `zoom_ladder-020` (offset (1, 0), residual 0.125, 1481 supporting), and to steps 18 and 16 consistently ((1, 0);
  (7, 2) refused on residual 0.23, whose winner equals 16 → 20 (6, 2) plus (1, 0)).

  **Zoom ladder.** The camera did not pan: neighbouring centres agree within 4 px. In the session profile the
  board point under the screen centre is (47.6, 34.9) at steps 5, 13 and 20, within 0.1 cells.
  - **Grid per step:** found at steps 5–20 (16 frames), refused at steps 1–4. Measured pitch 55.1 px (step 5) to
    15.6 px (step 20), 3.5x. Each step zooms out by 1.43x (step 2 → 3) down to 1.02x (19 → 20), by the adjacent
    screen scales. EXP-005 estimated the same ladder's pitch by carrying one lattice down the screen
    homographies: its 56.5, 33.1, 23.2, 18.9 and 15.7 px at steps 5, 9, 13, 16 and 20 are within 3% of the 55.1,
    32.3, 22.8, 18.7 and 15.6 px measured here. So the zoom steps look like one fixed set, and EXP-005's estimate
    held up.
  - **Steps 1–4 are refused** at the spacing stage: the detector finds 900–1300 crossing candidates but
    estimates the step at 11.5–50 px. The true pitch is about 67, 86 and 124 px (steps 4, 3, 2, carried by
    screen scale) and about 180 px by eye at step 1, and steps 1–2 are beyond `max_spacing_px` (120). Not fixed.
  - **Registration:** every adjacent pair from 5 to 20 registers (residual 0.022–0.079 cells). Of the 120 pairs
    among steps 5–20, 93 register: residual at most 0.142 cells (2.1 px), margin at least 0.457, runner-up at most
    58 votes. The other 27 are refused by `screen_motion`
    (`too-few-inliers`), and none fails at the lattice stage. All 78 non-adjacent offsets equal the sum of the
    adjacent ones.
  - **Widest direct jump** (pitch ratio): 5 → 13 (2.41x), 6 → 14 (2.20), 7 → 15 (2.04), 8 → 16 (1.92), 9 → 17
    (1.83), 10 → 18 (1.75), 11 → 20 (1.71). Every start from 11 reaches 20, and the registrable jumps are
    contiguous. EXP-005, by screen motion only, found 2.07–2.24x at the middle steps and 1.3–1.65x at the close
    end, where its ground was plain. With buildings in view the close end now reaches 2.4–2.6x (screen motion 3 →
    8, 4 → 11, 5 → 13).
  - **Direction matters.** Registration is not symmetric: 5 → 13 passes (106 inliers) and 13 → 5 is refused
    (50). 20 → 12 passes screen motion (84) but is refused `too-few-supporting` (50), while 12 → 20 registers. A
    frame registered against a wider anchor (zooming in) reaches less far than the other way round.
  - **Across sequences:** `pan-mid-002` registers with every ladder step tried: 5, 8–14 and 16. That is a 1.73x
    zoom-in plus a pan to step 5, and 0.58–1.10x to the others. All nine offsets agree with the ladder chain: for
    example, pan-mid-002 → step 5 (−22, −8) plus 5 → 13 (21, 16) is (−1, 8), the direct pan-mid-002 → 13.
    `pan-mid-001`, `-013` and `-014` against steps 12–16 pass screen motion in 11 pairs and are all refused:
    `axes-disagree` in 10 (linear part off identity by 0.18–0.59), `ambiguous-offset` once. Their inliers sit on
    the San Fernando nameplate and resource badges (x 449–595, y 213–293 in pan-mid-001). By eye, those
    shrink less than the ground when zooming out (badge spacing about 60 px at pitch 31, about 50 px at pitch
    18.7), so the lattice map comes out as a scaling, and the refusal is right.

  **Widest zoom: EXP-005's margin did not hold.** At ladder step 20 (pitch 15.6 px, the zoom of EXP-005's
  `build_mode-002`) hull coverage was 0.494, and the old gate refused it. So were steps 17–19 (0.53–0.58) and
  `pan-001..004` (0.48–0.56). Hull coverage falls steadily as the view widens: 0.93 at step 5, 0.73 at 13, 0.49
  at 20. Each of those lattices is right. The pitch is continuous with the ladder (step 17's estimated spacing
  17.4 px against 17.7 expected from step 16 and the screen scale). Predicted crossings sit on the marks on plain
  ground (3x crops of `pan-001` and step 20), and the labels sit on the same ground as at the closer steps
  (crops). What the hull adds as the view widens is buildings, hills, clouds and locked ground, where no
  crossings are seen. After the change, RMS at step 20 is 0.53 px (limit 1.2), against `build_mode-002`'s
  1.105. But `pan-001..003` at the same zoom, with hills in view, reach RMS 1.05–1.11 px and contrast 0.65–0.81
  (limit 0.6): a thin margin remains for wide views with hills.

  **Terrain.**
  - **Locked ground** (the dark-blue areas: a padlock icon tiled over faint grid lines; "locked" is read from
    the icon, not verified) covers much of `pan-mid-007..010` and `pan-004`. `pan-mid-008` and `-010` are
    refused on line contrast (−2.06, −0.15): the fitted lines read lighter than the cells there. `pan-004` fits
    a sheared basis (below). `pan-mid-009`, mostly locked ground, is found with 200 points, the fewest of any
    accepted frame. Screen motion
    across locked ground is weak: 007 → 008 (67 inliers) and 010 → 011 (77) are refused, and the padlock tiling
    repeats, so it fails the ratio test. EXP-005's "large dark-blue area" may have been locked ground too, but
    that is not checked.
  - **Hills, buildings and water:** `pan-mid-011` (hills in build-mode shading, buildings, water at the bottom
    left) is refused with 36 points. `pan-mid-012` (a cloud over a third of the view, dense buildings) is refused
    on axis angle error 26°, so its line-family directions were mis-measured. Why was not investigated.
  - **Registration over terrain:** pairs whose inliers lie on buildings and industries carry the parallax above.
    Over plain ground, at one camera position or under a zoom (the ladder), residuals stay at 0.02–0.14 cells.
    At the wide end of the ladder the same 1–2 px residual is more of a cell: 15 → 20 reads 0.142 against the
    0.15 limit.

  **What did not work, or needed a fix:**
  - **Coverage measured occlusion, not the half-step lattice it exists to catch.** Hull coverage (matched over
    predicted points inside the convex hull of the matches) refused correct lattices at 0.49–0.58. The same
    matched points indexed as a half-step lattice on one axis score 0.24–0.47 on it (frames with at least 100
    points), so there is no room for a threshold between them. New
    acceptance test, `neighbour_coverage`: matched over the predicted points inside the region that have at least
    4 of their 8 lattice neighbours matched (`min_neighbour_coverage` 0.6, `coverage_neighbours` 4). An occluded
    patch drops out except at its rim. A half-step lattice scores exactly 0 by construction: its matched points
    have at most 2 matched neighbours, and its in-between points have 4–6 but are unmatched. On the real frames,
    accepted lattices score 0.85–0.98, and the half-step versions 0.00 on one axis or both. `min_coverage`
    (hull) now defaults to 0.0; the value is still reported, and an old profile's config reproduces its
    results.
  - **That change let a sheared basis through.** `pan-004` (mostly locked ground) fits u at 0° with a 24.2 px
    step, which is u + v of the true lattice. The crossings are the same points, so no coverage measure can tell,
    and the old gate had refused it only by coincidence (hull coverage 0.48). The axis-angle check passed because
    the measured line families were wrong too. `canonicalise` would refuse it in calibration, but `detect_grid`
    should not return it. New acceptance test, `step_ratio`: longer over shorter lattice step at the lattice
    centre, at most `max_step_ratio` 1.25. All accepted frames in EXP-003 to EXP-006 are at 1.00–1.06; `pan-004`
    is at 1.54. It runs last, so the frames refused for other reasons keep their earlier first reason.
  - **Before and after, `detect_grid` on all 106 recon frames:** found 40 before, 47 after. The 7 changes are
    `pan-001..003` and `zoom_ladder-017..020`, all with lines by eye. None of the 68 frames of earlier sessions
    changes outcome, and the found ones keep their points.
  - **Calibration reached less than the registrations allow.** Each frame is tried against the reference and the
    last frame placed, once. On all 38 frames in capture order, with `pan-001` as reference, that placed 4
    frames (`pan-001`, ladder 18–20). Ladder steps 5–17 came before any frame that could bridge to them. New:
    `BoardCalibration.retry_failed(images)` tries the `registration-failed` frames again, pass after pass, until
    a pass places none. Anchors are unchanged, so each newly placed frame opens the next. `tvw-detect calibrate`
    runs it by default (`--no-retry` to skip). Same session: **20 placed** (74 s; three retry passes placed 5, 4
    and 7, and a fourth placed none): `pan-001`, ladder 5–20, and `pan-mid-002..004`, every offset consistent
    with the pairwise results. The ladder alone places 16 frames with or without the retry (steps 5–20; 12 before
    the coverage change), and the pan-mid loop alone places 2.
  - Not changed: the registration thresholds. The residual gate refuses long pan steps whose votes were right in
    every check available. But the parallax that causes it reaches about 0.4 cells on the 787 px step, where the
    vote already splits. Loosening it would trade a safe refusal for an unbounded risk. Not changed either: the
    close-zoom spacing estimate.
  - Slips, corrected before the numbers above: the first version of the evidence test subtracted frame offsets
    from board coordinates (they need none), and assumed 13 → 5 registers because 5 → 13 does.
- **Screenshots / artefacts:** [evidence/exp-006](evidence/exp-006/index.md): eight frames with sidecars, and
  board-overlay crops with labels from the calibration profiles, showing the same labels on the same ground
  across the pan loop and the ladder. Scratch scripts were not kept; the numbers are reproducible with
  `detect_grid`, `register`, `screen_motion` and `tvw-detect calibrate` on the frames named.
- **Conclusion:** on frames with grid lines, calibration is verified across a zoom ladder from 55 px to 15.6 px
  cells (16 steps, offsets consistent along every path, direct jumps up to 2.4x), across pans combined with
  zooms (`pan-mid-002` against the ladder, `pan-001` against step 20), and for a pan loop's return frame against
  its start. The pan loop does not close through chained offsets. Long same-zoom steps over scenery that is
  mostly buildings are refused on parallax, though their votes composed correctly wherever checked, and locked
  ground, hills and clouds stop detection in four loop frames. A sub-cell nudge was not captured. Detection now
  holds at the widest zoom, with a coverage test that measures what it was meant to.
- **Follow-up:**
  1. Same-zoom pan steps of about a quarter screen, plus the sub-cell nudge, which is still missing. Step size
     alone did not decide it: which features matched did (698 px registered at 0.046 cells, 505 px was refused
     at 0.258), so smaller steps raise the odds but are not a guarantee.
  2. Registration against parallax: weight matches by agreement with the ground, or use the grid lines' own
     phase for the fractional part, so long steps can be verified rather than refused.
  3. Close zoom (ladder steps 1–4): fix the spacing estimate (the crossing marks' arms seem to give short
     spacings; not checked) and allow a pitch above 120 px.
  4. Locked ground: the padlock tiling defeats the line contrast and the line-family estimate. Mask it, or
     accept that calibration frames should avoid it.
  5. Try registration both ways (a → b and b → a) before refusing: the ratio test and RANSAC are not symmetric.

---

## 🟩 EXP-007 — Cell classification on the calibrated grid

- **Status:** First detector done, with clear limits. **On held-out frames `plain-ground` and `padlock-tile` are
  reliable, `object` is found in 42% of object cells and never mislabelled as another class when claimed, and
  `dark-terrain` is poor.** 4.2% of held-out cells of a known class get a wrong class, 6.3% come out unknown. The
  labels were made by an agent and **need the user's review**. Three of the four test frames see the same board
  area as the train frames, at another zoom or position.
- **Date:** 2026-12-20. Offline only: no input was sent to the game and nothing was captured.
- **Game version:** Steam build 16681853 (sidecars). In-game version unknown.
- **Level / scenario:** the night-time level of EXP-003 to EXP-006 ("HOLLYWOOD", "San Fernando", "Riverside";
  inference). Frames from the 07:00–07:02 UTC build-mode session (EXP-006), all with the grid lines.
- **Environment:** 1440 x 1080 client area, Windows 11 Pro 10.0.26300, 100% scaling (sidecars). Python 3.12,
  numpy and OpenCV (opencv-python-headless) as in EXP-006, solver 0.1.0. No new dependency.
- **Question / hypothesis:** Given the calibrated lattice, can a classical detector say what each board cell shows,
  with a confidence, and say "unknown" rather than guess? Which visually distinct things are on the board, which
  of them separate cleanly, and how well does it hold on frames it was not tuned on, by zoom?
- **Setup:**
  - Eight frames: `zoom-ladder-005`, `-013`, `-020`, `pan-001` and `pan-mid-002` from
    [evidence/exp-006](evidence/exp-006/index.md) (already committed), and `zoom-ladder-009`, `pan-mid-003`,
    `pan-mid-004` and `pan-mid-009`, added to [evidence/exp-007](evidence/exp-007/index.md). `pan-mid-002` is only
    in the calibration.
  - Two calibration profiles made with `tvw-detect calibrate` and default configs:
    `calibration-session.json` (ladder steps 5, 9, 13, 20, `pan-001`, `pan-mid-002..004`; reference
    `zoom-ladder-005`; every frame placed, offsets equal to EXP-006's up to the change of reference) and
    `calibration-pan-mid-009.json` (that frame alone: it does not register to the others). Paths in them were made
    repository-relative.
  - Split by frame, fixed before any feature was measured. **Train:** `zoom-ladder-005` (pitch 55 px),
    `zoom-ladder-013` (22.8 px), `pan-mid-004` (31 px), `pan-001` (15.6 px). **Test:** `zoom-ladder-009` (32 px),
    `pan-mid-003` (31 px), `zoom-ladder-020` (15.6 px), `pan-mid-009` (31 px, a different board area, mostly
    padlock tiles).
- **Procedure:**
  1. Inventory by eye of the eight frames and the other session frames (below).
  2. Labels: board-labelled crops of each frame (lattice lines every 1, 2 or 5 cells with (u, v) at the cell
     centres) were read by eye, and labels written as board rectangles and single cells, then expanded to cells.
     Cells whose polygon is not fully inside the HUD margins were dropped. Each label file was drawn back on its
     frame and checked. Hill and red cells were labelled from per-cell crops of `zoom-ladder-009` and `-013`; the
     cells both agreed on are used in all the session frames.
  3. Detector (`perception/cells.py`, architecture.md): each cell resampled to a 16 x 16 patch (inset 0.12), seven
     colour and texture features, one diagonal Gaussian per class, tempered posterior, unknown below a confidence or
     beyond a distance.
  4. Thresholds chosen by leave-one-frame-out on the **train files only**: temperature 1, 2, 4, 8, minimum
     confidence 0.5–0.8, maximum distance 18, 24, 36, and the standard-deviation floor (three settings). The choice
     (temperature 4, confidence 0.6, distance 24, floor (3, 2, 2, 1, 1, 3, 3)) traded recall for fewer confident
     errors.
  5. The model fitted on all train files (`tvw-detect cells-fit`) is the packaged `cell_model.json`. The test files
     were then measured once (`tvw-detect cells-eval`). Nothing was changed after that.
  6. `tvw-detect cells` on test frames for the overlays.
- **Observed result:**

  **Inventory.** Visually distinct things on or over the board, by appearance (game meaning only where earlier
  entries record it):

  | Appearance | Where seen | First class set? |
  |---|---|---|
  | Open ground: dark green-grey to violet, smooth, shaded by cloud shadows, the grid lines only | every frame | yes, `plain-ground` |
  | Blue-violet cells with a padlock icon tiled about once per cell ("locked" is read from the icon, EXP-006; not verified) | `pan-mid-009`, `pan-mid-008`, `pan-mid-004` and `pan-001` bottom right, `zoom-ladder-013`/`-020` bottom right | yes, `padlock-tile` |
  | Cells tinted red, often under a tree, rocks or a small building (EXP-001: red cells near buildings and hills while building; meaning unknown) | around the factory, the hills below it, single trees (`zoom-ladder-009` (1, 2) and (−3, 13)) | yes, `red-tile` |
  | Very dark navy cells with jagged edges: hills drawn dark in build mode (EXP-001) and a dark winding ridge inside the padlock area | below the factory, around "HOLLYWOOD", `pan-mid-009` | yes, `dark-terrain` |
  | 3-D objects standing on cells: industries, the town, trees, oil derricks | every frame | yes, `object` (no subtypes) |
  | Cells with fine parallel stripes, lighter or darker than the ground, in strips and patches (EXP-001: "flat hatched tiles") | `pan-mid-004` strips, between the hills, `pan-mid-009` top left | deferred: labelled `other` (14 cells) |
  | Round resource badges with arrows, "0/15"-style counters, town nameplates | over industries and towns | deferred |
  | Roads, a double grey line along the ridge in `pan-mid-009`, water, clouds at the board edge | `pan-001`, `pan-mid-009`, `pan-mid-011` | deferred |
  | Track | none: money is 264,000, the start value (EXP-001), and no track is visible | deferred |

  **Label counts** (agent-labelled, needs user review):

  | Class | Train cells | Test cells |
  |---|---|---|
  | plain-ground | 931 | 895 |
  | padlock-tile | 31 | 178 |
  | red-tile | 21 | 19 |
  | dark-terrain | 20 | 39 |
  | object | 153 | 144 |
  | other (expected unknown) | 9 | 5 |
  | **total** | 1165 | 1280 |

  Of the 1100 test cells in the session profile, 1041 are board cells that are also labelled in a train frame
  (different frame and zoom, same ground). Only `pan-mid-009`'s 180 cells are a separate area.

  **Train, leave one frame out** (the setting chosen): accuracy 0.898, wrong 0.044, unknown 0.061; recall
  plain-ground 1.00, padlock-tile 0.74, red-tile 0.71, dark-terrain 0.55, object 0.41; 4 of 9 `other` cells
  unknown.

  **Test, measured once.** Accuracy is the share of known-class cells given their own class (unknown counts as
  wrong); "wrong" is the share given another class. Recall counts unknown as a miss; precision leaves unknowns out.

  | Class | n | Precision | Recall | Unknown |
  |---|---|---|---|---|
  | plain-ground | 895 | 0.997 | 0.994 | 0.004 |
  | padlock-tile | 178 | 0.919 | 0.955 | 0.045 |
  | red-tile | 19 | 0.750 | 0.632 | 0.368 |
  | dark-terrain | 39 | 0.200 | 0.231 | 0.410 |
  | object | 144 | 1.000 | 0.417 | 0.313 |
  | other | 5 | — | — | 0.200 |
  | **all** | 1280 | accuracy 0.895 | wrong 0.042 | 0.063 |

  Confusion (rows true, columns predicted): plain-ground → 890 plain, 1 padlock, 4 unknown. padlock-tile → 170
  padlock, 8 unknown. red-tile → 12 red, 7 unknown. dark-terrain → 9 dark, **14 padlock**, 16 unknown. object →
  60 object, **35 dark-terrain**, 4 red, 45 unknown. other → 3 plain, 1 dark, 1 unknown.

  **By frame and zoom:**

  | Frame | Pitch | Cells | Accuracy | Wrong | Unknown | Notes |
  |---|---|---|---|---|---|---|
  | pan-mid-003 | 31 px | 335 | 0.943 | 0.030 | 0.027 | object recall 0.45 (9 → dark-terrain) |
  | zoom-ladder-009 | 32 px | 328 | 0.898 | 0.031 | 0.073 | red 0.50, dark 0.36 (9 of 14 unknown), object 0.45 |
  | zoom-ladder-020 | 15.6 px | 437 | 0.876 | 0.051 | 0.073 | padlock 0.83, object 0.37 (17 → dark-terrain), dark precision 0.19 |
  | pan-mid-009 | 31 px | 180 | 0.844 | 0.067 | 0.089 | separate area: padlock 0.98; the ridge's 17 dark cells: 12 → padlock, 5 unknown |

  The widest zoom is the weakest of the session frames: at 15.6 px a cell's patch holds about 12 x 12 screen pixels
  and objects blur into dark terrain.

  **Overlays** ([cells-overlay-crops.png](evidence/exp-007/cells-overlay-crops.png)): around the factory in
  `zoom-ladder-009`, the factory's dark machinery and shadow on its right are classed `dark-terrain`, the badges
  over it partly `red-tile` or unknown, and the hill band below is a mix of dark-terrain and unknown. Hatched cells
  between the hills come out `plain-ground` (seen on the overlay, few of them labelled). In `pan-mid-009` the
  padlock area is uniformly `padlock-tile`, most of the ridge is unknown, and the red film-reel badge over the
  industry is classed `red-tile`.

  **What did not work:**
  - **Dark terrain vs objects vs padlock tiles.** At night the buildings are dark navy, like the hills, and the
    ridge in the padlock area is dark blue-violet, like a dim padlock tile. Mean colour, spread and gradient do not
    separate them. That accounts for most confident errors (35 object → dark-terrain, 14 dark → padlock).
  - **Hatched tiles are not caught as unknown.** 3 of 5 labelled hatched cells in the test files were given `plain-ground`, and in train (leave one
    frame out) only 4 of 9 came out unknown. The stripes are finer than the patch resolution and their tint is close to
    the ground's, so the distance gate does not reach them. Rule 5 is only partly met here: the classifier does not
    know these cells are outside its classes.
  - **Badges** floating over industries are classified as whatever colour they are.
  - Red tiles and dark terrain have few labels (19–39 per split), so their numbers move a lot per cell.
- **Screenshots / artefacts:** [evidence/exp-007](evidence/exp-007/index.md): four frames with sidecars, the two
  calibration profiles, eight label files (`labels/`), and the overlay crops. The packaged model is
  `src/tvw_solver/perception/cell_model.json`. Overlays of every frame regenerate with `tvw-detect cells` into the
  git-ignored `experiments/annotations/`. Scratch scripts (label rendering, prototypes) were not kept; the labels
  and the numbers are reproducible with `tvw-detect cells-fit` and `cells-eval` on the files named.
- **Conclusion:** per-cell classification on the calibrated grid works for the two large, uniform classes (open
  ground, padlock tiles) at every zoom tried, including a separate board area. Objects are found conservatively:
  when the detector says object it was right every time on the test files, but it says so for under half of them.
  Dark terrain is not usable yet. The detector says unknown for about 6% of cells, but not for hatched tiles, which
  it should. The measurement is weaker than it looks: the labels are unreviewed, and most test cells share ground
  with train cells.
- **Follow-up:**
  1. User review of the labels, above all the `dark-terrain` and `red-tile` cells (picked from per-cell crops at
     22.8 and 32 px and reused at 15.6 px), the `object` rectangles (an object's image covers more cells than its
     footprint), and the padlock rectangle in `pan-001`.
  2. More frames from other board areas and another level, daytime if the game has one, so the test does not share
     ground with the training data. A frame with track, a station and a train, so those classes can be added.
  3. Features for the hard pairs: an oriented-stripe energy at screen resolution for hatched tiles; the padlock
     icon by template match; height cues (an object's image extends upward on screen beyond its cell).
  4. Mask the badges and nameplates (they are UI overlays) before classifying.
  5. Use the cell classes to mask locked ground and hills in grid detection and registration (EXP-006 follow-up 4).

---

## 🧗 EXP-008 — Terrain offsets of the game's grid against the flat homography

- **Status:** Done, with gaps. **Where the game draws grid crossings off the board plane, they sit on flat
  terraces at discrete heights: +0.5 and −0.5 cell lengths, each the same in every frame and zoom step that sees
  it (within 0.03), and probably −1.0.** One pinhole camera per frame, read out of the frame's own homography,
  explains the offsets to 0.4–0.8 px. The offset grows in proportion to the pitch, at 0.27–0.38 pitch for half a
  cell. One frame's calibration (`pan-001`) was biased by terrace crossings, by up to 0.25 cells. The dark rock
  hills and the hatched faces show no crossings, so their heights are not measured.
- **Date:** 2026-12-22. Offline only: no input was sent to the game and nothing was captured.
- **Game version:** Steam build 16681853 (sidecars). In-game version unknown.
- **Level / scenario:** the night-time level of EXP-003 to EXP-007, build mode (grid lines on).
- **Environment:** 1440 x 1080 client area, Windows 11 Pro 10.0.26300, 100% scaling (sidecars). Python 3.12,
  numpy and OpenCV as in EXP-006, solver 0.3.0 plus the code below. No new dependency.
- **Question / hypothesis:** Owner feedback: the board overlay is off the picture around hills and cliffs, because
  each frame's cells come from one flat homography while the game draws its grid on 3-D terrain. (1) In which
  screen direction are the game's grid lines off the homography's vertices? (2) How does the offset scale with
  the pitch across zoom? (3) Does it come in steps (levels) or vary smoothly? (4) Does one board vertex get the
  same height in every frame? (5) Do hill grid lines bias the calibration fit? Then: which geometry model should
  `per-cell-geometry` build?
- **Setup:**
  - The eight frames of EXP-007's session profile (`calibration-session.json`: ladder steps 5, 9, 13, 20,
    `pan-001`, `pan-mid-002..004`) and `pan-mid-009` with its own profile.
  - The zoom ladder of 07:00:24–07:00:42 UTC, steps 5–20 (16 frames in the git-ignored
    `experiments/recon/2026-12-20/`; steps 5, 9, 13 and 20 are the committed ones), calibrated afresh with
    `BoardCalibration` against step 5. Every step placed, and the four shared steps came out identical to the
    session profile, so all frames share one board frame. That makes 20 distinct images in the board frame, plus
    `pan-mid-009`.
  - Code: [scripts/exp008_terrain_offsets.py](../scripts/exp008_terrain_offsets.py) (the driver) on
    `perception/terrain.py` (new, tested: the camera fit, crossing patches, patch heights), and
    `grid.crossing_score`, split out of `detect_grid`'s candidate step with no change in behaviour.
- **Procedure:**
  1. By eye: board overlays (flat lattice from the profile) on 2–5x crops, and contrast-stretched crops, around
     the hill band below the factory (`zoom-ladder-009`, `-013`), the terraces of `pan-mid-009` and the hatched
     strip across `pan-mid-004`.
  2. **Camera.** A homography from the board plane fixes a pinhole camera once the principal point is given:
     with square pixels the board's u and v axes must be orthogonal in camera space, which gives the focal length
     (`fit_camera`). The equal-length condition is then a free check (`axis_ratio`). Two principal points were
     tried: the client-area centre (720, 540), and a point on the board's horizon, which is the camera that keeps
     the board's vertical vertical on screen. The homography alone cannot choose between them; the terrain does
     (below).
  3. **Crossings.** The crossing score of `detect_grid` (steps 2–4, `grid.crossing_score`), its local maxima above
     0.15 of its 99.5th percentile (the detector's own rule), non-maximum suppression over a fifth of the pitch.
  4. **Patches.** Crossings one board step apart (through the frame's homography) whose fractional board
     coordinates agree within 0.12 cells are linked; groups of 12 or more are patches. A patch is grid drawn on
     one plane parallel to the board. Its phase is the circular mean of the fractional coordinates.
  5. **Heights.** For each patch, every integer relabelling (a, b) with |a|, |b| ≤ 6, and for each one height z
     by least squares through the camera; the best and the runner-up ("alias") are kept with their RMS
     (`fit_patch_height`). A screen offset alone is ambiguous: at this camera, a rise of about two cells lands a
     vertex on another vertex's flat position. The period changes across the screen with the perspective, so over
     a patch the wrong relabellings leave larger residuals. Then each crossing's own height (`vertex_heights`).
  6. **Across frames.** The fitted patch height of every board vertex in every distinct image, compared per vertex.
  7. **Bias.** Each frame's homography refitted on its main flat patch only (residual cut 2 px, as in the
     detector), compared with the stored one over the frame, and the frame measured again where it moved more than
     0.1 pitch.
  8. Overlay crops: raw | flat lattice and crossings | the camera's lattice at the fitted heights.
  9. Vertical references, by eye and with a 2-D FFT of 25–55 px patches: the hatching on cliff faces, the factory
     chimney and an oil derrick seen at three screen positions.
- **Observed result:**

  **What the terrain looks like in build mode** (appearance only). The board is not one plane: there are flat
  areas at different levels, joined by faces with fine stripes (the "hatched tiles" of EXP-001/007). On
  `pan-mid-004` a hatched strip runs across the view, and the crossings above it sit off the flat lattice while
  those below sit on it ([crop](evidence/exp-008/pan-mid-004-860-280.png)). The dark rock hills of EXP-007
  (`dark-terrain`) carry no visible grid lines, and neither do the hatched faces.

  **Camera** (centred principal point; all 25 frame entries in
  [results.json](evidence/exp-008/results.json)):

  | Frames | Pitch (px) | Focal length (px) | Elevation | Camera distance (cells) | Horizon (y px) |
  |---|---|---|---|---|---|
  | ladder steps 5–20 | 55.1 → 15.6 | 4069–4105 | 54.74–54.83° | 68 → 238 | −5233 to −5266 |
  | `pan-mid-002..004`, `pan-mid-009` | 31.2–31.4 | 4091–4099 | 54.74–54.78° | 119–120 | −5249 to −5267 |
  | `pan-001` (biased, below) | 15.6 | 4130 (4110 refitted) | 55.23° (54.76° refitted) | 242 | −5412 |

  The equal-length check holds to 0.999–1.001 (`pan-001`: 1.009). So across a 3.5x zoom the camera keeps its
  angle and focal length, and only its distance changes (inference: zoom moves the camera along its axis). The
  elevation, 54.7°, is the angle whose tangent is √2, the classic isometric view; that may be a coincidence.
  The horizon of every frame sits 5,800 px above the screen centre. The other camera, with the principal point
  on that horizon, has a focal length of 7063–7250 px and keeps verticals vertical.

  **Heights** (centred camera; z in cell lengths, positive towards the camera; RMS of the patch fit against the
  next-best relabelling; patches of 20 or more crossings with RMS ≤ 1.5 px, distinct images):

  | Patch (board u, v) | Images | z (cells) | RMS / alias RMS (px) | Per-crossing z spread (SD) | Offset (pitch) | Offset (px) |
  |---|---|---|---|---|---|---|
  | Terrace, u 3–31, v 40–64 (`pan-mid-004`: u 13–54, v 33–64) | ladder 12–20, `pan-mid-003`, `-004`; `pan-001` refitted | **+0.483 to +0.512**; `pan-001` +0.493 | 0.41–0.82 / 1.95–8.61 | 0.016–0.031 | 0.351–0.383 | 8.4 at pitch 24.6 → 5.0 at 15.6; 10.4 at 31.2 |
  | Lower area, u 28–44, v −5 to 23 | ladder 8–20; `pan-001` refitted | **−0.460 to −0.504**; `pan-001` −0.493 | 0.56–1.11 / 3.22–8.27 | 0.017–0.059 | 0.267–0.283 | 10.4 at pitch 36.0 → 4.4 at 15.6 |
  | Lower area, u 29–38, v −4 to 8 | ladder 19, 20 | −0.449, −0.482 | 0.65–0.66 / 1.31–1.69 | 0.042 | 0.25–0.27 | 4.2–4.5 |
  | Locked ground edge, u 30–36, v −11 to −4 | ladder 18, 19, 20 | −0.968, −0.956, −0.916 (alias −3.4 to −3.5) | 0.50–0.70 / 0.70–0.83 | 0.04–0.06 | 0.48–0.50 | 8.3–9.3 |
  | u 40–52, v 0–16 | ladder 18–20 | −1.23 to −1.31 | 1.26–1.84 / 2.2–2.8 | 0.04 | — | — |

  The main flat patch of each frame fits at RMS 0.37–1.06 px with per-crossing spread 0.012–0.032 cells, so the
  terraces fit about as well as the ground itself. The first three rows are well resolved (the alias is at least
  twice the best RMS, mostly 4–10x). The locked-ground row is weakly resolved: its alias, 3.4 cells lower, fits
  only 0.1–0.3 px worse. The last row fits worse than flat ground and is unresolved (it may mix two levels).

  **(1) Direction.** Every offset lies along the camera's vertical at that point: the median distance of a
  crossing from its projected vertical is 0.07–0.70 px on the 31 well-resolved off-plane patches. Raised ground moves up the
  screen, lowered ground down. The vertical converges on a point about 2,900 px below the screen centre (y ≈
  3,440), so the offset leans away from the centre column: +8 to +10° from vertical for the terrace at x ≈
  1,180–1,300, +6 to +11° for the lower area at x ≈ 1,000–1,200, and about 0° for the patches near x = 720.
  The other camera (verticals kept vertical) fits worse in 23 of the 30 off-plane patches, for example 0.56 against
  1.53 px (`ladder-010`, lower area), 0.69 against 1.39 px (`pan-mid-004`, terrace), and better in three: the
  unresolved patch, `pan-001`'s biased one and a padlock patch in `pan-mid-004`. It ties in four, all within 110 px
  of the centre column, where the two predict the same direction. An oil derrick agrees: its tower's left edge
  leans about +15°, +9° and +5° at x = 1,250, 1,022 and 655 (`zoom-ladder-005`, `-009`, `pan-mid-003`, read by
  eye), where the camera predicts +11.9°, +6.4° and −1.5° plus the tower's own taper. The stripes on hatched
  faces do not: they lean 0 to +2° where the camera predicts −5 to −8.5° (five patches in `pan-mid-009` and
  `zoom-ladder-009`). So the hatching is not a vertical reference (it may not be vertical in 3-D; not known).

  **(2) Scaling with pitch.** The offset in pixels is proportional to the pitch: the lower area moves 10.4 px at
  pitch 36.0 and 4.4 px at 15.6, 0.267–0.283 pitch at every ladder step from 8 to 20; the terrace 0.351–0.383
  pitch from step 12 to 20. In height units the patches read the same at every zoom step (−0.488 to −0.504 for
  the lower area from step 8 to 17; −0.474, −0.486 and −0.460 at steps 18, 19 and 20). The offset per cell of height differs across
  the screen (0.27 pitch per half cell low on the screen, 0.37 high up), as the camera predicts for the ray angle;
  it does not change with zoom, since the camera angle does not.

  **(3) Steps or smooth.** Steps, where crossings are seen. Each patch is flat (per-crossing spread 0.016–0.059
  cells, the same as flat ground), patches sit at −1 (weak), −0.5, 0 and +0.5, and they are separated by the
  hatched faces with no crossings, which look like vertical walls in the crops. No patch drifts in height across
  its extent. Whether slopes exist (ground whose height varies smoothly) is not measured: if there are any, the
  game draws no grid crossings on them in these frames. Whether every level is a multiple of 0.5 is not known:
  only these levels were seen, and the −1 level is weakly resolved.

  **(4) Same height in every frame.** Yes. Of 2,833 board vertices with a patch height in two or more distinct
  images (19 images, `pan-001` left out by the bias rule), the per-vertex range has median 0.002 and 99th
  percentile 0.054 cells. For the 615 off-plane vertices: median 0.029, 90th percentile 0.051, 99th 0.087. Nine
  vertices disagree by more than 0.25: six sit on a terrace edge and get the upper level in one frame and the
  lower in another (a vertex at the top of a wall and the one at its foot share a board (u, v)), three belong to
  the unresolved patch.

  **(5) Bias of the calibration fit.** Refitted on its flat patch alone, each frame's homography moves by at
  most 0.17 px (0.008 pitch) at steps 5–17 and on `pan-mid-002..004`, and by 0.32–0.76 px (0.020–0.049 pitch) at
  steps 18–20. Of their off-plane crossings, one (at step 18) lies within the detector's 2 px residual cut. **`pan-001` is
  biased:** median 1.21 px, maximum 3.88 px (0.25 pitch); 473 of its 746 off-plane crossings lie within 2 px of
  its stored lattice, so the fit took them in. Its camera reads elevation 55.23° and focal 4130 px against
  54.76° and 4110 px after the refit, in line with every other frame. Measured on the refit, its terrace and lower
  area read +0.493 and −0.493 (before: +0.116 and −0.369). This is EXP-006's "thin margin" at the widest zoom
  (RMS 1.11 px against 1.2): the terrace in view pulled the plane
  ([crop](evidence/exp-008/pan-001-1040-110.png): on the terrace the crossings sit on the stored lattice and off
  the refitted one).

  **What did not work, or is not covered:**
  - **The hill band the owner pointed at.** Around the dark rock hills below the factory (`zoom-ladder-009`,
    `-013`) the crossing maxima are scattered and form no patch: no grid crossings are drawn on the rocks or on
    the hatched faces, and the light flat tiles between them show none either
    ([crop](evidence/exp-008/zoom-ladder-009-400-820.png)). Heights there are unmeasured. The tile edges are
    visible, so a later measurement could fit them instead of crossings.
  - **Locked ground.** The padlock icon gives crossing-score maxima that are not crossings. `pan-mid-009`'s own
    calibration rests on locked ground (200 points), and its patches fit at RMS 2–11 px: left out. Locked-ground
    patches elsewhere fit poorly too, except the weak −0.9 row above.
  - **A first attempt** searched a window of 0.45 pitch around each predicted vertex for the strongest crossing.
    On the plain it found the vertex (90% within 0.007 pitch), but around buildings and hills it picked clutter,
    and a window that small cannot see a shift of half a period. Patches replaced it.
  - The model's z is in cell lengths under the centred camera. The other camera reads the terrace as +1.40 with
    a relabelling of (1, −1); it fits worse, so it is not used, but the absolute scale rests on that comparison.
- **Screenshots / artefacts:** [evidence/exp-008](evidence/exp-008/index.md): `results.json` (every frame's camera,
  patches, heights, bias check, the remeasured `pan-001` and the cross-frame comparison) and five overlay crops.
  Regenerate with `python scripts/exp008_terrain_offsets.py --recon experiments/recon/2026-12-20` (without
  `--recon`, only the committed frames).
- **Conclusion:** the offset is height. Each frame's homography is the ground plane of a pinhole camera at a fixed
  angle (54.7°, focal length about 4,100 px with the principal point at the screen centre), and the game draws
  its grid on flat terraces above and below that plane. A terrace's offset is along the camera's vertical,
  proportional to the pitch, and the same in height units at every zoom and position. Where crossings are seen,
  heights come in steps of half a cell length (+0.5, −0.5, probably −1.0), flat within each terrace and joined by
  walls. A homography fitted with a terrace in view can be pulled off the ground, as in `pan-001`.
- **Recommended model for `per-cell-geometry`:**
  1. **Camera per frame:** `fit_camera(board_to_screen, (720, 540))`. Check each frame's focal length and
     elevation against the session's (4069–4130 px and 54.7–54.8° so far); a frame outside is suspect.
  2. **Ground homography from flat crossings only:** after calibration, split the frame's crossings into patches
     and refit the homography on the main flat patch (the `pan-001` fix). Keep the board offset from
     registration.
  3. **A height per cell, not per shared vertex:** each cell has its own four corner heights, in cell lengths,
     equal for a terrace cell. The cell's polygon is its four corners projected at those heights. A shared
     per-vertex height cannot draw a wall: the vertex at the top of a wall and the one at its foot share a board
     (u, v) (the six edge disagreements above), so shared vertices would turn every cliff into a slope. Four
     corners per cell still allow a slope, if the owner confirms the game has them.
  4. **Quantise to 0.5 cell lengths,** storing the measured value and its source (detector or human) beside it.
     The detector sets a cell when all four of its corners belong to a patch with RMS ≤ 1 px and an alias RMS at
     least twice the best; otherwise the cell stays at its stored height or at 0 with "height unknown".
  5. **Store heights in the board map** (board coordinates), so they hold across frames and zoom: (4) shows the
     same height for the same vertex in every frame.
  6. **By hand where no crossings show** (rock hills, hatched faces, buildings, locked ground): the studio height
     tool raises or lowers cells in steps of 0.5.
  7. Expected gain, for the acceptance check: on the measured terraces the flat overlay is off by 0.27–0.38
     pitch (4–10 px); the height model brings that to the patch RMS, 0.4–0.8 px.
- **Open questions for the owner** (in the game):
  1. Are heights in fixed levels? Is half a cell the step (is there a terraform tool, or a level editor, that
     shows it)?
  2. What are the striped ("hatched") faces: vertical cliffs, slopes, or a build-mode mark for unbuildable cells?
     Can track go up or down them?
  3. Are the dark rock hills impassable, and is there ground under them at a level?
  4. Is locked ground lower than the unlocked ground next to it (it read about −0.95 at one edge)?
  5. Does the camera ever tilt as it zooms (16 steps showed none), or can it be rotated?
- **Follow-up:**
  1. `per-cell-geometry`: the model above, with the acceptance numbers measured on the EXP-007 frames.
  2. Heights where no crossings show: fit the visible tile edges (the hatched faces' top and bottom edges) with
     the same camera, or take them by hand.
  3. A daytime level or another board area with hills, to see more levels and any slopes.
- **EXP-008 follow-up (2026-12-22, `per-cell-geometry`):** the geometry model is built
  (`perception/cell_geometry.py`, board map schema 3), on the owner's model rather than recommendation 3: every
  cell holds its own 4 corners, but a corner is *linked* by default to a shared vertex table, and a person can
  unlink one to distort a single cell (so a wall can still be drawn; a cliff is a cell stretched between its
  neighbours). The six top-of-wall/foot-of-wall vertices that disagree between frames are left unknown by the rule
  "known when every clear reading agrees". Overlay geometry only: no height is read as a level or a build rule.
  Offline; same frames, no input sent to the game.
  - **Measure:** for each crossing of a patch fitting at RMS ≤ 1.5 px, the distance to the nearest drawn cell
    corner. `flat`: the profile homography (before). `own`: the frame's camera (homography refitted on its flat
    crossings) with its own clear readings, the overlay `GET /api/frames/cells` serves without a map. `held out`:
    the same camera with the vertex table of the *other seven* session frames only. Off-plane: crossings of patches
    at |z| > 0.25. Script [exp008_geometry_followup.py](../scripts/exp008_geometry_followup.py), numbers in
    [geometry-followup.json](evidence/exp-008/geometry-followup.json).

    | Frame | Off-plane crossings | flat: mean / median / p95 (px) | own: mean / median / p95 | held out: mean / median / p95 |
    |---|---|---|---|---|
    | `pan-mid-003` | 73 | 10.60 / 10.60 / 10.95 | 0.70 / 0.13 / 1.57 | 0.78 / 0.13 / 1.90 |
    | `pan-mid-004` | 438 | 10.56 / 10.56 / 11.22 | 1.30 / 0.38 / 13.74 | 6.94 / 9.96 / 11.21 |
    | `zoom-ladder-009` | 41 | 9.99 / 9.64 / 10.64 | 1.18 / 0.14 / 1.54 | 1.30 / 0.14 / 1.91 |
    | `zoom-ladder-013` | 190 | 7.06 / 6.86 / 8.08 | 0.62 / 0.24 / 1.76 | 0.96 / 0.25 / 6.81 |
    | `zoom-ladder-020` | 526 | 5.02 / 5.03 / 6.65 | 0.74 / 0.20 / 2.02 | 1.11 / 0.22 / 5.69 |
    | `pan-001` | 697 | 1.83 / 1.61 / 3.78 | 0.38 / 0.20 / 1.40 | 2.06 / 0.36 / 5.31 |

    Over all crossings (flat ground included) the mean goes from 0.72–4.46 px to 0.30–0.70 px on these six frames;
    the two frames with no terrace in view (`zoom-ladder-005`, `pan-mid-002`) do not change.
  - **Reading it:** on the terraces the overlay goes from about one third of a pitch off (5–11 px) to a median of
    0.1–0.4 px, as EXP-008 predicted. Held out, the other frames' table is as good where they saw the vertex
    (`pan-mid-003`, `zoom-ladder-009`). `pan-mid-004`'s terrace (u 13–54) is mostly outside the other frames, so held
    out it stays flat there (median 9.96 px); the served map fills such vertices from the frame's own reading.
    `pan-001` gains from the ground refit (its homography moves by up to 2.42 px). Its held-out number is worse
    than flat on the off-plane crossings (mean 2.06 against 1.83 px); why was not investigated. The tail of
    `pan-mid-004` (p95 13.7 px) is two patches that fit but do not snap (z −0.34 at RMS 0.98, and +1.88 / −1.05 fitting
    worse than 1 px), left flat and unknown on purpose.
  - **Not covered:** the dark rock hills and hatched faces still have no crossings, so their cells are interpolated
    or flat until a person shapes them in the studio's geometry mode. The cell classifier still samples the flat
    polygon (unchanged by this work).
