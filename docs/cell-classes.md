[← Back to README](../README.md)

# 🧱 Cell classes

What a board cell can show, and how it is labelled. **The owner maintains the game meanings from the game.** Agents
read this page when they label cells or build the cell classifier (`src/tvw_solver/perception/cells.py`,
`CLASSES`). They don't add game meanings to it (AGENTS.md rule 1). Implementation:
[architecture.md](architecture.md#cell-classification-implemented). The first inventory and its measurements:
[EXP-007](../experiments/experiment-log.md#-exp-007--cell-classification-on-the-calibrated-grid).

## Tile taxonomy

Scope is **map tiles**. Buildings, labels and icons are not labelled; a cell hidden by one is marked `ignore`. A
cell is described on three axes, in the label files (`tvw-cell-labels` schema 2,
`perception/cell_labels.py`) and the board map (`tvw-board-map` schema 3, whose tile part is schema 2's,
`perception/board_map.py`):

| Axis | Values | Meaning of the value (what the label says) |
|---|---|---|
| `terrain` | `ground`, `hill`, `cliff`, `water`, `unknown` | The ground the cell shows. `unknown` when it cannot be seen. |
| `flags` | any of `locked`, `blocked` | `locked`: greyed or padlocked until bought. `blocked`: red tint, not buildable. A flagged cell whose terrain is not visible keeps terrain `unknown`. |
| `ignore` | true / false | Hidden by a building or an icon. A flag beside the terrain, not a terrain value, so a hidden cell can still carry a terrain or flag known from elsewhere and each axis is scored and merged on its own. |

A hill also has a `slope`: `unknown`, `u+`, `u-`, `v+` or `v-`, the board direction it rises towards (see `hill`
below). A label cell is `{u, v, terrain, slope?, flags: [...], ignore?: true}`.

### What the owner reports about the game

All of this is **user-reported, unverified**: the owner reports it from playing, and no experiment here has
checked it. None of it is built into the classifier, the labels or the solver.

- **Water and cliff** block plain track.
- **Locked** areas cannot be built on until they are bought.
- **Red** means not buildable.

How a hill, cliff or water cell looks per cell has not been observed here, and no cost or unlock condition has been
recorded. The labels record what a person sees; they do not say what the game allows.

### Schema 1 files

A schema 1 label file (one `class` per cell) still loads, and so does a schema 1 board map. Each class is read
through this mapping, and files are always written back as schema 2:

| Schema 1 class | Terrain | Flags | `ignore` |
|---|---|---|---|
| `plain-ground` | `ground` | none | no |
| `padlock-tile` | `unknown` | `locked` | no |
| `red-tile` | `unknown` | `blocked` | no |
| `dark-terrain` | `unknown` (for review) | none | no |
| `other` | `unknown` | none | no |
| `object` | `unknown` | none | yes |
| `hill` | `hill` (slope kept) | none | no |

`dark-terrain` and `other` become the same blank tile, so a schema 2 file cannot tell them apart. A loaded schema 1
cell remembers its class (`CellLabel.appearance`) for the cells-1 evaluation below. The committed EXP-007 label files
stay schema 1.

### How the cells-1 detector is scored on the tile axes

The detector still predicts its five appearance classes (see [Classes in cells-1](#classes-in-cells-1)).
`tvw-detect cells-eval` and the studio eval print the per-class view as before (`overall`, `per_frame`;
`per_class`, `confusion`) and, beside it, the tile view (`tiles`; `axes` in the studio response). The detector's
outputs are read on the axes as: `plain-ground` is terrain `ground`; `dark-terrain` is terrain `unknown`;
`padlock-tile` is flag `locked`; `red-tile` is flag `blocked`; `object` is `ignore`; `unknown` claims nothing.

Each axis is scored **one against the rest**: `terrain:ground`, `terrain:unknown`, `flag:locked`, `flag:blocked`,
`ignore`, plus the support alone for `terrain:hill`, `terrain:cliff` and `terrain:water` (the detector has no class
for them). `support` is the labelled cells positive on the axis, `predicted` the cells the detector claims it for and
`tp` both; precision is `tp / predicted` and recall `tp / support`. An `unknown` prediction is a miss on every
positive axis and a false positive on none. Terrain axes count only cells not labelled `ignore` and not `unknown`
terrain under a flag (that terrain is not visible, so it is not asked). A flag claim says nothing about the terrain
and a terrain claim says nothing about flags, so a `plain-ground` prediction on a locked-flag cell is a miss on
`flag:locked`, not a hit on terrain.

## How to add a class (cells-1 appearance classes)

This section and the next are the cells-1 history: the five appearance classes the detector learns. New labelling is
by terrain and flags above.

1. Copy the template into **Candidates**.
2. Name it by how it **looks**, in kebab-case (`striped-tile`, not `swamp`). What it means in the game goes in its
   own field, and only once you have seen it happen.
3. Give at least one example: a frame path with a board cell `(u, v)` (from `tvw-detect cells`), or a crop.
   To capture straight into named frames, run `tvw-recon hotkey --labels <class-name>,...`.
4. Write "unknown" for any field you have not observed. Unknown is a fine answer. A guess is not.

Detector status values: `in cells-N` (the classifier knows it), `planned` (has examples, next detector version),
`needs examples`, `out of scope` (seen, but not classified per cell, e.g. HUD badges).

### Template

```markdown
#### `class-name`
- **Looks like:** colour, texture, icons, how it differs by day and night or with the grid on or off
- **Game meaning:** observed effect, or unknown
- **Track on it:** allowed / refused / costs extra (how much) / unknown
- **Unlock or cost:** observed cost or condition, or unknown
- **Examples:** `experiments/evidence/exp-NNN/frame.png` (u, v); ...
- **Confused with:** other classes it looks like
- **Detector status:** in cells-1 / planned / needs examples / out of scope
- **Notes:**
```

## Classes in cells-1

On the tile axes these are `plain-ground`: ground, `padlock-tile`: locked, `red-tile`: blocked, `dark-terrain`:
unknown terrain, `object`: ignore.

From EXP-007 (one level, night lighting, 1440 x 1080). Precision (P) and recall (R) are on the held-back frames,
against labels an agent made, which have not been reviewed yet.

#### `plain-ground`
- **Looks like:** dark green-grey to violet, smooth, cloud shadows, only the grid lines on it
- **Game meaning:** unknown (track has been built on open ground in EXP-001, but which cells is not recorded)
- **Track on it:** unknown
- **Unlock or cost:** unknown
- **Examples:** every EXP-007 frame
- **Confused with:** striped tiles (most come out `plain-ground`, not unknown)
- **Detector status:** in cells-1 (P 0.997, R 0.994)
- **Notes:**

#### `padlock-tile`
- **Looks like:** blue-violet, a padlock icon tiled about once per cell
- **Game meaning:** unknown ("locked" is read from the icon, not verified)
- **Track on it:** unknown
- **Unlock or cost:** unknown
- **Examples:** `experiments/evidence/exp-007/pan-mid-009.png`, bottom right of `pan-mid-004`
- **Confused with:** the dark ridge inside the padlock area
- **Detector status:** in cells-1 (P 0.92, R 0.96)
- **Notes:**

#### `red-tile`
- **Looks like:** tinted red, often under a tree, rocks or a small building, seen in build mode
- **Game meaning:** unknown (EXP-001: red cells near buildings and hills while building)
- **Track on it:** unknown
- **Unlock or cost:** unknown
- **Examples:** `experiments/evidence/exp-007/zoom-ladder-009.png` around the factory, (1, 2), (−3, 13)
- **Confused with:** `object`, `dark-terrain`
- **Detector status:** in cells-1 (P 0.75, R 0.63)
- **Notes:**

#### `dark-terrain`
- **Looks like:** very dark navy, jagged edges: hills drawn dark in build mode, and a dark winding ridge in the
  padlock area
- **Game meaning:** unknown
- **Track on it:** unknown
- **Unlock or cost:** unknown
- **Examples:** below the factory in `zoom-ladder-009`, the ridge in `pan-mid-009`
- **Confused with:** `object` and `padlock-tile` at night
- **Detector status:** in cells-1, **not usable** (P 0.20, R 0.23)
- **Notes:** maybe two classes (hills vs. ridge)? Needs your call.

#### `object`
- **Looks like:** 3-D things standing on cells: industries, the town, trees, oil derricks (no subtypes yet)
- **Game meaning:** unknown per subtype
- **Track on it:** unknown
- **Unlock or cost:** unknown
- **Examples:** the factory in `zoom-ladder-009`, the paper mill in `pan-mid-003`
- **Confused with:** `dark-terrain`, `red-tile`
- **Detector status:** in cells-1 (P 1.00, R 0.42)
- **Notes:** should industries, towns, trees and derricks be separate classes?

## Candidates

Seen in frames but not classified yet. They are labelled `other`, and the detector should say unknown for them.
Add your own below.

| Name | Looks like | Where seen | Detector status |
|---|---|---|---|
| `striped-tile` | fine parallel stripes, lighter or darker than the ground, in strips and patches (EXP-001 "hatched") | `pan-mid-004` strips, `pan-mid-009` top left | needs examples |
| `track` | unknown, none in the frames yet | none | needs examples |
| `station` | unknown | EXP-001 `06-station-placed-grid-on.png` | needs examples |
| `train` | unknown | none in the EXP-007 frames | needs examples |
| `road` | double grey line, e.g. along the ridge | `pan-mid-009` | needs examples |
| `water` | unknown (a terrain value now, see [Tile taxonomy](#tile-taxonomy)) | `pan-001` | needs examples |
| `cloud` | cloud at the board edge | `pan-mid-011` | out of scope? |
| resource badges, counters, nameplates | round badges with arrows, "0/15", town names | over industries and towns | out of scope (OCR) |

<!-- Add classes here with the template. -->

#### `hill` (terrain value)
- **Looks like:** unknown as a per-cell look. Hills are drawn dark in build mode (see `dark-terrain`), but which
  cells belong to a hill has not been checked
- **Game meaning:** **user-reported, unverified:** the owner reports that each hill has its own gradient and
  direction, which allows ramp-like track, and that whether a track on it is valid can be found out in the live
  game
- **Track on it:** unknown (user-reported: ramp-like track along the hill's direction; no experiment yet)
- **Unlock or cost:** unknown
- **Examples:** none labelled yet
- **Confused with:** `dark-terrain`
- **Detector status:** needs examples
- **Notes:** a person sets it, in a label file (terrain `hill`, optional `slope`) or in the board map
  (`perception/board_map.py`); the classifier ignores it. A hill cell has a `slope` field: `unknown` (the
  default), `u+`, `u-`, `v+` or `v-`, the board direction it rises towards. How a slope shows on screen, and which
  way is up, has not been observed. A hill can also carry the `locked` or `blocked` flag.

## Label corrections

While you review `experiments/evidence/exp-007/cells-overlay-crops.png` and the label files in
`experiments/evidence/exp-007/labels/`, record each wrong label here. There's no need to edit the JSON: the next
detector PR applies these rows and marks the files reviewed. `(u, v)` is the cell's board coordinate in that
frame's calibration. For a whole region, a range like `u 3–6, v 12` is fine.

| frame_id | u | v | labelled as | should be | note |
|---|---|---|---|---|---|
| | | | | | |

Reviewed frames (add each one when you have finished it): none yet.
