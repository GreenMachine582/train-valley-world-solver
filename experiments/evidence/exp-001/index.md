[← Back to experiment log](../../experiment-log.md#-exp-001--initial-reconnaissance)

# 🖼️ EXP-001 evidence

Key frames from the EXP-001 recon session (2026-12-20, about 12:03–12:09 local, UTC+11). Each PNG was copied
unchanged from `experiments/recon/exp-001/`, which is git-ignored, and renamed to say what it shows. Its `.json`
sidecar is the unchanged `tvw-recon` sidecar, so its `image` field still holds the original recon filename,
given in the first column below. All frames are the game window's client area, 1440 x 1080, captured with the game
in the foreground.

"Confirmed" means visible in that frame. Anything inferred is marked as an inference.

| File (recon original) | What it shows | Confirmed observations |
|---|---|---|
| `01-in-level-game-menu.png` (`20261220T010321.945Z-auto`) | In-level game menu over the darkened level | Buttons: Continue, Quick Save, Save, Load, Restart, Settings, Exit to Main Menu, Exit to Desktop. The level HUD stays visible but dimmed behind the menu. |
| `02-settings-graphics.png` (`20261220T010326.988Z-auto`) | Settings, Graphics tab | Tabs: Gameplay, Graphics, Sound, Controls. Window Mode "Exclusive fullscreen", Display "LG ULTRAGEAR", Resolution "3440 x 1440 @ 143.92Hz", Anti-aliasing "MSAA2x", Vertical synchronization "Every frame (143 FPS)", Interface Scale slider (no number shown). These values do not match the observed 1440 x 1080 windowed client area: see the EXP-001 entry. |
| `03-settings-controls.png` (`20261220T010331.992Z-auto`) | Settings, Controls tab (top of a scrolling list) | Bindings as displayed: Pause = Space, Speed 1x = Z, Speed 2x = X, Speed 4x = C, Cancel = (unbound), Add train = Backquote, Stop = P, Start = O, Empty all cars = Right Bracket, Station building mode = G, Track building mode = T, Bridge building mode = B, Signal placing mode = H. The list scrolls further: later entries were not captured. None of these keys was tested. |
| `04-loading-screen.png` (`20261220T010341.830Z-auto`) | Loading screen with progress bar and tip | Tip text: "Moving your cursor over an industry or a city brings up dotted lines to show what resource goes where." Comes after the menu frames and before a level frame with 264,000 money and no track (the player probably chose Restart; inferred, not seen). |
| `05-level-hud-objective-tooltip.png` (`20261220T010351.926Z-auto`) | Level at start, grid lines not visible, objective tooltip open | HUD: counter "0" with a gear-like icon, money 264,000, date "January 1915", a timeline bar with two markers, speed buttons (pause, play, two faster), menu button. Left toolbar: 5 round icons. Right: a purple medal with "0", objectives "Before Jan 1927", a film icon "0 of 110" (tooltip: "Deliver 110 or more Film"), a "#" icon "0 of 6". Bottom left: "Add train" with "0/10". Industries show resource icons with in/out arrows. A "HOLLYWOOD" sign is in the scenery. |
| `06-station-placed-grid-on.png` (`20261220T010401.898Z-auto`) | Station platform added at the paper mill, grid lines visible | Floating label "-10,000". Money 254,000 (was 264,000 in `05`). Paper mill now shows "0/15" under its paper icon. Diamond grid lines drawn over the ground. |
| `07-track-built-cost-label-grid-on.png` (`20261220T010406.917Z-auto`) | Two track pieces laid, grid lines visible | Floating label "-41,000". Money 209,500 (254,000 in `06`). A cyan ring marker on the ground at the left (meaning unknown). |
| `08-track-before-removal-grid-off.png` (`20261220T010416.907Z-auto`) | Track with chevron markings and part of the bend tinted red; grid lines not visible | Money 209,500. A "?" badge beside the toolbar's fourth icon. This frame and `09` were taken from the same camera position: a grid-off/grid-on pair. |
| `09-track-removed-refund-grid-on.png` (`20261220T010421.885Z-auto`) | Part of the bend gone, grid lines visible | Floating label "+250". Money 209,750. Hatched tiles and a region of padlock icons (bottom right) are visible with the grid. The next recon frame (`20261220T010426.925Z-auto`, not copied) shows an explosion-like effect at that spot. |
| `10-train-management-panel.png` (`20261220T010431.923Z-auto`) | Train management panel after adding a train | Train "Montagne", "41 mph", "7.5 mph/s", an empty row of cars, "Assign specialist". Orders: "San Fernando - Paper mill", "Paper", "Load". Buttons: Add orders, Start, Empty all cars, Find. "Add train" shows "1/10". Money 179,750 (209,750 in `09`); a fading "30,000" over the order row. A train icon with a pause badge at the bottom centre. The play (1x) speed button is highlighted here. |
| `11-occupied-cells-highlighted-grid-on.png` (`20261220T010852.019Z-auto`) | Grid lines visible; the cells under the track and station drawn in solid blue | Each blue patch is one diamond cell or a chain of them, lying along the track and platform. Captured about 4 minutes after `10`: the frames in between were refused (game not in the foreground). |
| `12-station-mode-tooltip-grid-off.png` (`20261220T010856.955Z-auto`) | Tooltip over the first toolbar icon; grid lines not visible | Tooltip text "Station building mode" for the top toolbar icon. Same camera position as `11`. |

Every in-level frame was taken from the same camera position, and every frame has a small green "NNN FPS" counter
at the top left. Where that counter comes from (the game or an overlay) is not known.
