[← Back to the experiment log](../../experiment-log.md#-exp-002--grid-ongrid-off-pairs)

# 🧩 EXP-002 evidence: grid-on/grid-off pairs

Six of the 18 pairs captured with `tvw-recon hotkey --labels grid-off,grid-on` on 2026-12-20, 01:46:39–01:49:36
UTC. The pairs were picked by `pair_index` to spread across the session (1, 4, 8, 11, 14, 16), **not** by looking
at their content. Each pair is meant to be one camera position: the grid-off frame first, then the grid-on frame
taken after the user entered a build mode. Nothing here confirms that the camera stayed still within a pair, or
which build mode each grid-on frame used; that is for the grid-detection spike (EXP-003) to measure.

Each PNG is the 1440 x 1080 client area of the game window, and each has a sidecar (schema 2) with the window
geometry, the environment and `sequence.pair_index`. A sidecar's `image` field keeps the original capture name.

| Pair | grid-off | grid-on | Seconds between | Original names |
|---|---|---|---|---|
| 1 | [png](pair-001-grid-off.png) · [json](pair-001-grid-off.json) | [png](pair-001-grid-on.png) · [json](pair-001-grid-on.json) | 10.7 | `20261220T014639.327Z-grid-off-001`, `20261220T014649.985Z-grid-on-001` |
| 4 | [png](pair-004-grid-off.png) · [json](pair-004-grid-off.json) | [png](pair-004-grid-on.png) · [json](pair-004-grid-on.json) | 2.9 | `20261220T014706.710Z-grid-off-004`, `20261220T014709.630Z-grid-on-004` |
| 8 | [png](pair-008-grid-off.png) · [json](pair-008-grid-off.json) | [png](pair-008-grid-on.png) · [json](pair-008-grid-on.json) | 2.5 | `20261220T014734.799Z-grid-off-008`, `20261220T014737.316Z-grid-on-008` |
| 11 | [png](pair-011-grid-off.png) · [json](pair-011-grid-off.json) | [png](pair-011-grid-on.png) · [json](pair-011-grid-on.json) | 5.4 | `20261220T014810.507Z-grid-off-011`, `20261220T014815.861Z-grid-on-011` |
| 14 | [png](pair-014-grid-off.png) · [json](pair-014-grid-off.json) | [png](pair-014-grid-on.png) · [json](pair-014-grid-on.json) | 3.9 | `20261220T014841.091Z-grid-off-014`, `20261220T014844.982Z-grid-on-014` |
| 16 | [png](pair-016-grid-off.png) · [json](pair-016-grid-off.json) | [png](pair-016-grid-on.png) · [json](pair-016-grid-on.json) | 3.1 | `20261220T014856.896Z-grid-off-016`, `20261220T014859.958Z-grid-on-016` |

The other 12 pairs and the unpaired `grid-off-018` stay in the user's local, git-ignored
`experiments/recon/2026-12-20/`.
