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

- `find_window(title_substring, system=None) -> WindowInfo | None`: the one visible, uncloaked window whose
  title contains the text (case-insensitive), skipping this process's own windows. If several match and one
  matches exactly, that one wins; otherwise it raises `AmbiguousWindowError` rather than guess.
- `capture_frame(window, *, grabber=None, session=None, region=CLIENT, require_foreground=True) -> Frame`
- `environment_info(window=None, system=None) -> dict`: Windows version, monitors, primary resolution, DPI
  scaling, process DPI awareness, the game executable's path and file version (or `"unknown"`), Python and
  solver versions.
- `CaptureSession(last_hash)`: remembers the previous frame's content hash for stale-frame checks.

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
package imports on Linux) and `Grabber` (`MssGrabber`). Unit tests use fakes for both.

`tvw-recon` (`src/tvw_solver/recon_cli.py`) wraps these for Phase 0: `tvw-recon capture` saves
`<UTC timestamp>-<label>.png` and a JSON sidecar (frame metadata, window, environment, capture backend, solver
version) into `experiments/recon/<session>/`, and `tvw-recon env` prints the environment as JSON. The default
window title `Train Valley World` is an unverified assumption; pass `--window-title` to override it.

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
