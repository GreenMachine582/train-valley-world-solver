"""Perception: board and object detection on saved or captured frames (docs/architecture.md).

Only grid-lattice detection exists so far (`grid.py`). OpenCV calls are confined to
`filters.py` (and `overlay.py` for drawing); the geometry is pure numpy (`lattice.py`).
"""

from tvw_solver.perception.grid import cell_at, cell_polygon, detect_grid, grid_coordinates
from tvw_solver.perception.models import (
    Alignment,
    GridConfidence,
    GridDetectionConfig,
    GridModel,
    GridNotFound,
    InputImage,
    Provenance,
)

__all__ = [
    "Alignment",
    "GridConfidence",
    "GridDetectionConfig",
    "GridModel",
    "GridNotFound",
    "InputImage",
    "Provenance",
    "cell_at",
    "cell_polygon",
    "detect_grid",
    "grid_coordinates",
]
