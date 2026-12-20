[← Back to README](../README.md)

# 🎮 Project context

## 🪪 Identity

- **Name:** Train Valley World Solver
- **Repository slug:** `train-valley-world-solver`
- **Domain:** Game automation, computer vision, AI planning, optimisation and applied machine learning
- **Target application:** Train Valley World, running as a Windows desktop application
- **Primary language:** Python

## 🚂 Game context

Train Valley World is described as a transport tycoon game inspired by classic transport-management games. Players
build and manage railways, create logistics chains, design levels and manage transport operations across different
locations.

This project focuses on automating the analysis and solving of levels within user-defined criteria. The exact
mechanics and available actions must be discovered from the installed game.

## 🔭 Product vision

Create an agent that can take a level from an initial observation to a verified solution, while explaining the
reasoning behind its decisions and measuring how well it performed.

The solver should support different objectives rather than hard-code a single definition of success. Possible
criteria may include:

- Complete the level or satisfy its primary objective.
- Deliver required cargo/passengers to specified destinations.
- Stay within a budget or resource limit.
- Minimise time, cost, track length or number of actions.
- Avoid collisions, deadlocks or other failure states.
- Meet a target score, rating or efficiency threshold.

> [!IMPORTANT]
> These are candidate criteria only. Confirm which are actually supported by the game and distinguish game-enforced
> objectives from user-defined optimisation preferences.

## 🧰 Core capabilities

### 1. Desktop interaction

- Find and identify the game window.
- Capture screenshots at controlled intervals or after relevant actions.
- Send mouse and keyboard input through a replaceable backend.
- Support pause/stop controls and action timeouts.
- Detect whether the game is in a menu, active level, paused state or results screen.

### 2. Perception

- Detect the playable board and its coordinate system.
- Identify relevant tiles, stations, resources, trains, routes, obstacles and UI indicators.
- Estimate object positions and state with confidence scores.
- Handle zoom, camera movement, animation, overlays and changing UI layouts.
- Preserve screenshots and annotations for debugging and dataset creation.

### 3. World model

- Convert visual observations into a typed, machine-readable level representation.
- Represent track connectivity and transport relationships as a graph.
- Track dynamic state separately from static map geometry.
- Record uncertainty rather than forcing uncertain detections into definite facts.

### 4. Planning

- Generate candidate networks and routes.
- Check feasibility against known game rules.
- Optimise for configured objectives and constraints.
- Account for dynamic train movement and operational conflicts where applicable.
- Return a plan with explicit actions, assumptions and predicted outcomes.

### 5. Execution and verification

- Translate abstract actions into UI interactions.
- Execute incrementally and re-observe after important state changes.
- Compare observed state with expected state.
- Recover, re-plan or stop when execution diverges.
- Confirm success from the game's actual state/results, not merely from the planner.

### 6. Learning

Potential future applications:

- Object detection or segmentation for visual elements.
- OCR for text, labels and objectives.
- Learned perception to improve robustness across levels and UI conditions.
- Imitation learning from recorded human gameplay.
- Reinforcement learning for sequential decisions where a simulator or safe training loop is available.
- Learning to rank candidate plans or tune optimisation heuristics.

## 🚫 Non-goals for the initial prototype

- Building a general-purpose Windows desktop agent.
- Training a large model before a reliable data collection pipeline exists.
- Assuming access to game source code, internal APIs or a simulator.
- Solving every level type before one representative level is understood.
- Optimising for speed before correctness and repeatability.

## ❓ Key unknowns to investigate

1. Is the game board grid-based, freeform, or a combination?
2. What actions can the player perform, and how are they triggered?
3. Which actions are reversible, and what are their costs?
4. How are stations, destinations, cargo and train schedules represented?
5. What are the win/fail conditions and scoring rules?
6. Does the camera pan or zoom, and can the board be fully observed?
7. Are there level-specific mechanics or exceptions?
8. Can the game be paused while the agent analyses or plans?
9. What constitutes a reliable indication that an action has completed?
10. Which display resolutions, UI scales and game versions need support?

## 🏁 Success philosophy

Use a staged definition of success:

- **Perception success:** reconstruct a level accurately enough for planning.
- **Planning success:** produce a valid plan in the internal model.
- **Execution success:** perform the plan without UI/input divergence.
- **Game success:** satisfy the game's actual objective.
- **Optimisation success:** meet the configured quality criteria.
