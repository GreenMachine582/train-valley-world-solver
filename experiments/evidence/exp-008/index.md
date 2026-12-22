[← Back to the experiment log](../../experiment-log.md#-exp-008--terrain-offsets-of-the-games-grid-against-the-flat-homography)

# 🧗 EXP-008 evidence: terrain offsets of the game's grid

Measurements and overlay crops; no new frames. The frames are those of
[exp-006](../exp-006/index.md) and [exp-007](../exp-007/index.md), and the zoom ladder steps 6–8, 10–12 and
14–19 of 07:00 UTC from the git-ignored `experiments/recon/2026-12-20/` (recorded by file name and content hash
in `results.json`). Regenerate everything with

    python scripts/exp008_terrain_offsets.py --recon experiments/recon/2026-12-20 --crops '<the list below>'

Each crop has three panels at 2x: the raw frame; the flat homography's lattice (cyan) with the crossing-score
maxima (yellow circles); and the lattice the camera draws at the fitted patch heights (magenta). The third panel
draws only edges whose two ends share a height: across a wall the game draws no grid line to compare with.

| File | What it shows |
|---|---|
| [results.json](results.json) | Every frame: the camera fitted to its homography (both principal points), each crossing patch (phase, height, relabelling, RMS, the alias's RMS, per-crossing spread, board extent, offset in px and pitch, the camera vertical's lean), the bias check; `pan-001` measured again on its flat refit; the cross-frame comparison. Heights in cell lengths, positive towards the camera. |
| [geometry-followup.json](geometry-followup.json) | The follow-up of `per-cell-geometry`: per session frame, the distance of each grid crossing to the nearest drawn cell corner (mean, median, p90, p95, p99; all and off-plane) for the flat overlay, the frame's own geometry, the other frames' vertex table (held out) and the full table. Regenerate with `python scripts/exp008_geometry_followup.py`. |
| [pan-mid-004-860-280.png](pan-mid-004-860-280.png) | Box (860, 280)–(1160, 470). The hatched strip across `pan-mid-004`: below it the crossings sit on the flat lattice, above it they sit off it, and the camera's lattice at z = +0.51 passes through them. |
| [zoom-ladder-009-1080-820.png](zoom-ladder-009-1080-820.png) | Box (1080, 820)–(1300, 990). The lower area at the right end of the hill band, z = −0.50: crossings below the flat vertices, on the corrected lattice. |
| [ladder-019-660-800.png](ladder-019-660-800.png) | Box (660, 800)–(900, 1000) of `zoom_ladder-019` (not committed: `20261220T070041*`). Two lower patches, z = −0.48 above the locked-ground edge and −0.96 on it (weakly resolved). |
| [pan-001-1040-110.png](pan-001-1040-110.png) | Box (1040, 110)–(1300, 300). The bias check, on the z = +0.49 terrace: the stored homography (cyan) runs through the terrace's crossings because the fit took them in; the homography refitted on the flat patch (magenta) leaves them half a cell up, as every other frame does. |
| [zoom-ladder-009-400-820.png](zoom-ladder-009-400-820.png) | Box (400, 820)–(700, 1000). The limit: the dark rock hills and hatched faces below the factory. The crossing maxima are scattered and form no patch, so nothing is corrected there. |

Crop list used:

    [["pan-mid-004",860,280,1160,470,2,"..."],["zoom-ladder-009",1080,820,1300,990,2,"..."],
     ["ladder-019",660,800,900,1000,2,"..."],["pan-001",1040,110,1300,300,2,"bias ..."],
     ["zoom-ladder-009",400,820,700,1000,2,"..."]]

(A title starting with "bias" selects the stored-against-refit drawing.)

Total size about 1.9 MB.
