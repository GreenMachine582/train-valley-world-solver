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

## 🧮 ADR-005 — Image processing: numpy and OpenCV (headless)

**Status:** Accepted (2026-12-20)

**Context:** Board detection (`perception/`, [architecture.md](architecture.md#perception)) works on saved
1440 x 1080 frames: it needs to decode PNGs, filter whole images (Gaussian blur, second derivatives, oriented
smoothing, local maxima), estimate a global shift between two frames, and draw overlays. AGENTS.md rule 10
asks for a feasibility test before adding a large dependency. The capture side has none of this: its PNG code
only encodes.

**Options:**

1. Pure numpy: array maths and FFTs are there, but separable and oriented convolutions, morphology, phase
   correlation, PNG decoding (zlib plus the five PNG row filters) and line drawing would all be written and
   maintained here, and per-pixel Python loops would be slow on 1.5 Mpx frames.
2. numpy plus [`opencv-python-headless`](https://pypi.org/project/opencv-python-headless/) (no GUI modules, so
   no Qt or X libraries on Linux CI).
3. scikit-image or SciPy: comparable filters, but more packages to pull in for the same operations. Not
   measured.

**Evidence:** measured on 2026-12-20 on the Windows 11 machine of EXP-001 (Python 3.12.16, uv), in this
branch's venv:

| Measure | numpy 2.5.5 | opencv-python-headless 5.1.0.95 |
|---|---|---|
| Wheel, win_amd64 | 12.6 MB | 47.8 MB |
| Wheel, manylinux x86_64 (CI) | 15.7 MB | 57.7 MB (manylinux2014) / 63.7 MB (manylinux_2_28) |
| Installed on Windows | 22 MB + 21 MB `numpy.libs` | 126 MB (`cv2/`) |
| `python -X importtime`, cumulative | 172–238 ms (3 runs) | `import cv2` incl. numpy: 546 ms first run, 208–287 ms after |

- The venv grew from 76 MB to 244 MB.
- The feasibility call, `cv2.Canny(gray, 50, 150)` then `cv2.HoughLinesP(edges, 1, pi/180, 80,
  minLineLength=40, maxLineGap=5)` on the grey `grid-on-001` frame (1440 x 1080), took 48 ms and returned 93
  segments. The detector ended up not using Canny or Hough (EXP-003): it uses `GaussianBlur`, `Sobel`,
  `filter2D`, `dilate`, `phaseCorrelate`, `warpAffine`, `imdecode`/`imencode`, `line` and `polylines`. A full
  single-frame detection takes 0.4–0.6 s per frame here.
- CI (ubuntu-latest) installs both from the lock and runs the same tests, which proves the Linux wheels.

**Decision:** Add `numpy>=2.5` and `opencv-python-headless>=5.1` as runtime dependencies (the lower bounds are
the versions tested, nothing older was tried). All OpenCV calls in
perception live in `perception/filters.py` (plus drawing in `perception/overlay.py`); the geometry
(homographies, RANSAC, lattice growth, polygons) is pure numpy in `perception/lattice.py`, so it is testable on
plain arrays and could move to another image library unchanged.

**Typing:** mypy strict needs neither a stubs package nor an override: OpenCV 5.1's wheel ships its own stubs
(`cv2/__init__.pyi` and `py.typed`), and numpy arrays are typed with `numpy.typing.NDArray`.

**Consequences:** About 60–80 MB of wheels per install and some 200–550 ms of import time, paid only by code
that imports `tvw_solver.perception` (capture and `tvw-recon` do not). OpenCV also offers what later perception
steps are likely to need (template matching, contours, colour conversion) without another dependency. The
headless build cannot open windows (`cv2.imshow`); overlays are written to files instead.

## 🖥️ ADR-006 — Perception studio: FastAPI and uvicorn as an optional `gui` extra

**Status:** Accepted (2026-12-21)

**Context:** Phase 1S ([roadmap.md](roadmap.md)) needs an interactive tool to label board cells, compare a
cell across the frames that show it, validate the board map and tune detector configs stage by stage. The
operator reviews frames in a browser-sized view with a canvas, hotkeys and brushing, which is awkward in
desktop toolkits and impossible with the headless OpenCV build (ADR-005). The studio talks to the perception
code through a small HTTP API ([studio-api.md](studio-api.md)), so the front end (plain JS and canvas, no npm
and no build step) and the server can be built in parallel.

**Options:**

1. A desktop GUI (Qt, Tk): heavy native dependencies, and the headless OpenCV build cannot show windows.
2. A notebook or Streamlit-style app: fast to start, but weak at per-cell canvas interaction and hotkeys.
3. [FastAPI](https://fastapi.tiangolo.com/) served by [uvicorn](https://www.uvicorn.org/), with static files:
   typed request and response models (pydantic), a test client, and the same server can later host run
   dashboards and control.

**Decision:** Option 3, chosen by the project owner for the whole project (later run dashboards and control
will reuse it). Add `fastapi>=0.115` and `uvicorn>=0.34` as the optional extra `gui`, and `httpx>=0.28` to
`dev` (FastAPI's `TestClient` needs it). The lower bounds are the versions the studio is written against;
nothing older was tried. They are an optional extra so that perception, the solver and capture stay
dependency-light and install without a web stack. `tvw-studio` tells the user to install the extra when it is
missing, and the studio tests skip when FastAPI is absent; CI installs the extra and runs them.

**Safety:** `tvw-studio` binds `127.0.0.1` only and has no option to change that, because the API has no
authentication and reads and writes files under its root. Paths in the API are relative to that root and
escaping it is rejected ([studio-api.md](studio-api.md#conventions)).

**Consequences:** One more optional stack (about a dozen small pure-Python packages) and a `tvw-studio`
console script. The studio package holds no perception logic: it reuses `tvw_solver.perception`.

## 🔌 ADR-007 — Vision Workbench pipelines as an optional `vision` extra

**Context:** The owner wants the existing detectors to run in
[Vision Workbench](https://github.com/GreenMachine582/vision-workbench), one pipeline per feature.

**Decision:** `tvw_solver.pipelines` offers them as `vision.pipelines` entry points that only translate the
detectors' results ([pipelines.md](pipelines.md)). `vision-workbench[images]`, pinned to the git tag `v0.7.0` (`finish()` needs `v0.6.0` or later), is
the optional extra `vision` (`dev` includes it, for the tests). The workbench's app extra is not used.

**Consequences:** The solver installs and runs without the workbench. Its contract is at major 0, so moving the pin
may need changes here. The solver itself still calls the detectors directly.

## 📝 Future decisions to record

- Input backend (the capture backend is ADR-004).
- OCR stack (image processing is ADR-005).
- Model framework and model-serving approach.
- Board representation.
- Planner formulation and optimisation objectives.
- Dataset format and annotation tooling.
- Supported game versions and display configurations.
