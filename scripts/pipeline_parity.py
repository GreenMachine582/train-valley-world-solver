"""Compare the pipelines under ``vision run`` with ``tvw-detect`` on saved frames.

    python scripts/pipeline_parity.py <folders of PNG frames...> [--json report.json]

Each folder is one capture session. Four comparisons per folder:

* ``grid``: ``tvw-detect grid <png>`` against ``tvw-grid``.
* ``frame``: ``tvw-detect cells <png>`` against the pipeline with ``calibration: frame``.
* ``session``: ``tvw-detect calibrate --no-retry``, then ``cells --calibration``, against the
  pipeline's default.
* ``retry``: the same with ``calibrate``'s retry pass, which places earlier frames once later
  ones are known. A pipeline session cannot do that: ``process`` returns each result at once.

Values are compared exactly, at the precision ``tvw-detect`` writes them (confidence 4 places,
distance 3, polygons 2). The one translation: ``tvw-detect`` names a frame by its file stem and
``vision run`` by its file name, and a registration refusal quotes those names.

Exit codes: 0 ``grid``, ``frame`` and ``session`` agree everywhere, 1 they differ somewhere.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from vision_workbench import cli as vision_cli

from tvw_solver import detect_cli

Frames = dict[str, dict[str, Any]]  # by file name: {"refusal": ...} or {"cells": ...}


def _quiet(main: Any, argv: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = main(argv)
    return code, out.getvalue()


def _cell(label: str, best: str, score: float, distance: float, reason: Any, polygon: Any) -> Any:
    return (
        label,
        best,
        round(score, 4),
        round(distance, 3),
        reason,
        tuple((round(x, 2), round(y, 2)) for x, y in polygon),
    )


def pipeline_frames(folder: Path, out: Path, calibration: str) -> Frames:
    out.mkdir(parents=True)
    config = out / "config.json"
    config.write_text(json.dumps({"calibration": calibration}), encoding="utf-8")
    results = out / "results"
    code, text = _quiet(
        vision_cli.main,
        ["run", "tvw-cells", str(folder), str(results), "--config", str(config)],
    )
    if code != 0:
        raise RuntimeError(f"vision run {folder} exited {code}: {text}")
    frames: Frames = {}
    for png in sorted(folder.glob("*.png")):
        data = json.loads((results / f"{png.name}.json").read_text(encoding="utf-8"))
        result = data.get("result", data)
        if result["status"] == "refused":
            refusal = result["refusal"]
            detail = refusal["detail"].replace(".png:", ":")
            frames[png.name] = {"refusal": (refusal["code"], detail)}
            continue
        cells = {}
        for o in result["observations"]:
            d = o["data"]
            cells[(d["u"], d["v"])] = _cell(
                o["label"] or "unknown",
                d["best_class"],
                o["score"],
                d["distance"],
                d["unknown_reason"],
                o["polygon"],
            )
        frames[png.name] = {"cells": cells}
    return frames


def _grid(homography: Any, region: Any, data: Any) -> Any:
    measured = ("points", "inlier_ratio", "rms_px", "line_contrast", "coverage")
    return (
        tuple(tuple(row) for row in homography),
        tuple(tuple(point) for point in region),
        tuple(data["region_uv"]),
        tuple(data[name] for name in measured),
    )


def pipeline_grids(folder: Path, out: Path) -> Frames:
    code, text = _quiet(vision_cli.main, ["run", "tvw-grid", str(folder), str(out)])
    if code != 0:
        raise RuntimeError(f"vision run {folder} exited {code}: {text}")
    frames: Frames = {}
    for png in sorted(folder.glob("*.png")):
        data = json.loads((out / f"{png.name}.json").read_text(encoding="utf-8"))
        result = data.get("result", data)
        if result["status"] == "refused":
            frames[png.name] = {"refusal": (result["refusal"]["code"], result["refusal"]["detail"])}
            continue
        (seen,) = result["observations"]
        space = result["spaces"][0]["to_image"]
        frames[png.name] = {"grid": _grid(space, seen["polygon"], seen["data"])}
    return frames


def detector_grids(folder: Path, out: Path) -> Frames:
    frames: Frames = {}
    for png in sorted(folder.glob("*.png")):
        code, text = _quiet(detect_cli.main, ["grid", str(png), "--out", str(out)])
        if code not in (detect_cli.EXIT_FOUND, detect_cli.EXIT_NOT_FOUND):
            raise RuntimeError(f"tvw-detect grid {png} exited {code}")
        d = json.loads(text)
        if not d["found"]:
            frames[png.name] = {"refusal": (d["reason"], d["detail"])}
            continue
        data = {**d["confidence"], "region_uv": d["region_uv"]}
        frames[png.name] = {"grid": _grid(d["homography"], d["region"], data)}
    return frames


def _summary(frame: dict[str, Any]) -> Any:
    if "refusal" in frame:
        return frame["refusal"]
    return f"read {len(frame['cells'])} cells" if "cells" in frame else "found a grid"


def _detect_cells(png: Path, out: Path, profile: Path | None) -> dict[str, Any]:
    argv = ["cells", str(png), "--out", str(out)]
    if profile is not None:
        argv += ["--calibration", str(profile)]
    code, text = _quiet(detect_cli.main, argv)
    if code == detect_cli.EXIT_NOT_FOUND:
        refused = json.loads(text)
        return {"refusal": (refused["reason"], refused["detail"])}
    if code != detect_cli.EXIT_FOUND:
        raise RuntimeError(f"tvw-detect cells {png} exited {code}")
    data = json.loads((out / f"{png.stem}.cells.json").read_text(encoding="utf-8"))
    return {
        "cells": {
            (o["u"], o["v"]): _cell(
                o["label"],
                o["best_class"],
                o["confidence"],
                o["distance"],
                o["unknown_reason"],
                o["polygon"],
            )
            for o in data["observations"]
        }
    }


def detector_frames(folder: Path, out: Path, mode: str) -> Frames:
    pngs = sorted(folder.glob("*.png"))
    if mode == "frame":
        return {p.name: _detect_cells(p, out, None) for p in pngs}
    argv = ["calibrate", *map(str, pngs), "--out", str(out)]
    if mode == "session":
        argv.append("--no-retry")
    code, text = _quiet(detect_cli.main, argv)
    if code not in (detect_cli.EXIT_FOUND, detect_cli.EXIT_NOT_FOUND):
        raise RuntimeError(f"tvw-detect calibrate {folder} exited {code}")
    failed = {f["frame_id"]: (f["reason"], f["detail"]) for f in json.loads(text)["failed"]}
    return {
        p.name: {"refusal": failed[p.stem]}
        if p.stem in failed
        else _detect_cells(p, out, out / "calibration.json")
        for p in pngs
    }


def differences(ours: Frames, theirs: Frames) -> list[str]:
    found = []
    for name in sorted(theirs):
        a, b = ours[name], theirs[name]
        if a == b:
            continue
        if "cells" in a and "cells" in b:
            keys = a["cells"].keys() | b["cells"].keys()
            differing = [k for k in keys if a["cells"].get(k) != b["cells"].get(k)]
            found.append(f"{name}: {len(differing)} of {len(keys)} cells differ")
        else:
            found.append(f"{name}: pipeline {_summary(a)}; tvw-detect {_summary(b)}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--json", type=Path, help="also write the report here")
    args = parser.parse_args(argv)
    report: dict[str, Any] = {}
    agreed = True
    with tempfile.TemporaryDirectory() as tmp:
        for i, folder in enumerate(args.folders):
            work = Path(tmp) / str(i)
            runs = {
                calibration: pipeline_frames(folder, work / f"vision-{calibration}", calibration)
                for calibration in ("frame", "session")
            }
            entry: dict[str, Any] = {"frames": len(runs["frame"])}
            theirs = detector_grids(folder, work / "detect-grid")
            diffs = differences(pipeline_grids(folder, work / "vision-grid"), theirs)
            entry["grid"] = {
                "found": sum("grid" in f for f in theirs.values()),
                "refused": sum("refusal" in f for f in theirs.values()),
                "differences": diffs,
            }
            agreed = agreed and not diffs
            for mode in ("frame", "session", "retry"):
                theirs = detector_frames(folder, work / f"detect-{mode}", mode)
                ours = runs["frame" if mode == "frame" else "session"]
                diffs = differences(ours, theirs)
                entry[mode] = {
                    "cells": sum(len(f.get("cells", {})) for f in theirs.values()),
                    "refused": sum("refusal" in f for f in theirs.values()),
                    "differences": diffs,
                }
                if mode != "retry" and diffs:
                    agreed = False
            report[folder.name] = entry
            print(folder.name, json.dumps(entry), flush=True)
    if args.json is not None:
        args.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0 if agreed else 1


if __name__ == "__main__":
    sys.exit(main())
