"""Milestone 1: read-only HP Sprocket Select diagnostics."""

import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _read_version():
    project = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if project.is_file():
        with project.open("rb") as file:
            return tomllib.load(file)["project"]["version"]
    try:
        return version("zink-probe")
    except PackageNotFoundError as error:
        raise RuntimeError("Cannot determine the zink-probe version.") from error


__version__ = _read_version()
