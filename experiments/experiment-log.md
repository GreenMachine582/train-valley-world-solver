[← Back to README](../README.md)

# 🧪 Experiment log

Use one entry per experiment. Keep failed experiments; they are useful evidence.

## 📋 Entry template

### EXP-XXX — Short title

- **Date:**
- **Game version:**
- **Level / scenario:**
- **Environment:** Windows version, resolution, scaling, graphics settings
- **Question / hypothesis:**
- **Setup:**
- **Procedure:**
- **Observed result:**
- **Screenshots / artefacts:**
- **Conclusion:**
- **Follow-up:**

---

## 🔍 EXP-001 — Initial reconnaissance

- **Status:** Not started
- **Question:** What are the game's board representation, available player actions and level success conditions?
- **Suggested procedure:** Capture a representative level and results screen; manually test a small number of
  actions; record visible state changes and any costs.
- **Expected output:** A mechanics reference with confirmed facts, uncertain observations and open questions.
- **Recording:** use `tvw-recon` (`.venv\Scripts\tvw-recon` on Windows). Check the environment first (every
  sidecar records it too), then capture each screen with a label saying what it shows:

  ```powershell
  tvw-recon env --window-title "<game window title>"
  tvw-recon capture --window-title "<game window title>" --label main-menu --delay 5
  tvw-recon capture --window-title "<game window title>" --label level-01-start --delay 5 --session exp-001
  ```

  `--delay` gives time to bring the game to the front: the capture is refused if the game isn't in the
  foreground. Each capture writes `<UTC timestamp>-<label>.png` and a `.json` sidecar into
  `experiments/recon/<session>/` (default session: today's UTC date). That folder is git-ignored: reference the
  files from this entry, and commit chosen screenshots elsewhere deliberately. The game window title is not yet
  verified; record the one you used. The sidecar's `environment.game.file_version` is read from the game
  executable, or is `"unknown"`.
