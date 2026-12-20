[← Back to the experiment log](../../experiment-log.md#-exp-005--calibration-end-to-end-pan-zoom-ladder-and-terrain)

# 🔭 EXP-005 evidence: calibration end to end

Eight raw frames from the 2026-12-20 pan/zoom session (`tvw-recon hotkey`, 06:15–06:17 UTC) and one diagnostic
image. Each PNG is the 1440 x 1080 client area; each sidecar (schema 2) keeps the original capture name in its
`image` field and the content hash that `tvw-detect` records. Only `build-mode-002` shows the build-mode grid
lines; the others show none (by eye and by `detect_grid`), whatever their label says.

| File | Original name | What it shows |
|---|---|---|
| [build-mode-002.png](build-mode-002.png) · [json](build-mode-002.json) | `20261220T061701.546Z-build_mode-002` | Grid lines drawn, build-mode shading on the hills, at the widest zoom. The reference: `detect_grid` finds 2748 points (coverage 0.601, RMS 1.105 px), step about 15.7 px at the centre. |
| [build-mode-001.png](build-mode-001.png) · [json](build-mode-001.json) | `20261220T061657.936Z-build_mode-001` | The same camera position (identity screen motion, 2776 inliers) without the grid lines or the shading. Refused: 23 points. |
| [zoom-ladder-001.png](zoom-ladder-001.png) · [json](zoom-ladder-001.json) | `20261220T061551.333Z-zoom_ladder-001` | The closest zoom step: plain ground. Matches nothing (0–2 feature matches against any frame). |
| [zoom-ladder-009.png](zoom-ladder-009.png) · [json](zoom-ladder-009.json) | `20261220T061602.462Z-zoom_ladder-009` | A middle step. Registers directly with step 20, a zoom out of about 2x (93 inliers, gate 80). |
| [zoom-ladder-020.png](zoom-ladder-020.png) · [json](zoom-ladder-020.json) | `20261220T061626.086Z-zoom_ladder-020` | The widest step: the zoom of `build-mode-002`, panned about 165 px (918 inliers). |
| [pan-001.png](pan-001.png) · [json](pan-001.json) | `20261220T061507.084Z-pan-001` | The pan's first frame, at about 1.55x the widest zoom (screen motion against `zoom-ladder-020` and `pan-over-005`). |
| [pan-002.png](pan-002.png) · [json](pan-002.json) | `20261220T061510.303Z-pan-002` | The next pan step: the scene moved about 412 px left (477 inliers, 67% overlap). |
| [pan-over-005.png](pan-over-005.png) · [json](pan-over-005.json) | `20261220T061743.252Z-pan_over-005` | Wide view with hills, buildings and clouds at the left. Registers with `build-mode-002` (519 inliers) and `zoom-ladder-020` (1731). |
| [board-labels-carried-by-screen-motion-crops.png](board-labels-carried-by-screen-motion-crops.png) | `build-mode-002` x 520–920, y 380–680; `zoom-ladder-020` x 679–1079, y 348–648; `pan-over-005` x 819–1219, y 325–625; each scaled 1.5x | Left: `build-mode-002`'s board overlay from its own grid lines (cyan lattice, labels "u,v" every 10 cells). Middle and right: the same lattice carried into frames without grid lines by the direct screen homography (918 and 519 inliers). The labels sit on the same ground, e.g. 40,40 just left of the industry with the paper badge. This is screen motion, not calibration: such a carried lattice is only right near the matches (EXP-005's triangle checks). |

Total size about 14.1 MB.
