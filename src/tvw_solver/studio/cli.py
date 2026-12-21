"""``tvw-studio``: serve the perception studio on localhost.

    tvw-studio [--root DIR] [--port 8765]

Binds 127.0.0.1 only; there is no option to change the host. Needs the ``gui`` extra:
``uv pip install -e ".[gui]"``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tvw-studio", description="Serve the perception studio on 127.0.0.1."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="repository root that frame, profile and label paths are relative to (default: cwd)",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port (default: 8765)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        import uvicorn

        from tvw_solver.studio.app import create_app
    except ImportError:
        print(
            'tvw-studio needs the gui extra: uv pip install -e ".[gui]"',
            file=sys.stderr,
        )
        return 1
    root: Path = args.root
    if not root.is_dir():
        print(f"--root {root} is not a folder", file=sys.stderr)
        return 1
    uvicorn.run(create_app(root), host=HOST, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
