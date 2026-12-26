"""Milestone 1: read-only HP Sprocket Select diagnostics."""

import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _read_version():
    source = Path(__file__).resolve().parent.parent
    project = source.parent / "pyproject.toml"
    if source.name == "src" and project.is_file():
        with project.open("rb") as file:
            metadata = tomllib.load(file).get("project", {})
        if metadata.get("name") == "zink-probe":
            return metadata["version"]
    try:
        return version("zink-probe")
    except PackageNotFoundError as error:
        raise RuntimeError("Cannot determine the zink-probe version.") from error


__version__ = _read_version()
