# Train Valley World Solver

An autonomous game-playing research project for **Train Valley World**. The goal is to build a Python system that observes the Windows game, reconstructs level state, plans railway/logistics solutions, executes actions, and verifies outcomes against configurable criteria.

## Project goals

- Interact with the Windows desktop application through a controlled input layer.
- Use computer vision to interpret screenshots and game state.
- Represent maps, stations, routes, trains, objectives and constraints in a machine-readable model.
- Solve levels with search, graph algorithms, constraint optimisation and, where useful, ML.
- Execute plans and verify results in the live game.
- Build reusable datasets and evaluation tools to improve reliability.

## Guiding principle

**Build a reliable solver first; add learning where it demonstrably improves performance.** Do not assume a neural network is required for every problem. Classical graph search and optimisation may be more accurate, explainable and sample-efficient for route planning.

## Initial technology direction

- Python 3.12+ (confirm compatibility before pinning)
- OpenCV and NumPy for image processing
- PyTorch as the likely deep-learning framework, subject to a small feasibility spike
- NetworkX and/or custom graph algorithms for network planning
- PyAutoGUI or a more robust Windows input backend for interaction
- Pydantic/dataclasses for typed state models
- pytest for unit and integration tests

These are candidate technologies, not immutable decisions. Validate Windows compatibility, input reliability and licensing before adoption.

## Start here

1. Read [`AGENTS.md`](AGENTS.md) for agent operating instructions.
2. Read [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md) for scope and assumptions.
3. Read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the proposed system boundaries.
4. Read [`docs/ROADMAP.md`](docs/ROADMAP.md) for the staged implementation plan.
5. Copy [`config/criteria.example.yaml`](config/criteria.example.yaml) to a working criteria file and adapt it once the game's objective model is understood.

## Current status

This is a project bootstrap. Game mechanics, screen geometry, interaction semantics, supported level types and scoring rules have not yet been experimentally verified. Treat them as unknown until observed and documented.
