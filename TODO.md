[← Back to README](README.md)

# 📋 TODO

Open work, by phase. The list between the markers below is generated from [tasks.toml](tasks.toml) by
`rk tasks render`: edit `tasks.toml`, not this block. The narrative behind each phase is in
[docs/roadmap.md](docs/roadmap.md). Tasks owned by **(you)** need someone at the live game.

<!-- >>> repo-kit: tasks -->
## Phase 0: Game reconnaissance

**Goal:** understand the game and establish a repeatable test environment.

Done when one representative level can be described manually, the core UI states and a minimal action vocabulary are documented, and unknown mechanics are clearly listed.

- [ ] **(you)** Capture screenshots of menus, a representative level and results
- [ ] **(you)** Manually test the available actions and document their effects
- [ ] **(you)** Determine pause, action cost, undo and failure behaviour
- [ ] **(any)** Write a small evidence-backed game mechanics reference
- [ ] **(you)** Capture the screens and states EXP-001 missed

## Phase 1: Capture and perception baseline

**Goal:** reliably capture and interpret a static level.

Done when repeated captures produce stable geometry, a static level can be represented as structured data, and detection errors can be inspected and measured.

- [ ] **(any)** Close the calibration gaps EXP-006 left open
- [ ] **(you)** Fill the cell class catalogue and review the EXP-007 labels
- [ ] **(you)** Capture a second level with track, a station and a train
- [ ] **(any)** Second cell detector from the reviewed labels and the catalogue
- [ ] **(any)** Add OCR only where text extraction is necessary
- [ ] **(any)** Save annotated screenshots with confidence information

## Phase 1S: Perception studio

**Goal:** label, cross-check and validate the extracted board interactively, and inspect the CV pipeline stage by stage.

Done when the owner can label cells, see one board cell across every frame that shows it, mark the board map validated, and tune detector configs from a local web GUI.

- [ ] **(any)** Scaffold the perception studio web app and its API contract
- [ ] **(any)** Define the board map file, one record per board cell
- [ ] **(any)** Serve frames, cells, detections, labels and the map over the API
- [ ] **(any)** Label cells on a frame in the studio
- [ ] **(any)** Cross-reference board cells across frames and validate the map
- [ ] **(any)** Inspect and tune the CV pipeline stage by stage
- [ ] **(any)** Show detector evaluation in the studio
- [ ] **(you)** Label and validate the EXP-007 frames in the studio
- [ ] **(you)** Try a CV node editor as a scratchpad for filters

## Phase 2: Internal model and offline solver

**Goal:** solve a simplified level representation without controlling the game.

Done when the planner solves known test maps, invalid plans are rejected, and results are reproducible and explainable.

- [ ] **(any)** Define typed map, station, objective and constraint models
- [ ] **(any)** Build a graph representation from map data
- [ ] **(any)** Implement a baseline path and network planner
- [ ] **(any)** Add feasibility checks and objective scoring
- [ ] **(any)** Create synthetic map fixtures and unit tests

## Phase 3: Controlled game interaction

**Goal:** execute a small, verified sequence in the live application.

Done when a known action sequence can be executed repeatably, and divergence is detected rather than silently ignored.

- [ ] **(any)** Implement a replaceable input backend
- [ ] **(any)** Calibrate UI interaction coordinates
- [ ] **(any)** Add action preconditions and post-action observation
- [ ] **(any)** Add pause, stop and failure handling
- [ ] **(you)** Execute and verify one simple action at a time

## Phase 4: Closed-loop solving

**Goal:** complete one representative level against explicit criteria.

Done when one representative level can be completed end-to-end, success is confirmed by the game, and failures are diagnosable from logs and screenshots.

- [ ] **(any)** Connect perception, model, planner, executor and verifier
- [ ] **(any)** Re-plan when observations differ from predictions
- [ ] **(any)** Track dynamic state if the level requires it
- [ ] **(any)** Record full run traces and outcome metrics

## Phase 5: Dataset and ML

**Goal:** introduce learning where it improves measurable performance.

Done when ML has a measured advantage on a defined task, evaluation is separated from training data, and model inference is integrated without coupling it to planning or control.

- [ ] **(any)** Build a dataset from captured frames and verified annotations
- [ ] **(any)** Define labels and annotation guidelines
- [ ] **(any)** Benchmark classical CV against learned detection or segmentation
- [ ] **(any)** Explore imitation or reinforcement learning
- [ ] **(any)** Track model versions and evaluation results

## Phase 6: Robustness and broader coverage

**Goal:** support more level types and operating conditions.

Done when the tasks below hold, with completion rate, solve quality and runtime measured by regression benchmarks.

- [ ] **(any)** Test multiple resolutions and UI scales
- [ ] **(any)** Handle camera movement, animations and overlays
- [ ] **(any)** Expand objective and constraint support
- [ ] **(any)** Add recovery strategies and regression benchmarks
- [ ] **(any)** Measure completion rate, solve quality and runtime
<!-- <<< repo-kit: tasks -->
