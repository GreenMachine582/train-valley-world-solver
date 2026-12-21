"""The studio's FastAPI app (docs/studio-api.md). Needs the ``gui`` extra (ADR-006)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from tvw_solver import __version__
from tvw_solver.studio import routes_board, routes_data, routes_pipeline
from tvw_solver.studio.errors import install_error_handlers
from tvw_solver.studio.workspace import Workspace

STATIC_DIR = Path(__file__).parent / "static"


def create_app(root: Path) -> FastAPI:
    """Build the app serving the repository at ``root``.

    Every frame, profile and label path an endpoint accepts is relative to ``root`` and must
    stay inside it (docs/studio-api.md, "Paths"). Loaded frames, profiles and models are cached
    per app.
    """
    ws = Workspace(root)
    app = FastAPI(title="tvw-studio", version=__version__)
    app.state.root = ws.root
    app.state.workspace = ws
    install_error_handlers(app)
    app.include_router(routes_data.build_router(ws))
    app.include_router(routes_board.build_router(ws))
    app.include_router(routes_pipeline.build_router(ws))
    # Mounted last so the API routes win.
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
