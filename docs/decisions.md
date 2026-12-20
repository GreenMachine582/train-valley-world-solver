[← Back to README](../README.md)

# 🧭 Decisions

Architecture decision records. Record important decisions here. Each decision should include context, options,
decision, consequences and the evidence behind it.

## 🧱 ADR-001 — Separate perception, planning and control

**Status:** Proposed

**Context:** CV models, planning algorithms and desktop interaction will evolve at different rates.

**Decision:** Keep these as separate modules with typed interfaces.

**Consequences:** More initial structure, but easier offline testing, model replacement and fault isolation.

## 📏 ADR-002 — Deterministic baseline before deep learning

**Status:** Proposed

**Context:** Railway network planning is likely to contain graph and optimisation problems, while perception may
benefit from ML.

**Decision:** Establish classical CV and deterministic planning baselines before training neural networks.

**Consequences:** Faster early progress and measurable evidence for where ML adds value.

## 🔁 ADR-003 — Closed-loop execution

**Status:** Proposed

**Context:** Desktop actions can fail because of timing, focus, UI changes or incorrect perception.

**Decision:** Observe after meaningful actions and compare actual state with expected state.

**Consequences:** Slower than blind macro playback, but substantially more robust and diagnosable.

## 📸 ADR-004 — Screen capture backend: mss

**Status:** Accepted (2026-12-20)

**Context:** The recon helper (`tvw-recon`, [architecture.md](architecture.md#capture)) needs to copy one
window's on-screen region into an image. AGENTS.md rule 10 asks for a small feasibility test before adding a
desktop dependency. Window discovery itself uses only `ctypes` and Win32, so the only open choice was the grabber.

**Options:**

1. [`mss`](https://pypi.org/project/mss/) 10.2.0: pure Python over `ctypes` (GDI `BitBlt` on Windows), with no
   dependencies of its own.
2. Pillow 13.0.0 `ImageGrab.grab(bbox=..., all_screens=True)`: brings in all of Pillow, a large C extension.

**Evidence:** Measured on 2026-12-20 with a scratch script, Windows 11 Pro 10.0.26300, Python 3.12.16, two
3440x1440 monitors, both at 96 DPI (100% scaling). The process was made per-monitor DPI-aware first. The target
was a topmost Tk window drawing four solid-colour quadrants, so each captured pixel could be checked against a
known value. Each run grabbed the 800x600 client area 20 times with each backend.

| Run | mss median / max (ms) | ImageGrab median / max (ms) | Size (both) | Pixels off pattern (both) |
|---|---|---|---|---|
| 1 | 6.9 / 14.8 | 98.7 / 112.2 | 800x600 | 36 of 480,000 |
| 2 | 6.8 / 13.6 | 100.8 / 126.7 | 800x600 | 36 |
| 3 | 6.8 / 11.3 | 95.3 / 104.7 | 800x600 | 36 |
| 4 | 6.8 / 9.6 | 101.1 / 120.4 | 800x600 | 36 |

- Both backends returned byte-identical images in every run, at exactly the requested size and position.
- The 36 pixels that don't match sit in the two bottom corners, at most 6 px from the edge. That fits Windows 11's
  rounded window corners, and both backends show the same pixels.
- Earlier runs on a 1190x895 region gave the same picture: mss 13.8-14.6 ms median, ImageGrab 99.5-106.0 ms,
  byte-identical output.
- mss was about 14x faster on the 800x600 region and about 7x on the larger one. Both are fast enough for single
  recon shots, but closed-loop capture (ADR-003) will grab often.

**Findings that shaped the design:**

- **A screen-region grab copies whatever is on top.** When another application's full-screen window covered the
  target, both backends captured that window instead (identical, correct, and useless). So `capture_frame`
  refuses a window whose process doesn't own the foreground window (`WindowNotForegroundError`) unless
  `--allow-background` is given. It also refuses a grab that is one flat colour (`BlankFrameError`) and one
  identical to the session's previous capture (`StaleFrameError`). The foreground check is not a full
  occlusion check: a topmost window from another process can still cover the game.
- **DPI scaling above 100% was not exercised.** Both monitors on the test machine are at 96 DPI, so the
  DPI-awareness path is in place but unverified on a scaled display. The tool calls
  `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` before any query, so Win32 rectangles and grabs are
  both in physical pixels. It records the awareness in effect, and the DPI and scale of each window and
  monitor, in every sidecar. A run on a 125% or 150% display should confirm the region still matches.
- **Declare ctypes signatures.** Passing `HWND_TOPMOST` (-1) without `argtypes` truncated it to 32 bits and failed
  with `ERROR_INVALID_WINDOW_HANDLE`. Every foreign function in `capture/win32.py` has `argtypes` and `restype`.

**Decision:** Use `mss` (`mss>=10.2`) as the one runtime dependency for screen grabs, behind the `Grabber`
protocol. PNGs are written by a small standard-library encoder (`capture/png.py`), so saving needs no image
library.

**Consequences:** One small, dependency-free runtime package. A different grabber can replace it behind
`Grabber` if the game needs one: for example Windows Graphics Capture, which can grab a covered window, or
DXGI duplication for exclusive full screen. Whether the game runs in exclusive full screen, where GDI grabs may
come back black, is unknown until EXP-001.

## 📝 Future decisions to record

- Input backend (the capture backend is ADR-004).
- CV/OCR stack.
- Model framework and model-serving approach.
- Board representation.
- Planner formulation and optimisation objectives.
- Dataset format and annotation tooling.
- Supported game versions and display configurations.
