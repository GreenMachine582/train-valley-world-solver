"""Request and response models of the studio API (docs/studio-api.md is the contract).

Plain pydantic models, no perception imports. They mirror the existing file formats:
``tvw-cell-labels`` schema 2 (perception/cell_labels.py), the ``tvw-board-calibration`` profile
(perception/calibration.py), `CellObservation` and the three config dataclasses.

The board map models follow ``tvw-board-map`` schema 3 as ``perception/board_map.py`` writes it
(that module is the source of truth for the file format). Its geometry (vertices, corners,
nudges) is overlay geometry only, not a game rule (perception/cell_geometry.py).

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
    terrains: list[str]  # cell_labels.TERRAINS
    flags: list[str]  # cell_labels.FLAGS
    label_classes: list[str]  # the cells-1 appearance view of a label (the schema 1 classes plus
    # ``hill`` and ``other``), which the v1 label UI still paints with
    map_classes: list[str]  # the same view for the board map: adds ``unknown`` for a blank cell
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


class CornerPoint(_Model):
    """One drawn corner of a cell (perception/cell_geometry.py). Overlay geometry only, not a
    game rule: ``point`` is where the game's grid line crossing is drawn, never a level."""

    point: tuple[float, float, float]  # the 3-D board point (u + du, v + dv, h) projected
    linked: bool  # true: the shared vertex's value; false: this cell's own point
    known: bool  # false: an unknown vertex, interpolated or flat
    nudge: Point = (0.0, 0.0)  # this frame's screen offset, already in ``polygon``


class CellPolygon(_Model):
    u: int
    v: int
    polygon: list[Point]  # 4 corners in frame pixels: (u,v), (u+1,v), (u+1,v+1), (u,v+1)
    geometry_known: bool = False  # every corner is a known (measured or human) point
    corners: list[CornerPoint] | None = None  # the 4 corners behind ``polygon``


class FrameCamera(_Model):
    """How the frame draws a board point (u, v, h): ``projection`` (3 x 4) maps (u, v, h, 1)
    to homogeneous pixels. Its columns 0, 1, 3 are ``ground_homography``, the profile's
    homography refitted on the frame's flat crossings (``refit_points`` of them; 0: not
    refitted). ``focal_px`` and ``elevation_deg`` are null when no pinhole camera fits (heights
    are then not drawn)."""

    projection: list[list[float]]
    ground_homography: list[list[float]]
    refit_points: int = 0
    refit_shift_px: float = 0.0
    focal_px: float | None = None
    elevation_deg: float | None = None
    principal_point: Point | None = None


GeometryKind = Literal["flat", "frame", "board-map"]


class FrameCells(_Model):
    """GET /api/frames/cells: every board cell the classifier would consider on the frame, each
    drawn with its own 4 corners. ``geometry`` says where the corners came from: ``board-map``
    (the map's vertex table, unlinked corners and nudges, with this frame's own clear readings
    where the table has no vertex), ``frame`` (this frame's readings alone) or ``flat`` (the
    frame image is not available: the profile's homography)."""

    profile: RepoPath
    frame_id: str
    cells: list[CellPolygon]
    geometry: GeometryKind = "flat"
    board_map: RepoPath | None = None
    camera: FrameCamera | None = None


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


# -- labels (tvw-cell-labels schema 2) ------------------------------------------------------


class LabelCell(_Model):
    u: int
    v: int
    terrain: str  # one of Defaults.terrains
    slope: Slope | None = None  # only for terrain ``hill``: the board direction it rises towards
    flags: list[str] = Field(default_factory=list)  # a subset of Defaults.flags
    ignore: bool = False  # hidden by a building or an icon


class LabelDocument(_Model):
    """A ``tvw-cell-labels`` schema 2 file, field for field. Schema 1 files are read through the
    mapping and returned as schema 2; writes are schema 2 only."""

    kind: Literal["tvw-cell-labels"] = "tvw-cell-labels"
    schema_version: Literal[2] = Field(default=2, alias="schema")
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
    """PUT /api/labels/file. The server sets ``review`` to ``human-reviewed``, ``date`` to today
    and ``labeller`` to ``human (tvw-studio)`` unless the client changed it from the file's
    current value; the file then loads with ``cell_labels.load_labels`` and passes
    ``tvw-detect cells-eval``."""

    path: RepoPath
    document: LabelDocument
    expected_hash: str | None = None  # file_hash from the read; None for a new file


class WriteResult(_Model):
    path: RepoPath
    file_hash: str


# -- board map (tvw-board-map schema 3, perception/board_map.py) ------------------------------

ConflictKind = Literal["labels", "detector", "label-detector"]


class LabelTile(_Model):
    """A label as the board map keeps it: terrain, flags and ignore (no slope)."""

    terrain: str
    flags: list[str] = Field(default_factory=list)
    ignore: bool = False


