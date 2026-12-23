# grid-lab

The solver's build-mode grid detector as one file,
[pipeline.py](src/grid_lab/pipeline.py), to experiment on. It is a copy: changing it changes nothing in the
solver. On the 60 saved frames of EXP-001 to EXP-008 it gave the same results as `detect_grid` when it was made
(2026-12-23): 25 found and 35 refused.

Its settings are the detector's thresholds, and it shows four stages: `ridges`, `crossings`, `candidates`,
`lattice`.

## Run it

From the repository root, after `uv pip install -e ".[vision]"`:

```powershell
uv pip install --no-deps -e pipelines/grid-lab
```

```powershell
.venv\Scripts\vision.exe run grid-lab experiments/evidence/exp-002 out --overlays
```

The Vision Workbench **app will not run it yet**: its allowlist refuses much of the numpy the detector uses
([app.md](https://github.com/GreenMachine582/vision-workbench/blob/main/docs/app.md#what-the-code-may-use)), so
its settings form and stage images are only usable from Python until that changes.
