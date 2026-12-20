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

Interface concept:

- `capture_frame() -> Frame`
- `get_window_geometry() -> WindowGeometry`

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
