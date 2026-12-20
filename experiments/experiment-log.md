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
