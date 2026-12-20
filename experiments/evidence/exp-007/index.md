[← Back to the experiment log](../../experiment-log.md#-exp-007--cell-classification-on-the-calibrated-grid)

# 🟩 EXP-007 evidence: cell classification on the calibrated grid

Four raw frames from the 2026-12-20 build-mode session (`tvw-recon hotkey`, 07:00–07:02 UTC), two calibration
profiles, the label files and one image of overlay crops. Four more labelled frames are in
[exp-006](../exp-006/index.md) and are not copied here. Each PNG is the 1440 x 1080 client area; each sidecar
(schema 2) is unchanged and keeps the original capture name in its `image` field.

**The labels are agent-labelled and need user review.** They were read by eye from board-labelled crops; see the
experiment log for how, and for the cells most in doubt.

| File | Original name | What it shows |
|---|---|---|
| [zoom-ladder-009.png](zoom-ladder-009.png) · [json](zoom-ladder-009.json) | `20261220T070028.733Z-zoom_ladder-009` | Test frame, pitch 32 px. The factory with red tiles and the dark hill band below it, with hatched cells between the hills. |
| [pan-mid-003.png](pan-mid-003.png) · [json](pan-mid-003.json) | `20261220T070127.694Z-pan-mid-003` | Test frame, pitch 31 px. Open ground, the paper mill, hatched strips at top right. Also the calibration bridge to `pan-mid-004`. |
| [pan-mid-004.png](pan-mid-004.png) · [json](pan-mid-004.json) | `20261220T070129.155Z-pan-mid-004` | Train frame, pitch 31 px. Open ground, one industry, hatched strips, padlock tiles at bottom right. |
| [pan-mid-009.png](pan-mid-009.png) · [json](pan-mid-009.json) | `20261220T070146.015Z-pan-mid-009` | Test frame, pitch 31 px, a board area no other labelled frame shows: mostly padlock tiles, a dark winding ridge, one industry. |
| [calibration-session.json](calibration-session.json) | `tvw-detect calibrate`, reference `zoom-ladder-005` | Board coordinates of ladder steps 5, 9, 13, 20, `pan-001` and `pan-mid-002..004` (all placed). Paths repository-relative. |
| [calibration-pan-mid-009.json](calibration-pan-mid-009.json) | `tvw-detect calibrate` on that frame alone | Board coordinates of `pan-mid-009` (it does not register to the session frames). |
| [labels/](labels/) | `tvw-cell-labels` schema 1 | One file per frame: train `zoom-ladder-005`, `zoom-ladder-013`, `pan-mid-004`, `pan-001`; test `zoom-ladder-009`, `pan-mid-003`, `zoom-ladder-020`, `pan-mid-009`. 1165 train and 1280 test cells. |
| [cells-overlay-crops.png](cells-overlay-crops.png) | crops of `tvw-detect cells` overlays | Raw crop (left) and the classes with their confidence (right), packaged model: `zoom-ladder-009` around the factory and hills, `pan-mid-009` across the ridge and the industry. Colours: green plain-ground, blue padlock-tile, red red-tile, purple dark-terrain, orange object, grey outline unknown. |

Total size about 7.4 MB.
