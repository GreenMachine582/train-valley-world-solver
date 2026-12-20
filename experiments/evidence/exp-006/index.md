[← Back to the experiment log](../../experiment-log.md#-exp-006--calibration-on-build-mode-frames-pan-loop-zoom-ladder-and-terrain)

# 🪜 EXP-006 evidence: calibration on build-mode frames

Eight raw frames from the 2026-12-20 build-mode session (`tvw-recon hotkey`, 06:59–07:02 UTC) and one image of
board-overlay crops. Each PNG is the 1440 x 1080 client area. Each sidecar (schema 2) keeps the original capture
name in its `image` field, and the content hash that `tvw-detect` records. All eight show the build-mode grid
lines by eye. The 06:15 session (EXP-005) reused the same labels, so the original names below carry the
timestamp.

| File | Original name | What it shows |
|---|---|---|
| [pan-mid-001.png](pan-mid-001.png) · [json](pan-mid-001.json) | `20261220T070123.751Z-pan-mid-001` | The pan loop's start, middle zoom (pitch 31.2 px), San Fernando at top left. The reference of the pan-mid calibration. |
| [pan-mid-013.png](pan-mid-013.png) · [json](pan-mid-013.json) | `20261220T070152.896Z-pan-mid-013` | The loop's return frame, 81 px from the start. Registers to `pan-mid-001` at offset (3, 0): 2346 supporting matches, residual 0.057 cells. The smallest move in the set: no sub-cell nudge was captured. |
| [pan-mid-002.png](pan-mid-002.png) · [json](pan-mid-002.json) | `20261220T070126.150Z-pan-mid-002` | The loop's first step, about 505 px. Refused against `pan-mid-001` on residual (0.258 cells, parallax of the matched buildings), with the vote (−6, −10), which composes with 002 → 013 to the direct (3, 0). Registers with ladder steps 5–16. |
| [pan-mid-008.png](pan-mid-008.png) · [json](pan-mid-008.json) | `20261220T070144.746Z-pan-mid-008` | Mostly locked ground: a padlock icon tiled over faint grid lines. Refused by `detect_grid` on line contrast (−2.06). |
| [zoom-ladder-005.png](zoom-ladder-005.png) · [json](zoom-ladder-005.json) | `20261220T070024.083Z-zoom_ladder-005` | The closest ladder step with a detected grid (pitch 55.1 px), the factory at bottom left. |
| [zoom-ladder-013.png](zoom-ladder-013.png) · [json](zoom-ladder-013.json) | `20261220T070033.293Z-zoom_ladder-013` | A middle step (pitch 22.8 px). Registers directly from step 5, a 2.41x zoom out, offset (21, 16), the widest direct jump from step 5. |
| [zoom-ladder-020.png](zoom-ladder-020.png) · [json](zoom-ladder-020.json) | `20261220T070042.583Z-zoom_ladder-020` | The widest step (pitch 15.6 px). The old hull-coverage gate refused it (0.494 < 0.6). Neighbour coverage 0.89, RMS 0.53 px. |
| [pan-001.png](pan-001.png) · [json](pan-001.json) | `20261220T065958.263Z-pan-001` | The wide pan's first frame, at the widest zoom with hills in view. Old gate: refused (hull coverage 0.547). Now found, with a thin margin (RMS 1.11 px against 1.2, contrast 0.69 against 0.6). Registers to `zoom-ladder-020` at (1, 0). |
| [board-labels-from-calibration-crops.png](board-labels-from-calibration-crops.png) | crops of board overlays, labels every 5 cells | Labels from the **calibration profiles** (not from screen motion). Each crop is centred on one board point (magenta cross) and spans the same number of cells; frame and pixel range are printed above each crop. Row 1, pan-mid calibration: `pan-mid-001` and `pan-mid-013` around board (20, 20), with the same lit building at top left and 15,20 on the same road. Row 2, whole-session calibration: ladder steps 5, 13, 20, `pan-mid-002` and `pan-001` around (45, 35), with the factory chimney and its badges just below 45,35 in all five. Row 3: `pan-mid-003`, `pan-mid-002`, steps 13 and 20 around (45, 55), with 45,55 just below the paper mill's paper badge in all four. Row 4: `pan-mid-003`, `pan-mid-004` and step 20 around (50, 60), beside the same red patch and dark hill. The badges keep more of their screen size than the ground when zooming out, so they look larger relative to the cells at wide zoom. Rows 3–4 use frames not committed here (`pan-mid-003`, `pan-mid-004`). |

Total size about 14.5 MB.
