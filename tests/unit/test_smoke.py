from importlib.metadata import version

import tvw_solver


def test_package_imports() -> None:
    assert tvw_solver.__doc__


def test_version_matches_metadata() -> None:
    assert tvw_solver.__version__ == version("train-valley-world-solver")
