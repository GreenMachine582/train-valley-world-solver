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

Interface concept:

- `perceive(frame: Frame) -> Observation`

Keep classical CV, OCR and neural inference interchangeable behind this boundary.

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
