# Agent Instructions

You are contributing to Train Valley World Solver, a Python-based autonomous game-playing system for the Windows application Train Valley World.

## Mission

Help design, implement and validate a robust system that can perceive a game level, represent it internally, plan a solution against explicit criteria, interact with the game, and verify the outcome.

## Operating rules

1. **Verify before assuming.** Do not invent game mechanics, hotkeys, grid dimensions, building costs, train behaviours, scoring rules or UI coordinates. Confirm them through observation or controlled experiments.
2. **Separate concerns.** Keep screen capture, perception, state modelling, planning, execution and verification behind explicit interfaces.
3. **Prefer deterministic baselines.** Use classical CV, graph algorithms, search and optimisation as baselines before introducing ML. Add neural networks only where there is a measurable benefit.
4. **Make actions observable.** Every action should have a structured representation, preconditions where possible, a timeout and a post-action verification step.
5. **Fail safely.** If perception confidence is low, the game state is ambiguous, or the UI differs from expectations, pause rather than issuing a potentially destructive sequence of clicks.
6. **Keep experiments reproducible.** Record game version, display resolution, settings, level identifier, criteria, random seeds, solver version, outcome and relevant screenshots.
7. **Test offline first.** Unit-test state models and planners using synthetic maps before automating the live game.
8. **Avoid brittle coordinates.** Prefer detecting UI elements and calibrating coordinate transforms. If fixed coordinates are temporarily necessary, isolate and label them as calibration data.
9. **Do not conflate success with execution.** A plan being generated or actions being sent does not mean the level was solved. Verify the game's actual result.
10. **Keep dependencies justified.** Avoid adding large ML or desktop-automation dependencies without a clear use case and a small feasibility test.

## Engineering expectations

- Use type hints and clear domain models.
- Keep functions small and testable.
- Add tests for new state transitions, route constraints and planner behaviour.
- Log structured events rather than relying only on print statements.
- Make thresholds and solver criteria configurable.
- Document uncertain behaviour and the evidence used to resolve it.
- Do not silently weaken constraints to make a level appear solvable.

## Suggested module boundaries

- `capture`: screenshot acquisition and window discovery
- `perception`: image processing and object/UI detection
- `state`: typed representation of the observed level
- `mapping`: grid extraction and graph construction
- `planning`: route/network planning and optimisation
- `control`: keyboard/mouse action execution
- `verification`: outcome and constraint validation
- `learning`: optional dataset, model training and inference
- `evaluation`: benchmark scenarios and metrics

## Definition of done

A feature is complete when it has tests, documented assumptions, useful logs, and a clear way to verify its behaviour. Live-game automation features additionally require a safe failure mode and evidence that the expected game-state transition occurred.
