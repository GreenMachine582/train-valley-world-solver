"""EXP-008: measure where the game's grid crossings sit against each frame's flat homography.

For every calibrated frame: fit the pinhole camera behind its board homography, find the
crossing-score maxima, group them into patches of one lattice phase, and fit each patch's
height (`tvw_solver.perception.terrain`). Then compare heights of the same board vertices across
frames, refit each frame's homography on its flat patch only (the bias check), and draw overlay
crops. Writes ``results.json`` and the crops into ``--out``.

    python scripts/exp008_terrain_offsets.py --recon <dir with the 2026-12-20 recon frames>

Without ``--recon`` only the committed frames are measured (the session profile of EXP-007 and
``pan-mid-009``). With it, the zoom ladder steps 5-20 of 07:00 UTC are calibrated afresh
against step 5, which gives the same board frame as the session profile.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tvw_solver.perception import (
    BoardCalibration,
    FrameCalibration,
    GridDetectionConfig,
    filters,
    grid,
    lattice,
    terrain,
)

ROOT = Path(__file__).resolve().parents[1]
EXP7 = ROOT / "experiments" / "evidence" / "exp-007"
PRINCIPAL = (720.0, 540.0)  # client-area centre, 1440 x 1080
FLAT_Z = 0.05  # |z| below this: the frame's own plane
MIN_PATCH = 12


def load_frames(recon: Path | None) -> list[tuple[str, FrameCalibration, str]]:
    """(frame_id, calibration, profile name) for every frame to measure."""
    out: list[tuple[str, FrameCalibration, str]] = []
    session = json.loads((EXP7 / "calibration-session.json").read_text(encoding="utf-8"))
    for d in session["frames"]:
        out.append((d["frame_id"], FrameCalibration.from_dict(d), "session"))
    own = json.loads((EXP7 / "calibration-pan-mid-009.json").read_text(encoding="utf-8"))
    for d in own["frames"]:
        out.append((d["frame_id"], FrameCalibration.from_dict(d), "pan-mid-009"))
    if recon is not None:
        cal = BoardCalibration()
        for step in range(5, 21):
            path = next(recon.glob(f"20261220T0700*-zoom_ladder-{step:03d}.png"))
            fc = cal.add_frame(filters.load_rgb(path), frame_id=f"ladder-{step:03d}", path=path)
            if isinstance(fc, FrameCalibration):
                out.append((fc.frame_id, fc, "ladder"))
            else:
                print(f"ladder step {step}: {fc.reason} {fc.detail}")
    return out


def image_path(fc: FrameCalibration) -> Path:
    p = Path(fc.path or "")
    return p if p.is_absolute() else ROOT / p


def measure(
    fid: str,
    fc: FrameCalibration,
    profile: str,
    cfg: GridDetectionConfig,
    homography: np.ndarray | None = None,
) -> dict[str, Any]:
    h = fc.board_to_screen_matrix if homography is None else homography
    cam = terrain.fit_camera(h, PRINCIPAL)
    assert cam is not None
    # The other camera the homography allows: principal point on the horizon, so the board's
    # vertical stays vertical on screen. Its residuals are reported beside the first model's.
    alt = terrain.fit_camera(h, (PRINCIPAL[0], horizon_y(h)))
    assert alt is not None
    rgb = filters.load_rgb(image_path(fc))
    gray = filters.to_gray(rgb)
    mask = grid.search_mask(gray.shape, cfg)
    cs = grid.crossing_score(gray, mask, cfg)
    assert cs is not None
    centre_uv = lattice.apply_homography(np.linalg.inv(h), np.array([PRINCIPAL]))[0]
    pitch = terrain.local_pitch(h, float(centre_uv[0]), float(centre_uv[1]))
    # The crossing marks' arms give extra maxima at close zoom: suppress within a fifth of a cell.
    pts, w = terrain.crossing_points(cs.score, cs.level, nms_radius=max(5, round(0.2 * pitch)))
    patches = terrain.plane_patches(pts, w, h, min_points=MIN_PATCH)
    rows = []
    for k, p in enumerate(patches):
        fit = terrain.fit_patch_height(p, cam)
        alt_fit = terrain.fit_patch_height(p, alt)
        assert fit is not None and alt_fit is not None
        verts, zs, rest = terrain.vertex_heights(p, cam, fit.shift)
        c = verts.mean(axis=0)
        x0, y0 = cam.project(float(c[0]), float(c[1]), 0.0)
        x1, y1 = cam.project(float(c[0]), float(c[1]), fit.z)
        lp = terrain.local_pitch(h, float(c[0]), float(c[1]))
        dx, dy = cam.height_direction(float(c[0]), float(c[1]))
        rows.append(
            {
                "patch": k,
                "points": len(p.points),
                "phase": [round(p.phase[0], 3), round(p.phase[1], 3)],
                "spread_cells": round(p.spread, 3),
                "z_cells": round(fit.z, 3),
                "shift": list(fit.shift),
                "rms_px": round(fit.rms_px, 2),
                "alias": {
                    "shift": list(fit.alias_shift),
                    "z_cells": round(fit.alias_z, 3),
                    "rms_px": round(fit.alias_rms_px, 2),
                },
                "vertical_camera": {
                    "z_cells": round(alt_fit.z, 3),
                    "shift": list(alt_fit.shift),
                    "rms_px": round(alt_fit.rms_px, 2),
                },
                "vertex_z_std": round(float(zs.std()), 3),
                "vertex_off_vertical_px_median": round(float(np.median(rest)), 2),
                "board_u": [int(verts[:, 0].min()), int(verts[:, 0].max())],
                "board_v": [int(verts[:, 1].min()), int(verts[:, 1].max())],
                "screen_centre": [round(float(v), 1) for v in p.points.mean(axis=0)],
                "local_pitch_px": round(lp, 2),
                "offset_px": [round(x1 - x0, 2), round(y1 - y0, 2)],
                "offset_pitch": round(math.hypot(x1 - x0, y1 - y0) / lp, 3),
                "camera_vertical_lean_deg": round(math.degrees(math.atan2(dx, -dy)), 2),
                "_verts": verts,
                "_z": zs,
                "_patch": p,
                "_fit": fit,
            }
        )
    return {
        "frame_id": fid,
        "profile": profile,
        "image": image_path(fc).relative_to(ROOT).as_posix()
        if profile != "ladder"
        else Path(fc.path or "").name,
        "pitch_centre_px": round(pitch, 2),
        "grid_points": fc.grid_points,
        "grid_rms_px": fc.grid_rms_px,
        "content_hash": fc.content_hash,
        "camera": {
            "focal_px": round(cam.focal_px, 1),
            "vertical_camera_focal_px": round(alt.focal_px, 1),
            "elevation_deg": round(cam.elevation_deg, 3),
            "distance_cells": round(cam.distance_cells, 1),
            "axis_ratio": round(cam.axis_ratio, 4),
            "horizon_y_px": round(horizon_y(h), 1),
        },
        "crossings": len(pts),
        "patches": rows,
        "_h": h,
        "_cam": cam,
        "_rgb": rgb,
        "_pts": pts,
    }


def horizon_y(h: np.ndarray) -> float:
    """Screen y of the board plane's horizon at the centre column."""
    line = np.linalg.inv(h).T @ np.array([0.0, 0.0, 1.0])
    return float(-(line[0] * PRINCIPAL[0] + line[2]) / line[1])