class FrameEvidence(_Model):
    """What one source frame says about one cell (`board_map.FrameEvidence`)."""

    frame_id: str
    label: LabelTile | None = None  # the frame's label file entry for the cell, null if
    # unlabelled
    detector: str | None = None  # the detector's cells-1 label (a class or ``unknown``), null if
    # not run
    confidence: float | None = None  # with ``detector``: both set or both null


class HillAttribute(_Model):
    """User-reported, unverified (docs/cell-classes.md). ``u+``, ``u-``, ``v+``, ``v-`` is the
    board direction the hill rises towards (confirmed by the owner)."""

    slope: Slope = "unknown"


class CellSources(_Model):
    """Where each field of a cell came from: the three axes always, ``hill`` with a hill
    attribute."""

    terrain: Source
    flags: Source
    ignore: Source
    hill: Source | None = None


GeometrySource = Literal["detector", "human"]


class GeometryCorner(_Model):
    """A cell corner of the overlay geometry. Linked: the vertex table's value (``du``, ``dv``,
    ``h``, ``source`` null). Unlinked: this cell's own point."""

    linked: bool = True
    du: float | None = None
    dv: float | None = None
    h: float | None = None
    source: GeometrySource | None = None


class GeometryVertex(_Model):
    """A shared vertex of the overlay geometry: board point (u + du, v + dv) at height ``h``
    (cell lengths, towards the camera). Where the game draws its grid, not a level."""

    u: int
    v: int
    du: float = 0.0
    dv: float = 0.0
    h: float = 0.0
    source: GeometrySource = "detector"
    known: bool = True


class GeometryNudge(_Model):
    """A per-frame screen offset (pixels): vertex (u, v) when ``corner`` is null, else that
    unlinked corner of cell (u, v)."""

    frame_id: str
    u: int
    v: int
    corner: int | None = None
    dx: float
    dy: float


class GeometryDetectorRef(_Model):
    version: str
    config: dict[str, Any]  # cell_geometry.GeometryConfig


class BoardMapCell(_Model):
    u: int
    v: int
    terrain: str
    flags: list[str] = Field(default_factory=list)
    ignore: bool = False
    hill: HillAttribute | None = None  # present exactly when the terrain is ``hill``
    source: CellSources
    notes: str = ""
    validated: bool = False
    evidence: list[FrameEvidence] = Field(default_factory=list)  # one per frame that shows the cell
    corners: list[GeometryCorner] | None = None  # null: every corner linked


class SourceFrame(_Model):
    """A profile frame the map was built from."""

    frame_id: str
    image: RepoPath | None = None
    content_hash: str
    labels: RepoPath | None = None  # its label file, if any
    detected: bool = False  # the detector was run on it


class DetectorRef(_Model):
    detector_version: str
    model_id: str
    config: dict[str, Any]  # the CellClassifierConfig the map was detected with


class BoardMapDocument(_Model):
    """A ``tvw-board-map`` schema 3 file, field for field. A cell's ``hill`` is null (the file
    omits it) unless its terrain is ``hill``; its ``corners`` null unless a corner is unlinked.
    Schema 1 and 2 maps are read through the mapping and returned as schema 3 (no geometry);
    writes are schema 3 only. ``vertices``, ``nudges`` and cell ``corners`` are overlay
    geometry, not a game rule (perception/cell_geometry.py)."""

    kind: Literal["tvw-board-map"] = "tvw-board-map"
    schema_version: Literal[3] = Field(default=3, alias="schema")
    solver_version: str
    profile: RepoPath  # the calibration profile the (u, v) are in
    detector: DetectorRef | None = None  # null when no frame was run through the classifier
    frames: list[SourceFrame]
    geometry_detector: GeometryDetectorRef | None = None  # null when no frame was measured
    vertices: list[GeometryVertex] = Field(default_factory=list)
    nudges: list[GeometryNudge] = Field(default_factory=list)
    cells: list[BoardMapCell]


class CellConflicts(_Model):
    """A cell whose frames disagree (`board_map.CellRecord.conflicts`). ``labels``: the frames'
    labels differ. ``detector``: the detector's known labels differ between frames.
    ``label-detector``: a known detector label is not a label's tile."""

    u: int
    v: int
    kinds: list[ConflictKind]


class BoardMapView(_Model):
    """A map with what the studio derives from it: `merge_summary` and `conflicting_cells`."""

    document: BoardMapDocument
    summary: dict[str, Any]  # board_map.merge_summary
    conflicts: list[CellConflicts]  # in (u, v) order


class BoardMapRead(BoardMapView):
    """GET /api/board-map?path=..."""

    path: RepoPath
    file_hash: str


class BoardMapBuildRequest(_Model):
    """POST /api/board-map/build: merge a session's label files and detections into a map.
    Nothing is written; PUT the result to save it."""

    profile: RepoPath
    label_files: list[RepoPath] = Field(default_factory=list)
    detect: bool = True  # run the cell classifier on the source frames
    frame_ids: list[str] | None = None  # source frames; None: every profile frame (labelled
    # frames when ``detect`` is false)
    model: RepoPath | None = None
    configs: ConfigSet = Field(default_factory=ConfigSet)  # ``cells``
    base: RepoPath | None = None  # an existing map whose human work and validated cells are kept


