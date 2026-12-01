"""Assemble release-ready assets from already-tested builds of the same commit."""

import argparse
import hashlib
import io
import json
import re
import shutil
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}(?:rc[1-9][0-9]{0,8})?"
NATIVE = {
    "zink-ipp-macos-arm64.tar.gz": "macOS 26 / Apple Silicon",
    "zink-ipp-macos-x64.tar.gz": "macOS 26 / Intel",
    "zink-ipp-linux-arm64.tar.gz": "Ubuntu 24.04 / ARM64",
    "zink-ipp-linux-x64.tar.gz": "Ubuntu 24.04 / x86-64",
    "zink-ipp-debian12-arm64.tar.gz": "Debian 12 / ARM64",
    "zink-ipp-windows-x64.zip": "Windows / x64 runtime",
    "zink-windows-setup-x64.zip": "Windows / x64 setup with matching wheel",
}


def only_file(inputs, filename):
    files = [path for path in inputs.rglob(filename) if path.is_file()]
    if len(files) != 1:
        raise ValueError(f"Expected one tested {filename}, found {len(files)}.")
    return files[0]


def wheel_metadata(archive, version, requires_python):
    with zipfile.ZipFile(archive) as wheel:
        metadata = BytesParser().parsebytes(
            wheel.read(f"zink_probe-{version}.dist-info/METADATA")
        )
    if metadata["Version"] != version or metadata["Requires-Python"] != requires_python:
        raise ValueError("Wheel metadata does not match this commit.")
    return metadata.get_all("Requires-Dist", [])


def stage(inputs, target, commit, portable_run, native_run):
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Use the full Git commit SHA.")
    with (ROOT / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]
    version = project["version"]
    if not re.fullmatch(VERSION, version):
        raise ValueError("Use MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCHrcN.")
    wheel = f"zink_probe-{version}-py3-none-any.whl"
    platforms = {wheel: "macOS, Linux and Windows / Python 3.11+", **NATIVE}
    artifacts = {name: only_file(inputs, name) for name in platforms}
    requirements = wheel_metadata(artifacts[wheel], version, project["requires-python"])
    with zipfile.ZipFile(artifacts["zink-windows-setup-x64.zip"]) as archive:
        embedded = io.BytesIO(archive.read(f"wheel/{wheel}"))
        if set(wheel_metadata(embedded, version, project["requires-python"])) != set(
            requirements
        ):
            raise ValueError(
                "Windows setup bundle uses different wheel dependency metadata."
            )

    target.mkdir(parents=True)
    for name, path in artifacts.items():
        shutil.copyfile(path, target / name)
    helper = f"zink-desktop-setup-v{version}.zip"
    platforms[helper] = "Desktop setup checks and capture queue scripts"
    with zipfile.ZipFile(target / helper, "x", zipfile.ZIP_DEFLATED) as archive:
        for name in (
            "DOWNLOADS.md",
            "FIRST_PRINT.md",
            "MACOS_PRINT_QUEUE.md",
            "LINUX_PRINT_QUEUE.md",
            "POSIX_PRINT_QUEUE.md",
            "WINDOWS_PRINT_QUEUE.md",
            "UNIFIED_CLI.md",
            "WINDOWS_ADAPTER.md",
            "LINUX_ADAPTER.md",
            "LICENSE",
            "native/desktop_preflight.py",
            "native/install_macos_capture.py",
            "native/install_linux_capture.py",
            "native/schedule_queue_updates.py",
            "native/smoke.py",
            "native/cancel_smoke.py",
            "native/validate_linux_capture.py",
        ):
            archive.write(ROOT / name, name)
    assets = []
    for name, platform in platforms.items():
        path = target / name
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        assets.append(
            {
                "name": name,
                "platform": platform,
                "sha256": digest,
                "bytes": path.stat().st_size,
            }
        )
    (target / "SHA256SUMS").write_text(
        "".join(f"{row['sha256']}  {row['name']}\n" for row in assets), encoding="utf-8"
    )
    (target / "desktop-release.json").write_text(
        json.dumps(
            {
                "version": version,
                "tag": f"v{version}",
                "prerelease": "rc" in version,
                "commit": commit,
                "requires_python": project["requires-python"],
                "wheel_dependencies": requirements,
                "builds": {"portable": portable_run, "native": native_run},
                "assets": assets,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--portable-run", type=int, required=True)
    parser.add_argument("--native-run", type=int, required=True)
    args = parser.parse_args()
    stage(args.inputs, args.target, args.commit, args.portable_run, args.native_run)
