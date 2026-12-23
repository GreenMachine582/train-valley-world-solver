"""The ``tvw-grid`` pipeline: the build-mode grid lattice in one frame (perception/grid.py).

This is ``tvw-detect grid <image>``. Its ``--reference`` pair difference is not offered: a
pipeline is given one frame at a time, with no way to say which other frame is its grid-off pair.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import ClassVar

from pydantic import BaseModel, ConfigDict
from vision_workbench.contracts import (
    CONTRACT_MAJOR,
    Frame,
    Observation,
    Refusal,
    Result,
    Space,
)

from tvw_solver.perception import GridNotFound, detect_grid


class GridData(BaseModel):
    """The measurements behind the detection (``GridConfidence``) and the matched lattice."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    region_uv: tuple[int, int, int, int]
    points: int
    inlier_ratio: float
    rms_px: float
    line_contrast: float
    coverage: float


class GridConfig(BaseModel):
    """``tvw-grid`` has no settings: it runs the solver's default thresholds."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class GridPipeline:
    contract: ClassVar[int] = CONTRACT_MAJOR
    labels: ClassVar[Collection[str]] = ("grid",)
    data_model: ClassVar[type[BaseModel]] = GridData
    config_model: ClassVar[type[BaseModel]] = GridConfig

    def open(self, config: GridConfig | None = None) -> _Session:
        return _Session()


class _Session:
    def process(self, frame: Frame) -> Result:
        grid = detect_grid(frame.pixels)
        if isinstance(grid, GridNotFound):
            refusal = Refusal(code=grid.reason, detail=grid.detail)
            return Result(frame_id=frame.frame_id, status="refused", refusal=refusal)
        seen = Observation(
            key="grid",
            kind="grid",
            label="grid",
            polygon=grid.region,
            data=GridData(
                region_uv=grid.region_uv,
                points=grid.confidence.points,
                inlier_ratio=grid.confidence.inlier_ratio,
                rms_px=grid.confidence.rms_px,
                line_contrast=grid.confidence.line_contrast,
                coverage=grid.confidence.coverage,
            ).model_dump(),
        )
        (a, b, c), (d, e, f), (g, h, i) = grid.homography
        space = Space(name="grid", to_image=((a, b, c), (d, e, f), (g, h, i)))
        return Result(frame_id=frame.frame_id, status="ok", spaces=(space,), observations=(seen,))

    def close(self) -> None:
        pass


pipeline = GridPipeline()
