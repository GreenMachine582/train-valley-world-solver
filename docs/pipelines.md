# 🔌 Vision Workbench pipelines

The solver's detectors are also offered as [Vision Workbench](https://github.com/GreenMachine582/vision-workbench)
pipelines, built against its `v0.7.0`. The solver itself still calls the detectors directly.

| Pipeline | Reports | Refuses when | Same as |
|---|---|---|---|
| `tvw-cells` | One observation per board cell, labelled by appearance, or with no label when unsure | The frame can't be placed on the board | `tvw-detect cells` |
| `tvw-grid` | The build-mode grid: its region, and the `grid` space | No grid is found | `tvw-detect grid` |

`tvw-cells` settings: `calibration` (`session`, the default, or `frame`), `retry_frames`, `min_confidence`,
`max_distance`.

A `session` can't place some frames until it has seen later ones. `tvw-cells` keeps up to `retry_frames` (64) of them
and tries again in `finish()`, as `tvw-detect calibrate` does. `vision run` then prints a `revised:` line and rewrites
that frame's file. A caller with no last frame gets only the first results.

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
| `calibrate`, then `cells` (`calibration: session`) | 21 / 39 | none |
| `calibrate --no-retry`, then `cells` (`retry_frames: 0`) | 18 / 42 | none |

The script translates one thing: `tvw-detect` names a frame by its file stem and `vision run` by its file name, and
a registration refusal quotes those names.

These counts are from Windows. The detector's registration differs on Linux: there, EXP-006 gives 11358 cells with 6
frames refused, with or without the retry pass, where Windows gives 12804 and 4. The pipeline matches `tvw-detect`
on both.

## Not covered

- `tvw-detect grid --reference` (grid-on and grid-off pair): a pipeline gets one frame at a time.
- Board maps and cell geometry: they merge many frames, and are not detections of one frame.
