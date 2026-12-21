[← Back to README](../README.md)

# 🧱 Cell classes

The catalogue of what a board cell can show. **The owner maintains it from the game.** Agents read it when they
build the cell classifier (`src/tvw_solver/perception/cells.py`, `CLASSES`). They don't add game meanings to it
(AGENTS.md rule 1). Implementation: [architecture.md](architecture.md#cell-classification-implemented). The first
inventory and its measurements: [EXP-007](../experiments/experiment-log.md#-exp-007--cell-classification-on-the-calibrated-grid).

## How to add a class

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
| `water` | unknown | `pan-001` | needs examples |
| `cloud` | cloud at the board edge | `pan-mid-011` | out of scope? |
| resource badges, counters, nameplates | round badges with arrows, "0/15", town names | over industries and towns | out of scope (OCR) |

<!-- Add classes here with the template. -->

#### `hill`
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
- **Notes:** a person sets it, in a label file (class `hill`, optional `slope`) or in the board map (`perception/board_map.py`); the classifier ignores it. A hill
  cell has a `slope` field: `unknown` (the default), `u+`, `u-`, `v+` or `v-`, the board direction it rises
  towards. How a slope shows on screen, and which way is up, has not been observed.

## Label corrections

While you review `experiments/evidence/exp-007/cells-overlay-crops.png` and the label files in
`experiments/evidence/exp-007/labels/`, record each wrong label here. There's no need to edit the JSON: the next
detector PR applies these rows and marks the files reviewed. `(u, v)` is the cell's board coordinate in that
frame's calibration. For a whole region, a range like `u 3–6, v 12` is fine.

| frame_id | u | v | labelled as | should be | note |
|---|---|---|---|---|---|
| | | | | | |

Reviewed frames (add each one when you have finished it): none yet.
