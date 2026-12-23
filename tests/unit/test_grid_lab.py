"""The experimental grid-lab pipeline still loads and reads a grid.

Deliberately loose: it is there to be changed, so nothing here pins it to the solver's detector.
"""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import numpy as np
from grid_synth import Scene, grid_frame
from vision_workbench.contracts import Frame

SOURCE = Path(__file__).parents[2] / "pipelines/grid-lab/src/grid_lab/pipeline.py"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("grid_lab_pipeline", SOURCE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses looks its module up here
    spec.loader.exec_module(module)
    return module.pipeline


def test_reads_a_grid_and_shows_every_stage() -> None:
    pipeline = _load()
    shown: list[str] = []
    small = pipeline.config_model(margin_top=8, margin_bottom=8, margin_left=8, margin_right=8)
    session = pipeline.open(small)

    result = session.process_stages(
        Frame("grid", grid_frame(Scene())), lambda name, _: shown.append(name)
    )

    assert result.status == "ok"
    assert result.observations[0].label == "grid"
    assert shown == list(pipeline.stages)


def test_refuses_a_blank_frame() -> None:
    result = _load().open().process(Frame("blank", np.zeros((1080, 1440, 3), np.uint8)))

    assert result.status == "refused"