def bias(frame: dict[str, Any], cfg: GridDetectionConfig) -> dict[str, Any] | None:
    """Refit the homography on the flat patch only and compare it with the stored one."""
    flat = [r for r in frame["patches"] if abs(r["z_cells"]) < FLAT_Z]
    if not flat:
        return None
    main = max(flat, key=lambda r: r["points"])
    p: terrain.PlanePatch = main["_patch"]
    uv = (main["_verts"]).astype(np.float64)
    h0 = frame["_h"]
    h1 = lattice.fit_homography(uv, p.points)
    if h1 is None:
        return None
    keep = lattice.residuals(h1, uv, p.points) < cfg.ransac_threshold_px
    h1 = lattice.fit_homography(uv[keep], p.points[keep])
    assert h1 is not None
    u0, v0 = uv.min(axis=0)
    u1, v1 = uv.max(axis=0)
    gu, gv = np.meshgrid(np.arange(u0, u1 + 1), np.arange(v0, v1 + 1))
    g = np.stack([gu.ravel(), gv.ravel()], axis=1).astype(np.float64)
    a, b = lattice.apply_homography(h0, g), lattice.apply_homography(h1, g)
    inside = (a[:, 0] > 100) & (a[:, 0] < 1340) & (a[:, 1] > 80) & (a[:, 1] < 1000)
    d = np.linalg.norm(a - b, axis=1)[inside]
    cam1 = terrain.fit_camera(h1, PRINCIPAL)
    # Off-plane crossings close enough to the flat prediction to enter a 2 px RANSAC fit.
    near = 0
    total = 0
    for r in frame["patches"]:
        if r is main or abs(r["z_cells"]) < FLAT_Z:
            continue
        q: terrain.PlanePatch = r["_patch"]
        quv = lattice.apply_homography(np.linalg.inv(h0), q.points)
        res = np.linalg.norm(lattice.apply_homography(h0, np.round(quv)) - q.points, axis=1)
        near += int((res < cfg.ransac_threshold_px).sum())
        total += len(res)
    frame["_h_refit"] = h1
    return {
        "flat_points": int(keep.sum()),
        "refit_shift_px_median": round(float(np.median(d)), 3),
        "refit_shift_px_max": round(float(d.max()), 3),
        "refit_shift_pitch_max": round(float(d.max()) / frame["pitch_centre_px"], 4),
        "refit_elevation_deg": None if cam1 is None else round(cam1.elevation_deg, 3),
        "refit_focal_px": None if cam1 is None else round(cam1.focal_px, 1),
        "off_plane_crossings": total,
        "off_plane_within_ransac_px": near,
    }


