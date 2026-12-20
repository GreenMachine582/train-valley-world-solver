[← Back to README](../README.md)

# 🧭 Decisions

Architecture decision records. Record important decisions here. Each decision should include context, options,
decision, consequences and the evidence behind it.

## 🧱 ADR-001 — Separate perception, planning and control

**Status:** Proposed

**Context:** CV models, planning algorithms and desktop interaction will evolve at different rates.

**Decision:** Keep these as separate modules with typed interfaces.

**Consequences:** More initial structure, but easier offline testing, model replacement and fault isolation.

## 📏 ADR-002 — Deterministic baseline before deep learning

**Status:** Proposed

**Context:** Railway network planning is likely to contain graph and optimisation problems, while perception may
benefit from ML.

**Decision:** Establish classical CV and deterministic planning baselines before training neural networks.

**Consequences:** Faster early progress and measurable evidence for where ML adds value.

## 🔁 ADR-003 — Closed-loop execution

**Status:** Proposed

**Context:** Desktop actions can fail because of timing, focus, UI changes or incorrect perception.

**Decision:** Observe after meaningful actions and compare actual state with expected state.

**Consequences:** Slower than blind macro playback, but substantially more robust and diagnosable.

## 📝 Future decisions to record

- Window capture and input backend.
- CV/OCR stack.
- Model framework and model-serving approach.
- Board representation.
- Planner formulation and optimisation objectives.
- Dataset format and annotation tooling.
- Supported game versions and display configurations.
