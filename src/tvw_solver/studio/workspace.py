"""The studio's view of its root folder: safe paths, per-process caches, file scans and writes.

Every path an endpoint accepts goes through `Workspace.resolve`, which refuses anything that
leaves the root (docs/studio-api.md, "Paths"). Loaded frames, calibration profiles and cell
models are kept in small LRU caches keyed by the file's mtime and size, so an edited file is read
again. No perception logic lives here.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass, fields
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import numpy as np

from tvw_solver.perception import (
    BoardCalibration,
    CalibrationConfig,
    FrameCalibration,
    GridDetectionConfig,
    filters,
)
from tvw_solver.perception.cells import CellClassifierConfig, CellModel, default_model
from tvw_solver.studio.errors import StudioError, document_errors

log = logging.getLogger(__name__)

IMAGE_CACHE = 16  # frames (1440 x 1080 RGB is about 4.5 MB)
PROFILE_CACHE = 16
MODEL_CACHE = 8
ARTIFACT_CACHE = 2048
SKIP_DIRS = frozenset({"node_modules", "__pycache__", "site-packages", "venv"})
HEAD_BYTES = 512


class LRU[K, V]:
    """A small thread-safe least-recently-used cache (the API runs in a thread pool)."""

    def __init__(self, size: int) -> None:
        self._size = size
        self._items: OrderedDict[K, V] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: K) -> V | None:
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key]

    def put(self, key: K, value: V) -> V:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
            return value

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True)
class LoadedImage:
    array: filters.RgbArray
    content_hash: str


def sha256_of(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def _type_ok(default: Any, value: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, int | float) and not isinstance(value, bool)
    if isinstance(default, tuple):
        return isinstance(value, list | tuple) and all(
            isinstance(x, int | float) and not isinstance(x, bool) for x in value
        )
    return True


def _config(cls: Any, data: dict[str, Any], what: str) -> Any:
    """Build a config dataclass from a dict, refusing unknown keys (``from_dict``) and values of
    a different type from the field's default."""
    try:
        cfg = cls.from_dict(data)
    except (ValueError, TypeError) as exc:
        raise StudioError("invalid-config", f"{what}: {exc}") from exc
    default = cls()
    for f in fields(cls):
        if f.name in data and not _type_ok(getattr(default, f.name), data[f.name]):
            raise StudioError(
                "invalid-config",
                f"{what}: {f.name} must be a {type(getattr(default, f.name)).__name__}, "
                f"got {data[f.name]!r}",
            )
    return cfg


