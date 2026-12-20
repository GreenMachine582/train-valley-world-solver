[← Back to the experiment log](../../experiment-log.md#-exp-003--grid-characterisation-and-lattice-detection-on-saved-pairs)

# 📐 EXP-003 evidence: grid characterisation

Diagnostic images made from the committed EXP-002 frames ([evidence/exp-002](../exp-002/index.md)) with
`tvw_solver.perception` at its default `GridDetectionConfig`. None is a raw capture.

| File | Made from | What it shows |
|---|---|---|
| [committed-pairs-grid-visibility-crops.png](committed-pairs-grid-visibility-crops.png) | A 240 x 120 crop of each committed frame (x 650–890, y 600–720; pair 14: x 500–740, y 420–540), scaled 2x, nearest neighbour | Which frames show the thin grid lines with their dark crossing marks: pair 1 `grid-off` only, pairs 4 and 8 both, pairs 11 and 14 neither, pair 16 `grid-on` only. The labels do not say which. |
| [pair-004-grid-on-single-frame-overlay.png](pair-004-grid-on-single-frame-overlay.png) | `pair-004-grid-on.png`, single-frame detection | Fitted lattice (cyan), board region (magenta, the hull of the 1,246 matched crossings), cell (0, 0) (yellow). The blue occupied cells along the track sit on lattice cells. |
| [pair-016-grid-on-single-frame-overlay.png](pair-016-grid-on-single-frame-overlay.png) | `pair-016-grid-on.png`, single-frame detection | The same at the closer zoom: 409 crossings, RMS 0.38 px. |
| [pair-016-difference-x8.png](pair-016-difference-x8.png) | `128 + 8 x (grey(grid-on) − grey(grid-off))` of pair 16, clipped to 0–255 | The grid lines and their much darker crossings, plus everything else that changes with build mode: dark and hatched hills, the track and its cells, grass texture detail. |

Total size about 4.9 MB.
