"""Perception: board and object detection on saved or captured frames (docs/architecture.md).

Grid-lattice detection (`grid.py`) and board calibration across frames (`calibration.py`).
OpenCV calls are confined to `filters.py` (and `overlay.py` for drawing); the geometry is pure
numpy (`lattice.py`).
"""

from tvw_solver.perception.calibration import (
    BoardCalibration,
    CalibrationConfig,
    CalibrationFailed,
    CanonicalAxesError,
    FrameCalibration,
    LatticeOffset,
    RegistrationEvidence,
    RegistrationFailed,
    ScreenMotion,
    canonicalise,
    is_canonical,
    register,
    screen_motion,
)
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
    "BoardCalibration",
    "CalibrationConfig",
    "CalibrationFailed",
    "CanonicalAxesError",
    "FrameCalibration",
    "GridConfidence",
    "GridDetectionConfig",
    "GridModel",
    "GridNotFound",
    "InputImage",
    "LatticeOffset",
    "Provenance",
    "RegistrationEvidence",
    "RegistrationFailed",
    "ScreenMotion",
    "canonicalise",
    "cell_at",
    "cell_polygon",
    "detect_grid",
    "grid_coordinates",
    "is_canonical",
    "register",
    "screen_motion",
]