class CellEdit(_Model):
    """One person's edit of one cell (`BoardMap.edit`); omitted fields are left as they are."""

    u: int
    v: int
    terrain: str | None = None
    flags: list[str] | None = None
    ignore: bool | None = None
    slope: Slope | None = None  # needs the cell to be a hill
    notes: str | None = None
    validated: bool | None = None


class BoardMapEditRequest(_Model):
    """POST /api/board-map/edit: apply edits to a map and return it. Nothing is written."""

    document: BoardMapDocument
    edits: list[CellEdit]


class BoardMapWrite(_Model):
    """PUT /api/board-map"""

    path: RepoPath
    document: BoardMapDocument
    expected_hash: str | None = None


GeometryOp = Literal[
    "move-vertex", "move-corner", "unlink", "relink", "raise", "nudge", "forget-vertex"
]


class GeometryEdit(_Model):
    """One person's geometry edit (`cell_geometry.GeometryEdit`). Values are absolute, not
    deltas, except ``dh`` of ``raise``.

    - ``move-vertex`` (u, v; any of du, dv, h): sets the shared vertex, so every cell that
      touches it with a linked corner moves.
    - ``move-corner`` (u, v, corner; any of du, dv, h): unlinks that corner of cell (u, v) if
      linked and sets its own point; no other cell moves.
    - ``unlink`` / ``relink`` (u, v, corner): unlinks the corner where it is drawn / links it
      back to the shared vertex.
    - ``raise`` (cells, dh): moves every corner of the cells by ``dh`` (each shared vertex once).
    - ``nudge`` (frame_id, u, v, corner or null, dx, dy): sets one frame's screen offset of a
      vertex (corner null) or of an unlinked corner; (0, 0) removes it.
    - ``forget-vertex`` (u, v): removes the vertex from the table (unknown again).
    """

    op: GeometryOp
    u: int | None = None
    v: int | None = None
    corner: int | None = None
    du: float | None = None
    dv: float | None = None
    h: float | None = None
    cells: list[tuple[int, int]] = Field(default_factory=list)
    dh: float | None = None
    frame_id: str | None = None
    dx: float | None = None
    dy: float | None = None


class GeometryEditRequest(_Model):
    """POST /api/board-map/geometry: apply geometry edits to a map and return it, with the cells
    of ``frame_id`` (a frame of the map's profile) drawn from the result. Nothing is written."""

    document: BoardMapDocument
    edits: list[GeometryEdit]
    frame_id: str | None = None


class GeometryEditResponse(BoardMapView):
    frame: FrameCells | None = None  # the cells of the requested frame, from the edited map


class CellFrame(FrameEvidence):
    """One frame's view of a cell."""

    agrees: bool | None = None  # label and detector agree; null if either is missing


class CropPolygon(_Model):
    """The cell as drawn on its crop: ``polygon`` in crop pixels of a ``width`` x ``height``
    crop (GET /api/frames/crop with the same parameters)."""

    width: int
    height: int
    polygon: list[Point]
    geometry_known: bool = False


class CellView(_Model):
    """GET /api/board-map/cell: one board cell across every frame that shows it."""

    u: int
    v: int
    frames: list[CellFrame]
    conflicts: list[ConflictKind]
    crop_urls: dict[str, str]  # frame_id -> GET /api/frames/crop URL
    crop_polygons: dict[str, CropPolygon] = Field(default_factory=dict)  # frame_id -> the cell
    # on that crop, from the served geometry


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


class AxisScore(_Model):
    """One tile axis (``terrain:ground``, ``flag:locked``, ``ignore``, ...) scored one against
    the rest (`cell_labels.AxisEvaluation`). Precision and recall are null for an axis the
    detector has no class for (hill, cliff, water) or that nothing was predicted or labelled
    on."""

    axis: str
    support: int  # labelled cells positive on the axis
    predicted: int  # cells the detector claims the axis for
    tp: int
    precision: float | None = None
    recall: float | None = None


class EvalResult(_Model):
    classes: list[str]  # the truth axis of ``confusion``: every label class, ``other`` last
    per_class: list[ClassScore]
    predicted_labels: list[str]  # the predicted axis: the detector classes, then ``unknown``
    confusion: list[list[int]]  # confusion[i][j]: cells labelled classes[i], predicted as
    # predicted_labels[j]
    unknown_rate: float
    cell_count: int
    per_frame: dict[str, list[ClassScore]]  # by frame id
    axes: list[AxisScore]  # the same cells on the tile axes: terrain, flags, ignore
    per_frame_axes: dict[str, list[AxisScore]]  # by frame id
    mistakes: list[Mistake]  # every cell where truth != predicted; the UI filters by matrix entry
