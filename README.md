# 🚂 Train Valley World Solver

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?logo=opensourceinitiative&logoColor=white)](LICENSE)
[![Status: Pre-alpha](https://img.shields.io/badge/Status-Pre--alpha-orange.svg)](TODO.md)
[![Python](https://img.shields.io/badge/Python-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-DE5FE9.svg?logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![pytest](https://img.shields.io/badge/pytest-0A9EDC.svg?logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF.svg?logo=githubactions&logoColor=white)](https://docs.github.com/actions)

## 🎯 Objective

An autonomous game-playing research project for **Train Valley World**. The goal is to build a Python system that
observes the Windows game, reconstructs level state, plans railway/logistics solutions, executes actions, and
verifies outcomes against configurable criteria.

> [!NOTE]
> **Status: pre-alpha.** This is a project bootstrap. Game mechanics, screen geometry, interaction semantics,
> supported level types and scoring rules have not yet been experimentally verified. Treat them as unknown until
> observed and documented. See [TODO.md](TODO.md).

## 🧩 Scope

**Goals:**

- Interact with the Windows desktop application through a controlled input layer.
- Use computer vision to interpret screenshots and game state.
- Represent maps, stations, routes, trains, objectives and constraints in a machine-readable model.
- Solve levels with search, graph algorithms, constraint optimisation and, where useful, ML.
- Execute plans and verify results in the live game.
- Build reusable datasets and evaluation tools to improve reliability.

> [!NOTE]
> **Guiding principle: build a reliable solver first; add learning where it demonstrably improves performance.**
> Do not assume a neural network is required for every problem. Classical graph search and optimisation may be more
> accurate, explainable and sample-efficient for route planning.

**Not goals** (for the initial prototype): a general-purpose Windows desktop agent; training a large model before a
reliable data collection pipeline exists; assuming access to game source code, internal APIs or a simulator; solving
every level type before one representative level is understood; optimising for speed before correctness and
repeatability. See [docs/project-context.md](docs/project-context.md#-non-goals-for-the-initial-prototype).

## 🛠️ Technology direction

- Python 3.12+ (confirm compatibility before pinning)
- OpenCV and NumPy for image processing
- PyTorch as the likely deep-learning framework, subject to a small feasibility spike
- NetworkX and/or custom graph algorithms for network planning
- PyAutoGUI or a more robust Windows input backend for interaction
- Pydantic/dataclasses for typed state models
- pytest for unit and integration tests

These are candidate technologies, not immutable decisions. Validate Windows compatibility, input reliability and
licensing before adoption.

## 🚀 Quick start

In PowerShell on Windows, the venv's tools are in `.venv\Scripts`:

```powershell
uv venv
uv pip install -e ".[dev]"
.venv\Scripts\pytest
```

On Linux and macOS they are in `.venv/bin`. Each work session, and each agent, gets its own branch and worktree
from [repo-kit](https://github.com/GreenMachine582/repo-kit):

```bash
rk wt start <type/desc>    # e.g. rk wt start feat/window-capture
```

Copy [config/criteria.example.yaml](config/criteria.example.yaml) to a working criteria file and adapt it once the
game's objective model is understood.

### 📸 Recording a recon session

`tvw-recon` saves a screenshot of the game window plus a JSON sidecar (window geometry, DPI, Windows version,
monitors, the game exe's version resource, the game version and where it came from, solver version) into
`experiments/recon/<session>/`, which git ignores:

```powershell
.venv\Scripts\tvw-recon env --window-title "Train Valley World"
.venv\Scripts\tvw-recon capture --window-title "Train Valley World" --label main-menu --delay 5
```

The window title shown is a guess, not yet checked against the game. Use `--delay` to bring the game to the
front: a window that isn't in the foreground is refused, because the grab would copy whatever covers it.
`env` still records the exe when no window matches, by finding the process `Train Valley World.exe`
(`--process-name`). The exe's own version is the Unity engine's, so the game version is taken from
`--game-version` if you give it (read it from the game), else from the Steam build id, else `unknown`.

For many shots, leave the game in front and use hotkey mode. Each press of the capture key saves a frame with
the same checks as `capture`, prints the path (or why it was refused) and beeps; a refused press can just be
repeated. The quit key or Ctrl+C in the terminal ends it:

```powershell
# level-01-001, level-01-002, ... on Ctrl+Alt+S; Ctrl+Alt+Q stops
.venv\Scripts\tvw-recon hotkey --label level-01 --game-version 1.0.0

# grid-off/grid-on pairs: grid-off-001, grid-on-001, grid-off-002, ...; toggle the grid between presses
.venv\Scripts\tvw-recon hotkey --labels grid-off,grid-on --capture-key f9 --quit-key shift+f9
```

While it runs, the hotkeys are taken from every program: the game won't see them. Pick keys the game doesn't
use (`--capture-key`, `--quit-key`, e.g. `ctrl+alt+s`, `f9`). `--quiet` turns the beeps off.
Details are in [EXP-001](experiments/experiment-log.md#-exp-001--initial-reconnaissance) and
[architecture.md](docs/architecture.md#capture).

### 📐 Detecting the grid in a saved frame

`tvw-detect` fits the build-mode grid lattice to a saved frame, offline. It prints the model (a homography from
grid cells to pixels, the board region in view and the confidence measurements) or the reason it refused, and
writes an overlay and the JSON into `experiments/annotations/`, which git ignores:

```powershell
.venv\Scripts\tvw-detect grid experiments\evidence\exp-002\pair-016-grid-on.png
# or with a frame from the same camera position without the grid lines
.venv\Scripts\tvw-detect grid experiments\evidence\exp-002\pair-016-grid-on.png --reference experiments\evidence\exp-002\pair-016-grid-off.png
```

It exits 0 when it finds the grid and 2 when it doesn't. The grid lines must be drawn in the frame (the game
shows them in build modes); thresholds can be overridden with `--config file.json`. How it works and how well:
[EXP-003](experiments/experiment-log.md#-exp-003--grid-characterisation-and-lattice-detection-on-saved-pairs)
and [architecture.md](docs/architecture.md#perception).

### 🧭 Board coordinates across frames

One frame's lattice numbers its cells from an arbitrary origin, so after a pan or zoom the same cell gets new
numbers. `tvw-detect calibrate` anchors one board coordinate frame to a reference frame and registers each
other frame into it. It writes a calibration profile (`calibration.json`, with a board-to-screen homography
per frame) and overlays with board (u, v) labels:

```powershell
.venv\Scripts\tvw-detect calibrate experiments\evidence\exp-002\pair-016-grid-on.png experiments\evidence\exp-004\pair-017-grid-off.png experiments\evidence\exp-004\pair-017-grid-on.png
```

It exits 0 when every frame is placed and 2 when some are not, listing them. Frames must show the grid lines and
overlap the reference or the last frame placed. Frames that failed to register are retried once others are
placed (`--no-retry` turns this off). Details: [EXP-004](experiments/experiment-log.md#-exp-004--board-calibration-across-camera-moves)
and [architecture.md](docs/architecture.md#board-calibration-implemented).

### 🟩 Classifying board cells

`tvw-detect cells` sorts every board cell of a frame into a small set of classes named by how they look
(`plain-ground`, `padlock-tile`, `red-tile`, `dark-terrain`, `object`), or `unknown` when it is unsure. What
these mean in the game is not verified. It places the frame in a calibration profile (`--calibration`), or
calibrates the frame alone, then writes `<stem>.cells.json` (each cell's class, confidence and provenance) and
`<stem>.cells-overlay.png`:

```powershell
.venv\Scripts\tvw-detect cells experiments\evidence\exp-007\zoom-ladder-009.png --calibration experiments\evidence\exp-007\calibration-session.json
```

It exits 0 when the cells were classified and 2 when the frame did not calibrate. `tvw-detect cells-fit` fits
the model on label files, and `tvw-detect cells-eval` measures it on them (run both from the repository root). The
EXP-007 labels were made by an agent and still need review. Details:
[EXP-007](experiments/experiment-log.md#-exp-007--cell-classification-on-the-calibrated-grid) and
[architecture.md](docs/architecture.md#cell-classification-implemented).

### Perception studio

`tvw-studio` serves a local web GUI (labelling, board cross-checking and pipeline tuning are being built, see
Phase 1S in [TODO.md](TODO.md)). It needs the optional `gui` extra and binds `127.0.0.1` only:

```powershell
uv pip install --python .venv/Scripts/python.exe -e ".[gui]"
.venv\Scripts\tvw-studio --root . --port 8765
```

The studio serves the repository it is pointed at (`--root`, default the current folder): frames, label files
(`tvw-cell-labels`), board maps and calibration profiles under it, and writes only label and board-map `.json`
files inside it. The API is implemented in full (try `http://127.0.0.1:8765/docs`). The API contract is [docs/studio-api.md](docs/studio-api.md); the choice of FastAPI is ADR-006.

## 📚 Docs

| Doc | Covers |
|---|---|
| [AGENTS.md](AGENTS.md) | 🤖 Operating rules, engineering expectations, module boundaries and the definition of done |
| [CLAUDE.md](CLAUDE.md) | 🧑‍💻 The agent workflow for Claude sessions: worktrees, checks, PRs |
| [docs/project-context.md](docs/project-context.md) | 🎮 Scope, vision, capabilities, non-goals and the key unknowns |
| [docs/architecture.md](docs/architecture.md) | 🏗️ The closed loop, components, interfaces and repository layout |
| [docs/cell-classes.md](docs/cell-classes.md) | 🧱 What a board cell can show: the class catalogue, candidates and label corrections |
| [docs/roadmap.md](docs/roadmap.md) | 🗺️ The staged plan, Phases 0 to 6, and their exit criteria |
| [docs/decisions.md](docs/decisions.md) | 🧭 Architecture decision records |
| [docs/studio-api.md](docs/studio-api.md) | 🧰 The perception studio's API contract: endpoints, models and errors |
| [docs/pipelines.md](docs/pipelines.md) | 🔌 The detectors as Vision Workbench pipelines, and how they compare |
| [experiments/experiment-log.md](experiments/experiment-log.md) | 🧪 Experiments, their setup and the evidence they produced |
| [config/criteria.example.yaml](config/criteria.example.yaml) | ⚙️ Example solver criteria: hard constraints and optimisation priorities |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 🤝 Branches, commits, PRs and releases |
| [REVIEW.md](REVIEW.md) | 🔎 Review rules for humans and agents |

## 🗺️ Status & Roadmap

Open work, by phase, is in [TODO.md](TODO.md). Shipped versions are in `CHANGELOG.md` and on the
[Releases page](https://github.com/GreenMachine582/train-valley-world-solver/releases). Branches, PRs and releases
are in [CONTRIBUTING.md](CONTRIBUTING.md).

## 📄 Licence

[MIT](LICENSE) © 2026 Matthew Johnson