class Workspace:
    """The served root folder with its caches."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._images: LRU[tuple[str, int, int], LoadedImage] = LRU(IMAGE_CACHE)
        self._profiles: LRU[tuple[str, int, int], BoardCalibration] = LRU(PROFILE_CACHE)
        self._models: LRU[tuple[str, int, int], CellModel] = LRU(MODEL_CACHE)
        self._default_model: CellModel | None = None
        self._artifacts: LRU[str, bytes] = LRU(ARTIFACT_CACHE)

    # -- paths ---------------------------------------------------------------------------------

    def resolve(self, rel: str) -> Path:
        """The absolute path of ``rel`` (relative to the root), after ``..`` and symlinks.

        Raises 400 ``path-outside-root`` for an absolute path, a drive, or a path that resolves
        outside the root; 404 ``not-found`` for an empty path.
        """
        if not isinstance(rel, str) or not rel.strip():
            raise StudioError("not-found", "no path given")
        win = PureWindowsPath(rel)
        if (
            "\x00" in rel
            or win.drive
            or win.root
            or PurePosixPath(rel).is_absolute()
            or rel.startswith(("/", "\\"))
        ):
            raise StudioError("path-outside-root", f"{rel!r} is not relative to the studio root")
        try:
            path = (self.root / rel).resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise StudioError("path-outside-root", f"{rel!r} cannot be resolved") from exc
        if not path.is_relative_to(self.root):
            raise StudioError("path-outside-root", f"{rel!r} resolves outside the studio root")
        return path

    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def existing_file(self, rel: str) -> Path:
        path = self.resolve(rel)
        if not path.is_file():
            raise StudioError("not-found", f"no file at {rel!r}")
        return path

    def writable_target(self, rel: str) -> Path:
        """A path a label or board map file may be written to: ``*.json`` under the root, not
        inside a hidden folder."""
        path = self.resolve(rel)
        parts = path.relative_to(self.root).parts
        if not parts or path.suffix != ".json" or any(p.startswith(".") for p in parts):
            raise StudioError(
                "invalid-document", f"{rel!r}: only .json files outside hidden folders are written"
            )
        if path.is_dir():
            raise StudioError("invalid-document", f"{rel!r} is a folder")
        return path

    def scan(self, kind: str) -> Iterator[Path]:
        """JSON files under the root whose ``kind`` is ``kind``, in path order. Reads only the
        head of each file; hidden folders, dependency folders and symlinks are skipped."""
        pattern = re.compile(rb'"kind"\s*:\s*"' + re.escape(kind.encode()) + rb'"')
        found: list[Path] = []
        for folder, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS)
            for name in files:
                if not name.endswith(".json"):
                    continue
                path = Path(folder) / name
                if path.is_symlink():
                    continue
                try:
                    with path.open("rb") as fh:
                        head = fh.read(HEAD_BYTES)
                except OSError:
                    continue
                if pattern.search(head):
                    found.append(path)
        yield from sorted(found)

    @staticmethod
    def write_atomic(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_bytes(data)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    # -- cached loads --------------------------------------------------------------------------

    @staticmethod
    def _stamp(path: Path) -> tuple[str, int, int]:
        st = path.stat()
        return str(path), st.st_mtime_ns, st.st_size

    def image(self, rel: str) -> LoadedImage:
        path = self.existing_file(rel)
        key = self._stamp(path)
        hit = self._images.get(key)
        if hit is not None:
            return hit
        with document_errors(rel):
            array = filters.load_rgb(path)
        array.setflags(write=False)
        return self._images.put(key, LoadedImage(array, filters.content_hash(array)))

    def calibration(self, rel: str) -> BoardCalibration:
        path = self.existing_file(rel)
        key = self._stamp(path)
        hit = self._profiles.get(key)
        if hit is not None:
            return hit
        with document_errors(rel):
            cal = BoardCalibration.load(path)
        return self._profiles.put(key, cal)

    def frame(self, profile: str, frame_id: str) -> FrameCalibration:
        cal = self.calibration(profile)
        if frame_id in cal.frames:
            return cal.frames[frame_id]
        failed = next((f for f in cal.failures if f.frame_id == frame_id), None)
        if failed is not None:
            raise StudioError(
                "calibration-failed",
                f"{frame_id} did not calibrate: {failed.reason}: {failed.detail}",
            )
        raise StudioError("not-found", f"{profile} has no frame {frame_id!r}")

    def frame_image_path(self, fc: FrameCalibration) -> str | None:
        """The frame's PNG path relative to the root, if the profile records one inside it."""
        if fc.path is None:
            return None
        try:
            path = self.resolve(fc.path)
        except StudioError:
            return None
        return self.rel(path) if path.is_file() else None

    def frame_image(self, fc: FrameCalibration) -> LoadedImage:
        """The image a frame was calibrated on, checked against the profile's content hash."""
        rel = self.frame_image_path(fc)
        if rel is None:
            raise StudioError(
                "not-found", f"frame {fc.frame_id!r}: its image is not under the root"
            )
        loaded = self.image(rel)
        if loaded.content_hash != fc.content_hash:
            raise StudioError(
                "calibration-failed",
                f"{rel}: content hash {loaded.content_hash} is not the calibrated frame's",
            )
        return loaded

    def model(self, rel: str | None) -> CellModel:
        if rel is None:
            if self._default_model is None:
                self._default_model = default_model()
            return self._default_model
        path = self.existing_file(rel)
        key = self._stamp(path)
        hit = self._models.get(key)
        if hit is not None:
            return hit
        with document_errors(rel):
            model = CellModel.load(path)
        return self._models.put(key, model)

    # -- configs -------------------------------------------------------------------------------

    @staticmethod
    def grid_config(data: dict[str, Any]) -> GridDetectionConfig:
        cfg: GridDetectionConfig = _config(GridDetectionConfig, data, "grid config")
        return cfg

    @staticmethod
    def calibration_config(data: dict[str, Any]) -> CalibrationConfig:
        cfg: CalibrationConfig = _config(CalibrationConfig, data, "calibration config")
        return cfg

    @staticmethod
    def cell_config(data: dict[str, Any]) -> CellClassifierConfig:
        cfg: CellClassifierConfig = _config(CellClassifierConfig, data, "cells config")
        return cfg

    # -- artifacts -----------------------------------------------------------------------------

    def put_artifact(self, png: bytes) -> str:
        key = hashlib.sha256(png).hexdigest()[:24]
        self._artifacts.put(key, png)
        return key

    def artifact(self, key: str) -> bytes | None:
        return self._artifacts.get(key)


def rgb8(patches: Any) -> filters.RgbArray:
    """Float RGB 0..1 to ``uint8``."""
    return np.asarray(np.clip(np.asarray(patches) * 255.0 + 0.5, 0, 255), dtype=np.uint8)


__all__ = ["LRU", "LoadedImage", "Workspace", "rgb8", "sha256_of"]
