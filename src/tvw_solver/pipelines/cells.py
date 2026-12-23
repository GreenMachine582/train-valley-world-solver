"""The ``tvw-cells`` pipeline: what each board cell looks like (perception/cells.py)."""

from __future__ import annotations

from collections.abc import Collection
from typing import ClassVar, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field
from vision_workbench.contracts import (
    CONTRACT_MAJOR,
    Frame,
    Observation,
    Refusal,
    Result,
    Space,
)

from tvw_solver.perception import BoardCalibration, CalibrationFailed, FrameCalibration
from tvw_solver.perception.cells import (
    CLASSES,
    UNKNOWN,
    CellClassifierConfig,
    UnknownReason,
    classify_cells,
    default_model,
)
from tvw_solver.perception.filters import content_hash


class CellData(BaseModel):
    """What the classifier knows about a cell, whether or not it named it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    u: int
    v: int
    best_class: str
    distance: float
    unknown_reason: UnknownReason | None


class CellsConfig(BaseModel):
    """Settings of the ``tvw-cells`` pipeline. The defaults are the solver's own."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    calibration: Literal["session", "frame"] = "session"
    """``session``: every frame is placed on one board, anchored to the first frame that
    calibrates, so (u, v) mean the same cell in all of them (``tvw-detect calibrate``).
    ``frame``: each frame is calibrated on its own (``tvw-detect cells``)."""
    retry_frames: int = Field(default=64, ge=0)
    """In a ``session``, how many frames that could not be registered are kept to try again at
    the end, as ``tvw-detect calibrate`` does. Each is a copy of the image. Later ones keep their
    first result. 0 is ``--no-retry``."""
    min_confidence: float = Field(default=CellClassifierConfig.min_confidence, ge=0, le=1)
    """Below this, a cell is reported with no label."""
    max_distance: float = Field(default=CellClassifierConfig.max_distance, ge=0)
    """Beyond this distance from every class, a cell is reported with no label."""


class CellsPipeline:
    contract: ClassVar[int] = CONTRACT_MAJOR
    labels: ClassVar[Collection[str]] = CLASSES
    data_model: ClassVar[type[BaseModel]] = CellData
    config_model: ClassVar[type[BaseModel]] = CellsConfig

    def open(self, config: CellsConfig | None = None) -> _Session:
        return _Session(config or CellsConfig())


class _Session:
    def __init__(self, config: CellsConfig) -> None:
        self._shared = config.calibration == "session"
        self._cells = CellClassifierConfig(
            min_confidence=config.min_confidence, max_distance=config.max_distance
        )
        self._model = default_model()
        self._board = BoardCalibration()
        self._retry_frames = config.retry_frames if self._shared else 0
        self._unplaced: dict[str, NDArray[np.uint8]] = {}

    def process(self, frame: Frame) -> Result:
        board = self._board if self._shared else BoardCalibration()
        # As `tvw-detect cells` does: a frame the board already holds is found by its content.
        digest = content_hash(frame.pixels)
        placed = next((f for f in board.frames.values() if f.content_hash == digest), None)
        if placed is None:
            outcome = board.add_frame(frame.pixels, frame_id=frame.frame_id)
            if not isinstance(outcome, FrameCalibration):
                # Only a registration can come out differently once more frames are placed.
                if (
                    outcome.reason == "registration-failed"
                    and len(self._unplaced) < self._retry_frames
                ):
                    self._unplaced[frame.frame_id] = frame.pixels.copy()
                return _refused(frame.frame_id, outcome)
            placed = outcome
        return self._read(frame.frame_id, frame.pixels, placed)

    def finish(self) -> list[Result]:
        """Try the frames that could not be registered again, now that later ones are placed."""
        placed = {f.frame_id: f for f in self._board.retry_failed(self._unplaced)}
        revised = [
            self._read(frame_id, self._unplaced[frame_id], fc) for frame_id, fc in placed.items()
        ]
        # A frame that failed again may now say more about why.
        revised += [
            _refused(f.frame_id, f) for f in self._board.failures if f.frame_id in self._unplaced
        ]
        self._unplaced.clear()
        return revised

    def _read(self, frame_id: str, pixels: NDArray[np.uint8], placed: FrameCalibration) -> Result:
        found = classify_cells(pixels, placed, self._model, self._cells)
        observations = tuple(
            Observation(
                key=f"cell {o.u},{o.v}",
                kind="cell",
                label=None if o.label == UNKNOWN else o.label,
                score=o.confidence,
                polygon=o.polygon,
                data=CellData(
                    u=o.u,
                    v=o.v,
                    best_class=o.best_class,
                    distance=o.distance,
                    unknown_reason=o.unknown_reason,
                ).model_dump(),
            )
            for o in found.observations
        )
        (a, b, c), (d, e, f), (g, h, i) = placed.board_to_screen_matrix.tolist()
        space = Space(name="board", to_image=((a, b, c), (d, e, f), (g, h, i)))
        return Result(frame_id=frame_id, status="ok", spaces=(space,), observations=observations)

    def close(self) -> None:
        self._unplaced.clear()


def _refused(frame_id: str, failure: CalibrationFailed) -> Result:
    refusal = Refusal(code=failure.reason, detail=failure.detail)
    return Result(frame_id=frame_id, status="refused", refusal=refusal)


pipeline = CellsPipeline()
