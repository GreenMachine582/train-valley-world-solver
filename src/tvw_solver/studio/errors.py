"""The studio's error type and its mapping to the contract's ``ApiError`` body."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from tvw_solver.studio.models import ApiError, ErrorCode

STATUS: dict[str, int] = {
    "path-outside-root": 400,
    "not-found": 404,
    "calibration-failed": 409,
    "conflict": 409,
    "invalid-document": 422,
    "invalid-config": 422,
}


class StudioError(Exception):
    """An error the API reports as ``{"code": ..., "detail": ...}``."""

    def __init__(self, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code: ErrorCode = code
        self.detail = detail

    @property
    def status(self) -> int:
        return STATUS[self.code]

    def body(self) -> dict[str, Any]:
        return ApiError(code=self.code, detail=self.detail).model_dump()


@contextmanager
def document_errors(what: str = "") -> Iterator[None]:
    """Report a missing file as 404 and a malformed one (``ValueError``) as 422."""
    try:
        yield
    except StudioError:
        raise
    except FileNotFoundError as exc:
        raise StudioError("not-found", str(exc)) from exc
    except (ValueError, KeyError, TypeError) as exc:
        prefix = f"{what}: " if what else ""
        detail = str(exc) if not isinstance(exc, json.JSONDecodeError) else f"not JSON: {exc}"
        raise StudioError("invalid-document", prefix + detail) from exc


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StudioError)
    async def _studio_error(_: Request, exc: StudioError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.body())
