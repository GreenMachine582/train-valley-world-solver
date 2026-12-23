# 🔌 Vision Workbench pipelines

The solver's detectors are also offered as [Vision Workbench](https://github.com/GreenMachine582/vision-workbench)
pipelines, built against its `v0.5.0`. The solver itself still calls the detectors directly.

| Pipeline | Reports | Refuses when | Same as |
|---|---|---|---|
| `tvw-cells` | One observation per board cell, labelled by appearance, or with no label when unsure | The frame can't be placed on the board | `tvw-detect cells` |
| `tvw-grid` | The build-mode grid: its region, and the `grid` space | No grid is found | `tvw-detect grid` |

`tvw-cells` settings: `calibration` (`session`, the default, or `frame`), `min_confidence`, `max_distance`.

## Run them

```powershell
uv venv
```

```powershell
uv pip install --python .venv\Scripts\python.exe -e ".[vision]"
```

```powershell
.venv\Scripts\vision.exe run tvw-cells experiments/evidence/exp-007 out
```

One session handles a whole folder, so give `vision run` one capture session at a time.

The workbench's **app does not run these pipelines**. Its allowlist refuses some of what the detectors use
(OpenCV's feature matching, reading the model file). `vision run` and `vision validate` work from a terminal.

## How they compare with `tvw-detect`

```powershell
.venv\Scripts\python.exe scripts\pipeline_parity.py (Get-ChildItem experiments\evidence -Directory).FullName
```

On the 60 saved frames of EXP-001 to EXP-008 (2026-12-23), with values compared at the precision `tvw-detect`
writes them:

| Compared with | Frames read / refused by `tvw-detect` | Differences |
|---|---|---|
| `grid` | 25 / 35 | none |
| `cells`, one frame at a time (`calibration: frame`) | 25 / 35 | none |
| `calibrate --no-retry`, then `cells` (`calibration: session`) | 18 / 42 | none |
| `calibrate` with its retry pass, then `cells` | 21 / 39 | 6 frames, below |

The script translates one thing: `tvw-detect` names a frame by its file stem and `vision run` by its file name, and
a registration refusal quotes those names.

### The difference: retrying earlier frames

`tvw-detect calibrate` goes back, after the last frame, and retries the frames it could not place. A pipeline
returns each frame's result at once and can't change it later.

- **EXP-006:** three frames (`pan-mid-002`, `zoom-ladder-005`, `zoom-ladder-013`) are read by the retry and refused
  by the pipeline. Two more (`pan-mid-001`, `pan-mid-013`) are refused by both, but the retry's refusal also lists
  its second attempt.
- **EXP-007:** `pan-mid-009` is refused by both, and the refusals name a different second anchor.

## Not covered

- `tvw-detect grid --reference` (grid-on and grid-off pair): a pipeline gets one frame at a time.
- Board maps and cell geometry: they merge many frames, and are not detections of one frame.
