"""The studio's FastAPI app (docs/studio-api.md). Needs the ``gui`` extra (ADR-006)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from tvw_solver import __version__
from tvw_solver.studio.models import Health

STATIC_DIR = Path(__file__).parent / "static"


def create_app(root: Path) -> FastAPI:
    """Build the app serving the repository at ``root``.

    Every frame, profile and label path an endpoint accepts is relative to ``root`` and must
    stay inside it (docs/studio-api.md, "Paths").
    """
    root = root.resolve()
    app = FastAPI(title="tvw-studio", version=__version__)
    app.state.root = root

    @app.get("/api/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=__version__, root=str(root))

    # Mounted last so the API routes win.
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
