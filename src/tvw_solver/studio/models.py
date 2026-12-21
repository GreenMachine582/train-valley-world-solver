"""Request and response models of the studio API (docs/studio-api.md is the contract).

Plain pydantic models, no perception imports. They mirror the existing file formats:
``tvw-cell-labels`` schema 1 (perception/cell_labels.py), the ``tvw-board-calibration`` profile
(perception/calibration.py), `CellObservation` and the three config dataclasses.

The board map models describe ``tvw-board-map`` schema 1 as specified for the parallel
``perception/board_map.py`` task. They are NOT yet checked against that module: studio-api
reconciles the two when it is built (docs/studio-api.md, "Board map").

All paths are strings relative to the studio root; the API rejects any that escape it.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RepoPath = str  # relative to the studio root, "/" separated, must stay inside the root
Point = tuple[float, float]
Slope = Literal["unknown", "u+", "u-", "v+", "v-"]
Source = Literal["detector", "human", "both"]
ErrorCode = Literal[
    "path-outside-root",  # 400
    "not-found",  # 404
    "invalid-document",  # 422: a file or body fails its schema
    "invalid-config",  # 422: unknown or ill-typed config field
    "calibration-failed",  # 409: the frame did not calibrate
    "conflict",  # 409: the file changed on disk since it was read (`expected_hash` mismatch)
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ApiError(_Model):
    """Body of every 4xx response."""

    code: ErrorCode
    detail: str


# -- health and defaults ---------------------------------------------------------------------


class Health(_Model):
    status: Literal["ok"]
    version: str
    root: str  # absolute path of the served root, for display


class ConfigSet(_Model):
    """The three detector configs as plain dicts, the shape of their ``to_dict()``.

    Unknown keys are refused (``invalid-config``), as the config classes' ``from_dict`` does.
    """

    grid: dict[str, Any] = Field(default_factory=dict)  # GridDetectionConfig
    calibration: dict[str, Any] = Field(default_factory=dict)  # CalibrationConfig
    cells: dict[str, Any] = Field(default_factory=dict)  # CellClassifierConfig


class Defaults(_Model):
    """GET /api/defaults: what the UI needs to build its forms and hotkeys."""

    configs: ConfigSet  # the defaults, every field present
    classes: list[str]  # cells.CLASSES, the detector's classes
    label_classes: list[str]  # cell_labels.LABEL_CLASSES: the classes plus ``other``
    unknown: str  # cells.UNKNOWN
    slopes: list[Slope]


# -- sessions and frames ---------------------------------------------------------------------


class SessionSummary(_Model):
    """A calibration profile found under the root."""

    profile: RepoPath
    reference: str  # the reference frame id
    frame_count: int
    failure_count: int


class SessionFrame(_Model):
    """One calibrated frame of a profile (a `FrameCalibration`, without the evidence)."""

    frame_id: str
    path: RepoPath | None  # the frame's PNG, if the profile records it and it exists
    content_hash: str
    width: int
    height: int
    board_to_screen: list[list[float]]  # 3 x 3, (u, v, 1) -> pixels
    region_board: list[int]  # the profile's `region_board` for the frame
    grid_rms_px: float | None = None
    label_files: list[RepoPath] = Field(default_factory=list)  # label files naming this frame


class Session(_Model):
    profile: RepoPath
    reference: str
    frames: list[SessionFrame]
    failures: list[dict[str, Any]] = Field(default_factory=list)  # CalibrationFailed.to_dict()


class CellPolygon(_Model):
    u: int
    v: int
    polygon: list[Point]  # 4 corners in frame pixels: (u,v), (u+1,v), (u+1,v+1), (u,v+1)


class FrameCells(_Model):
    """GET /api/frames/cells: every board cell the classifier would consider on the frame."""

    profile: RepoPath
    frame_id: str
    cells: list[CellPolygon]


# -- detection -------------------------------------------------------------------------------


class DetectRequest(_Model):
    """POST /api/detect: the cells detector on one calibrated frame."""

    profile: RepoPath
    frame_id: str
    model: RepoPath | None = None  # a cell model file; default: the packaged cell_model.json
    configs: ConfigSet = Field(default_factory=ConfigSet)  # only ``cells`` is used here


class Observation(_Model):
    """A `CellObservation.to_dict()`."""

    u: int
    v: int
    label: str  # a class, or ``unknown``
    best_class: str
    confidence: float
    distance: float
    unknown_reason: Literal["low-confidence", "far-from-classes"] | None = None
    polygon: list[Point]
    features: dict[str, float] = Field(default_factory=dict)  # by feature name


class DetectResponse(_Model):
    profile: RepoPath
    frame_id: str
    observations: list[Observation]
    counts: dict[str, int]  # observations per label
    provenance: dict[str, Any]  # CellProvenance: detector_version, model_id, config, ...


# -- labels (tvw-cell-labels schema 1) ------------------------------------------------------


class LabelCell(_Model):
    u: int
    v: int
    cls: str = Field(alias="class")  # one of label_classes


class LabelDocument(_Model):
    """A ``tvw-cell-labels`` schema 1 file, field for field."""

    kind: Literal["tvw-cell-labels"] = "tvw-cell-labels"
    schema_version: Literal[1] = Field(default=1, alias="schema")
    frame_id: str
    image: RepoPath
    content_hash: str
    calibration: dict[str, str]  # {"profile": RepoPath, "frame_id": str}
    split: Literal["train", "test"]
    labeller: str
    review: str
    date: str
    cells: list[LabelCell]


class LabelFileInfo(_Model):
    path: RepoPath
    frame_id: str
    split: str
    review: str
    cell_count: int


class LabelFileList(_Model):
    """GET /api/labels: the label files under the root."""

    files: list[LabelFileInfo]


class LabelRead(_Model):
    """GET /api/labels/file: one label file."""

    path: RepoPath
    file_hash: str  # sha256 of the bytes on disk, for ``expected_hash``
    document: LabelDocument


class LabelWrite(_Model):
    """PUT /api/labels/file. The server sets ``review`` to ``human-reviewed`` and the date; the
    file then loads with ``cell_labels.load_labels`` and passes ``tvw-detect cells-eval``."""

    path: RepoPath
    document: LabelDocument
    expected_hash: str | None = None  # file_hash from the read; None for a new file


class WriteResult(_Model):
    path: RepoPath
    file_hash: str


# -- board map (tvw-board-map schema 1; reconcile with perception/board_map.py) --------------


class FieldSources(_Model):
    """Where each field of a board cell came from."""

    cls: Source = Field(alias="class")
    slope: Source | None = None
    notes: Source | None = None


class FrameVote(_Model):
    """What one frame said about a cell."""

    frame_id: str
    label: str | None = None  # the human label, if the frame's label file has the cell
    detection: str | None = None  # the detector's label (a class or ``unknown``)
    confidence: float | None = None
    agrees: bool | None = None  # label and detection agree; None if either is missing


class BoardMapCell(_Model):
    u: int
    v: int
    cls: str = Field(alias="class")
    slope: Slope | None = None  # the hill attribute; None means the cell is not a hill
    notes: str = ""
    validated: bool = False
    sources: FieldSources
    frames: list[FrameVote] = Field(default_factory=list)  # per-frame agreement
    conflict: bool = False  # the frames disagree on the class


class BoardMapDocument(_Model):
    kind: Literal["tvw-board-map"] = "tvw-board-map"
    schema_version: Literal[1] = Field(default=1, alias="schema")
    calibration: dict[str, str]  # {"profile": RepoPath}
    source_frames: list[str]  # frame ids merged
    cells: list[BoardMapCell]


class BoardMapRead(_Model):
    """GET /api/board-map?path=..."""

    path: RepoPath
    file_hash: str
    document: BoardMapDocument


class BoardMapBuildRequest(_Model):
    """POST /api/board-map/build: merge a session's label files and detections into a map.
    Nothing is written; PUT the result to save it."""

    profile: RepoPath
    label_files: list[RepoPath]
    model: RepoPath | None = None
    configs: ConfigSet = Field(default_factory=ConfigSet)
    base: RepoPath | None = None  # an existing map whose human fields and validated flags win


class BoardMapWrite(_Model):
    """PUT /api/board-map"""

    path: RepoPath
    document: BoardMapDocument
    expected_hash: str | None = None


class CellView(_Model):
    """GET /api/board-map/cell: one board cell across every frame that shows it."""

    u: int
    v: int
    frames: list[FrameVote]
    crop_urls: dict[str, str]  # frame_id -> GET /api/frames/crop URL


# -- pipeline inspector ---------------------------------------------------------------------


class GridStageRequest(_Model):
    """POST /api/pipeline/grid: grid detection on one frame, stage 1."""

    image: RepoPath
    reference: RepoPath | None = None  # a grid-off frame for pair-diff; else single-frame
    configs: ConfigSet = Field(default_factory=ConfigSet)  # ``grid``


class GridStageResponse(_Model):
    found: bool
    model: dict[str, Any] | None = None  # the grid model as `tvw-detect grid` prints it
    refusal: dict[str, Any] | None = None  # why not, when found is false
    overlay_url: str | None = None  # PNG of the detected lines over the frame


class CalibrateStageRequest(_Model):
    """POST /api/pipeline/calibrate: stage 2, the frames placed in one board frame."""

    frames: list[RepoPath]
    reference: RepoPath | None = None
    configs: ConfigSet = Field(default_factory=ConfigSet)  # ``grid`` and ``calibration``
    retry_failed: bool = True


class CalibrateStageResponse(_Model):
    profile: dict[str, Any]  # the tvw-board-calibration document, with residuals per frame
    placed: list[str]
    failed: list[str]


class CellsStageRequest(_Model):
    """POST /api/pipeline/cells: stage 3, patches, features and per-class scores for a frame."""

    profile: RepoPath
    frame_id: str
    model: RepoPath | None = None
    configs: ConfigSet = Field(default_factory=ConfigSet)  # ``cells``
    cells: list[tuple[int, int]] | None = None  # None: every cell; else only these (u, v)


class CellStage(_Model):
    u: int
    v: int
    patch_url: str | None = None  # PNG of the resampled patch
    features: dict[str, float]
    scores: dict[str, float]  # posterior per class
    distances: dict[str, float]  # squared standardised distance per class
    label: str
    unknown_reason: str | None = None


class CellsStageResponse(_Model):
    features: list[str]  # feature names, in model order
    classes: list[str]
    cells: list[CellStage]


class ConfigExportRequest(_Model):
    configs: ConfigSet


class ConfigExport(_Model):
    """POST /api/pipeline/export-config: the configs validated and completed with defaults.
    ``grid`` loads with ``tvw-detect --config``, ``calibration`` with ``--calibration-config``,
    ``cells`` with ``--cell-config``."""

    grid: dict[str, Any]
    calibration: dict[str, Any]
    cells: dict[str, Any]


# -- evaluation -----------------------------------------------------------------------------


class EvalRequest(_Model):
    """POST /api/eval: what ``tvw-detect cells-eval`` computes, on the same label files."""

    label_files: list[RepoPath]
    split: Literal["train", "test"] | None = "test"  # None: every split
    model: RepoPath | None = None
    configs: ConfigSet = Field(default_factory=ConfigSet)  # ``cells``


class ClassScore(_Model):
    cls: str = Field(alias="class")
    precision: float | None = None  # None when nothing was predicted as the class
    recall: float | None = None  # None when the class has no labels
    support: int  # labelled cells of the class


class Mistake(_Model):
    label_file: RepoPath
    frame_id: str
    u: int
    v: int
    truth: str  # the label
    predicted: str  # the detector's label, or ``unknown``
    confidence: float


class EvalResult(_Model):
    classes: list[str]  # matrix axes: label classes, then ``unknown`` as a predicted column
    per_class: list[ClassScore]
    confusion: list[list[int]]  # [truth][predicted], axes as `classes` and `predicted_labels`
    predicted_labels: list[str]
    unknown_rate: float
    cell_count: int
    per_frame: dict[str, list[ClassScore]]  # by frame id
    mistakes: list[Mistake]  # every cell where truth != predicted; the UI filters by matrix entry