def cross_frame(frames: list[dict[str, Any]]) -> dict[str, Any]:
    """Fitted plane heights of the same board vertex in different images of the session board
    frame. Duplicate images (the same content hash) count once; frames whose homography moved by
    more than 0.1 pitch when refitted on the flat patch (the bias check) are left out; patches
    with an RMS over 1.5 px are left out."""
    per_vertex: dict[tuple[int, int], dict[str, float]] = defaultdict(dict)
    seen: set[str] = set()
    used = []
    for fr in frames:
        b = fr["bias"]
        if fr["profile"] == "pan-mid-009" or fr["content_hash"] in seen:
            continue
        if b is None or b["refit_shift_pitch_max"] > 0.1:
            continue
        seen.add(fr["content_hash"])
        used.append(fr["frame_id"])
        for r in fr["patches"]:
            if r["rms_px"] > 1.5:
                continue
            for u, v in r["_verts"]:
                per_vertex[(int(u), int(v))][fr["frame_id"]] = r["z_cells"]
    multi = {k: v for k, v in per_vertex.items() if len(v) >= 2}

    def summary(items: dict[tuple[int, int], dict[str, float]]) -> dict[str, Any]:
        ranges = [max(v.values()) - min(v.values()) for v in items.values()]
        return {
            "vertices": len(items),
            "range_cells_percentiles_50_90_99_max": [
                round(float(x), 3) for x in [*np.percentile(ranges, [50, 90, 99]), max(ranges)]
            ]
            if ranges
            else None,
        }

    off = {k: v for k, v in multi.items() if abs(float(np.mean(list(v.values())))) > 0.25}
    # Vertices that one frame puts off the plane and another on it: a patch boundary drawn
    # differently, or a level misread.
    split = {
        f"{k[0]},{k[1]}": v for k, v in multi.items() if max(v.values()) - min(v.values()) > 0.25
    }
    return {
        "frames_used": used,
        "all": summary(multi),
        "off_plane": summary(off),
        "disagreeing_vertices": len(split),
        "disagreeing_examples": dict(list(split.items())[:10]),
    }


