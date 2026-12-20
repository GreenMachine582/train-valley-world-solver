[← Back to the experiment log](../../experiment-log.md#-exp-004--board-calibration-across-camera-moves)

# 🧭 EXP-004 evidence: board calibration across camera moves

Three raw frames from the EXP-002 session (2026-12-20, `tvw-recon hotkey --labels grid-off,grid-on`), picked
because they hold the only pan and zoom between frames with grid lines in the local set, and one diagnostic image.
Pair 16's grid-on frame, which shares pair 17's grid-off camera position, is already in
[evidence/exp-002](../exp-002/index.md). Each PNG is the 1440 x 1080 client area; each sidecar (schema 2) keeps
the original capture name in its `image` field and the content hash that `tvw-detect` records.

| File | Original name | What it shows |
|---|---|---|
| [pair-017-grid-off.png](pair-017-grid-off.png) · [json](pair-017-grid-off.json) | `20261220T014920.930Z-grid-off-017` | Grid lines drawn (despite the label, EXP-003). Same camera position as pair 16's grid-on frame ("zoom B"): paper mill and its track at the right. |
| [pair-017-grid-on.png](pair-017-grid-on.png) · [json](pair-017-grid-on.json) | `20261220T014928.145Z-grid-on-017` | Grid lines drawn. Wider zoom ("zoom C") and panned: the paper mill near the centre, the "HOLLYWOOD" sign above. A track preview with a "-30,700" label. |
| [unpaired-018-grid-off.png](unpaired-018-grid-off.png) · [json](unpaired-018-grid-off.json) | `20261220T014936.990Z-grid-off-018` | Grid lines drawn. The same camera position as pair 17's grid-on frame (identity screen motion, EXP-004). |
| [pair-017-board-overlay-crops.png](pair-017-board-overlay-crops.png) | Board overlays from `tvw-detect calibrate` with pair 16's grid-on frame as the reference: pair 17 grid-off, x 700–1400, y 300–1000 (left), and pair 17 grid-on, x 600–1300, y 450–900 (right), unscaled | The lattice in board coordinates (cyan), the board region (magenta) and the cells whose u and v are multiples of 5, labelled "u,v" (orange). The same labels sit on the same ground at both zooms, e.g. 25,20 just right of the paper mill's "0/15" marker. |

The landmark used in the evidence test: the centre of the blue occupied cell just below the green signal on the
paper mill's track, read by eye at about (1335, 927) in `pair-017-grid-off.png` and (955, 927) in
`pair-017-grid-on.png` and `unpaired-018-grid-off.png`. All three fall in board cell (31, 16).

Total size about 4.9 MB.
