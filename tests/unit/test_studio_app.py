"""The studio scaffold: health endpoint, static index and the localhost-only CLI."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from tvw_solver import __version__  # noqa: E402
from tvw_solver.studio import cli  # noqa: E402
from tvw_solver.studio.app import create_app  # noqa: E402


def test_health_ok(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path))
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["root"] == str(tmp_path.resolve())


def test_index_is_served(tmp_path: Path) -> None:
    r = TestClient(create_app(tmp_path)).get("/")
    assert r.status_code == 200
    assert "/api/health" in r.text


def test_cli_defaults_to_localhost() -> None:
    args = cli.build_parser().parse_args([])
    assert cli.HOST == "127.0.0.1"
    assert args.port == 8765
    assert args.root == Path.cwd()


def test_cli_has_no_host_option() -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--host", "0.0.0.0"])
