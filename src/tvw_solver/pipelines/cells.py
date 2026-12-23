"""The ``tvw-cells`` pipeline: what each board cell looks like (perception/cells.py)."""

from __future__ import annotations

from collections.abc import Collection
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field
from vision_workbench.contracts import (
    CONTRACT_MAJOR,
    Frame,
    Observation,
    Refusal,
    Result,
    Space,
)

from tvw_solver.perception import BoardCalibration, FrameCalibration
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
    calibrates, so (u, v) mean the same cell in all of them (``tvw-detect calibrate
    --no-retry``). ``frame``: each frame is calibrated on its own (``tvw-detect cells``)."""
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

    def process(self, frame: Frame) -> Result:
        board = self._board if self._shared else BoardCalibration()
        # As `tvw-detect cells` does: a frame the board already holds is found by its content.
        digest = content_hash(frame.pixels)
        placed = next((f for f in board.frames.values() if f.content_hash == digest), None)
        if placed is None:
            outcome = board.add_frame(frame.pixels, frame_id=frame.frame_id)
            if not isinstance(outcome, FrameCalibration):
                refusal = Refusal(code=outcome.reason, detail=outcome.detail)
                return Result(frame_id=frame.frame_id, status="refused", refusal=refusal)
            placed = outcome
        found = classify_cells(frame.pixels, placed, self._model, self._cells)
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
        return Result(
            frame_id=frame.frame_id, status="ok", spaces=(space,), observations=observations
        )

    def close(self) -> None:
        pass


pipeline = CellsPipeline()
