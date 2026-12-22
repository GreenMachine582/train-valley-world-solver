"""EXP-008 follow-up: how far the served cell polygons are from the game's grid crossings.

For each frame of the EXP-007 session profile, the grid crossings are the members of the
well-fitting crossing patches (`cell_geometry.FrameGeometry.grid_points`, RMS <= 1.5 px). The
distance of each crossing to the nearest drawn cell corner is measured for:

- ``flat``: the profile's homography, as before `per-cell-geometry`;
- ``own``: the frame's camera and its own clear readings (GET /api/frames/cells without a map);
- ``others``: the frame's camera with the vertex table of the *other* frames only (held out:
  no height of this frame is used);
- ``map``: the vertex table of every frame, filled from the frame's own readings (what the
  studio serves with a built board map).

Off-plane crossings (their patch fits at |z| > 0.25) are reported apart, since the flat overlay
is right on flat ground. Writes ``geometry-followup.json`` beside the EXP-008 evidence.

    python scripts/exp008_geometry_followup.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from tvw_solver.perception import BoardCalibration, filters
from tvw_solver.perception import cell_geometry as cg
from tvw_solver.perception.cells import candidate_cells

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "experiments" / "evidence" / "exp-007" / "calibration-session.json"
OUT = ROOT / "experiments" / "evidence" / "exp-008" / "geometry-followup.json"
OFF_PLANE = 0.25


def stats(d: np.ndarray) -> dict[str, Any]:
    if len(d) == 0:
        return {"n": 0}
    p50, p90, p95, p99 = np.percentile(d, [50, 90, 95, 99])
    return {
        "n": len(d),
        "mean_px": round(float(d.mean()), 2),
        "p50_px": round(float(p50), 2),
        "p90_px": round(float(p90), 2),
        "p95_px": round(float(p95), 2),
        "p99_px": round(float(p99), 2),
    }


def main() -> None:
    cal = BoardCalibration.load(PROFILE)
    frames = {}
    for fid, fc in cal.frames.items():
        frames[fid] = (fc, cg.measure_frame(filters.load_rgb(ROOT / str(fc.path)), fc))
    rows = []
    for fid, (fc, fg) in frames.items():
        cells = candidate_cells(fc)
        own = cg.frame_vertices(fg)
        others = cg.detect_vertices(g for f, (_, g) in frames.items() if f != fid)
        every = cg.detect_vertices(g for _, g in frames.values())
        tables = {"own": own, "others": others, "map": {**own, **every}}
        polys = {"flat": [fc.board_cell_polygon(u, v) for u, v in cells]}
        for name, table in tables.items():
            shapes = cg.cell_shapes(cg.Geometry(table), fg.camera, cells)
            polys[name] = [s.polygon for s in shapes]
        off = np.abs(fg.grid_point_z) > OFF_PLANE
        row: dict[str, Any] = {
            "frame_id": fid,
            "refit_points": fg.camera.refit_points,
            "refit_shift_px": round(fg.camera.refit_shift_px, 3),
            "clear_vertices": len(fg.heights),
            "heights_seen": sorted({float(h) for h in fg.heights.values()}),
            "crossings": int(len(fg.grid_points)),
            "off_plane_crossings": int(off.sum()),
        }
        for name, p in polys.items():
            row[name] = {
                "all": stats(cg.corner_distances(fg.grid_points, p)),
                "off_plane": stats(cg.corner_distances(fg.grid_points[off], p)),
            }
        rows.append(row)
        print(
            f"{fid:16s} off-plane n={row['off_plane_crossings']:4d}  "
            + "  ".join(
                f"{n}: mean {row[n]['off_plane'].get('mean_px', '-')} "
                f"p95 {row[n]['off_plane'].get('p95_px', '-')}"
                for n in polys
            )
        )
    result = {
        "kind": "tvw-exp008-geometry-followup",
        "geometry_version": cg.VERSION,
        "config": cg.GeometryConfig().to_dict(),
        "profile": PROFILE.relative_to(ROOT).as_posix(),
        "metric": "distance (px) from each grid crossing of a patch fitting at RMS <= 1.5 px to "
        "the nearest drawn cell corner; off_plane: crossings of patches at |z| > 0.25",
        "frames": rows,
    }
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
