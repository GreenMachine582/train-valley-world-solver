[← Back to README](../README.md)

# 🗺️ Roadmap

The staged plan and the reasoning behind each phase. The live task list, with what is ready and who owns it, is
[TODO.md](../TODO.md), rendered from [tasks.toml](../tasks.toml).

## 🔍 Phase 0 — Game reconnaissance

**Goal:** Understand the game and establish a repeatable test environment.

Tasks:

- Record game version, platform, resolution, display scaling and graphics settings.
- Capture screenshots of menus, a representative level and results screens.
- Identify board geometry, UI elements and visible objective information.
- Manually test available actions and document their effects.
- Determine pause behaviour, action costs, undo behaviour and failure conditions.
- Create a small evidence-backed game mechanics reference.

Exit criteria:

- One representative level can be described manually.
- Core UI states and a minimal action vocabulary are documented.
- Unknown mechanics are clearly listed.

## 📸 Phase 1 — Capture and perception baseline

**Goal:** Reliably capture and interpret a static level.

Tasks:

- Implement window discovery and screenshot capture.
- Calibrate board-to-screen coordinate transforms.
- Detect board bounds and candidate grid/positions.
- Prototype OpenCV-based object and tile detection.
- Add OCR only where text extraction is necessary.
- Save annotated screenshots and confidence information.

Exit criteria:

- Repeated captures produce stable geometry.
- A static level can be represented as structured data.
- Detection errors can be inspected and measured.

## 🧰 Phase 1S — Perception studio

**Goal:** Label, cross-check and validate the extracted board interactively, and inspect the CV pipeline stage by
stage. Runs alongside Phase 1 and feeds its labels into the next cell detector.

Tasks:

- Scaffold a local FastAPI web app (`tvw-studio`) and its API contract.
- Define a board map file: one record per board cell, from labels and detections, including hills.
- Serve frames, cell polygons, detections, labels and the board map.
- Label cells on a frame; cross-reference one board cell across frames and mark the map validated.
- Inspect and tune each pipeline stage, and show the detector evaluation.

Exit criteria:

- The owner can label and validate a session's board map without editing JSON.
- Detector configs tuned in the studio load unchanged in `tvw-detect`.

## 🧮 Phase 2 — Internal model and offline solver

**Goal:** Solve a simplified level representation without controlling the game.

Tasks:

- Define typed map, station, objective and constraint models.
- Build graph representation from map data.
- Implement a baseline path/network planner.
- Add feasibility checks and objective scoring.
- Create synthetic fixtures and unit tests.

Exit criteria:

- Planner solves known test maps.
- Invalid plans are rejected.
- Results are reproducible and explainable.

## 🖱️ Phase 3 — Controlled game interaction

**Goal:** Execute a small, verified sequence in the live application.

Tasks:

- Implement an input backend.
- Calibrate UI interaction coordinates.
- Add action preconditions and post-action observation.
- Add pause/stop and failure handling.
- Execute one simple action at a time and verify the result.

Exit criteria:

- A known action sequence can be executed repeatably.
- Divergence is detected rather than silently ignored.

## 🔁 Phase 4 — Closed-loop solving

**Goal:** Complete one representative level against explicit criteria.

Tasks:

- Connect perception, model, planner, executor and verifier.
- Re-plan when observations differ from predictions.
- Add dynamic-state tracking if the level requires it.
- Record full run traces and outcome metrics.

Exit criteria:

- One representative level can be completed end-to-end.
- Success is confirmed by the game.
- Failures are diagnosable from logs and screenshots.

## 🧠 Phase 5 — Dataset and ML

**Goal:** Introduce learning where it improves measurable performance.

Tasks:

- Build a dataset from captured frames and verified annotations.
- Define labels and annotation guidelines.
- Benchmark classical CV against learned detection/segmentation.
- Explore imitation learning or reinforcement learning only after the environment and reward signals are understood.
- Track model versions and evaluation results.

Exit criteria:

- ML has a measured advantage on a defined task.
- Evaluation is separated from training data.
- Model inference is integrated without coupling it to planning or control.

## 🛡️ Phase 6 — Robustness and broader coverage

**Goal:** Support more level types and operating conditions.

Tasks:

- Test multiple resolutions and UI scales.
- Handle camera movement, animations and overlays.
- Expand objective and constraint support.
- Add recovery strategies and regression benchmarks.
- Measure completion rate, solve quality and runtime.

## ⚖️ Priority order

Correctness → observability → repeatability → coverage → efficiency → learning sophistication.