def save_panels(out: Path, panels: list[np.ndarray], title: str) -> None:
    """Panels side by side under a title bar, as a maximally compressed PNG."""
    panel = np.concatenate(panels, axis=1)
    bar = np.zeros((22, panel.shape[1], 3), np.uint8)
    cv2.putText(bar, title, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    rgb = np.concatenate([bar, panel], axis=0)
    ok, buf = cv2.imencode(
        ".png", np.ascontiguousarray(rgb[:, :, ::-1]), [cv2.IMWRITE_PNG_COMPRESSION, 9]
    )
    assert ok
    out.write_bytes(buf.tobytes())


def draw_crop(
    frame: dict[str, Any], box: tuple[int, int, int, int], scale: int, out: Path, title: str
) -> None:
    """Raw crop | flat prediction (cyan) and measured crossings (yellow) | terrain-corrected
    prediction (magenta) for the patches in view."""
    x0, y0, x1, y1 = box
    rgb = frame["_rgb"]
    raw = cv2.resize(rgb[y0:y1, x0:x1], None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    flat = raw.copy()
    corr = raw.copy()
    h = frame["_h"]
    cam: terrain.CameraFit = frame["_cam"]
    hinv = np.linalg.inv(h)
    corners = lattice.apply_homography(
        hinv, np.array([[x0, y0], [x1, y0], [x0, y1], [x1, y1]], dtype=np.float64)
    )
    ua, va = np.floor(corners.min(axis=0)).astype(int) - 3
    ub, vb = np.ceil(corners.max(axis=0)).astype(int) + 3

    def to_px(p: np.ndarray) -> np.ndarray:
        return np.round((p - [x0, y0]) * scale).astype(np.int32)

    def draw_lattice(
        img: np.ndarray, z_of: dict[tuple[int, int], float], colour: tuple[int, int, int]
    ) -> None:
        for u in range(ua, ub + 1):
            for v in range(va, vb + 1):
                for du, dv in ((1, 0), (0, 1)):
                    za = z_of.get((u, v))
                    zb = z_of.get((u + du, v + dv))
                    if za is None or zb is None:
                        continue
                    p = cam.project_many(
                        np.array([[u, v, za], [u + du, v + dv, zb]], dtype=np.float64)
                    )
                    a, b = to_px(p)
                    cv2.line(
                        img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), colour, 1, cv2.LINE_AA
                    )

    zero = {(u, v): 0.0 for u in range(ua, ub + 2) for v in range(va, vb + 2)}
    draw_lattice(flat, zero, (0, 255, 255))
    terrain_z = dict(zero)
    for r in frame["patches"]:
        if r["rms_px"] > 1.5:
            continue
        for u, v in r["_verts"]:
            terrain_z[(int(u), int(v))] = r["z_cells"]
    # Only edges whose two ends share a height are drawn on the corrected panel: across a cliff
    # the game draws no grid line to compare with.
    for u in range(ua, ub + 1):
        for v in range(va, vb + 1):
            for du, dv in ((1, 0), (0, 1)):
                za, zb = terrain_z.get((u, v)), terrain_z.get((u + du, v + dv))
                if za is None or zb is None or abs(za - zb) > 1e-6:
                    continue
                p = cam.project_many(np.array([[u, v, za], [u + du, v + dv, zb]], dtype=np.float64))
                a, b = to_px(p)
                cv2.line(
                    corr,
                    (int(a[0]), int(a[1])),
                    (int(b[0]), int(b[1])),
                    (255, 0, 255),
                    1,
                    cv2.LINE_AA,
                )
    for x, y in frame["_pts"]:
        if x0 <= x < x1 and y0 <= y < y1:
            c = to_px(np.array([x, y]))
            cv2.circle(flat, (int(c[0]), int(c[1])), 3, (255, 255, 0), 1, cv2.LINE_AA)
    save_panels(out, [raw, flat, corr], title)


def draw_bias_crop(
    frame: dict[str, Any], box: tuple[int, int, int, int], scale: int, out: Path, title: str
) -> None:
    """Raw crop | stored homography (cyan) | homography refitted on the flat patch (magenta),
    both drawn flat, with the measured crossings (yellow)."""
    x0, y0, x1, y1 = box
    rgb = frame["_rgb"]
    raw = cv2.resize(rgb[y0:y1, x0:x1], None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    panels = [raw]
    for h, colour in ((frame["_h"], (0, 255, 255)), (frame["_h_refit"], (255, 0, 255))):
        img = raw.copy()
        corners = lattice.apply_homography(
            np.linalg.inv(h), np.array([[x0, y0], [x1, y0], [x0, y1], [x1, y1]], dtype=np.float64)
        )
        ua, va = np.floor(corners.min(axis=0)).astype(int) - 2
        ub, vb = np.ceil(corners.max(axis=0)).astype(int) + 2
        for fixed_u in (True, False):
            for k in range(ua if fixed_u else va, (ub if fixed_u else vb) + 1):
                t = np.linspace(va if fixed_u else ua, vb if fixed_u else ub, 200)
                uv = np.column_stack(
                    [np.full_like(t, k), t] if fixed_u else [t, np.full_like(t, k)]
                )
                p = np.round((lattice.apply_homography(h, uv) - [x0, y0]) * scale).astype(np.int32)
                cv2.polylines(img, [p], False, colour, 1, cv2.LINE_AA)
        for x, y in frame["_pts"]:
            if x0 <= x < x1 and y0 <= y < y1:
                c = np.round((np.array([x, y]) - [x0, y0]) * scale).astype(int)
                cv2.circle(img, (int(c[0]), int(c[1])), 3, (255, 255, 0), 1, cv2.LINE_AA)
        panels.append(img)
    save_panels(out, panels, title)


def strip(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: strip(v) for k, v in obj.items() if not k.startswith("_")}
    if isinstance(obj, list):
        return [strip(v) for v in obj]
    return obj


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--recon", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "experiments" / "evidence" / "exp-008")
    ap.add_argument(
        "--crops", default="[]", help="JSON list of [frame_id, x0, y0, x1, y1, scale, title]"
    )
    args = ap.parse_args()
    cfg = GridDetectionConfig()
    loaded = load_frames(args.recon)
    frames = [measure(fid, fc, prof, cfg) for fid, fc, prof in loaded]
    remeasured = []
    for fr, (fid, fc, prof) in zip(frames, loaded, strict=True):
        fr["bias"] = bias(fr, cfg)
        if fr["bias"] is not None and fr["bias"]["refit_shift_pitch_max"] > 0.1:
            # Measure the biased frame again against its flat-patch homography.
            again = measure(fid, fc, prof, cfg, homography=fr["_h_refit"])
            remeasured.append(
                {"frame_id": fid, "camera": again["camera"], "patches": again["patches"]}
            )
    result = {
        "kind": "tvw-exp008-terrain-offsets",
        "principal_point": list(PRINCIPAL),
        "frames": frames,
        "remeasured_on_flat_refit": remeasured,
        "cross_frame": cross_frame(frames),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(
        json.dumps(strip(result), indent=1) + "\n", encoding="utf-8"
    )
    by_id = {fr["frame_id"]: fr for fr in frames}
    for fid, x0, y0, x1, y1, scale, title in json.loads(args.crops):
        draw = draw_bias_crop if title.startswith("bias") else draw_crop
        draw(by_id[fid], (x0, y0, x1, y1), scale, args.out / f"{fid}-{x0}-{y0}.png", title)
    for fr in [*frames, *remeasured]:
        cam = fr["camera"]
        print(fr["frame_id"], f"f {cam['focal_px']:.0f} elevation {cam['elevation_deg']:.2f}")
        for r in fr["patches"]:
            if r["rms_px"] <= 1.5:
                print(
                    f"   n={r['points']:4d} z={r['z_cells']:+.3f} rms={r['rms_px']:.2f}"
                    f" offset={r['offset_pitch']:.3f} pitch u{r['board_u']} v{r['board_v']}"
                )
    print(json.dumps(result["cross_frame"]))


if __name__ == "__main__":
    main()
