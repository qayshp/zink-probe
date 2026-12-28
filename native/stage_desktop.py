"""Assemble release-ready assets from already-tested builds of the same commit."""

import argparse
import hashlib
import io
import json
import re
import shutil
import tarfile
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


def verify_sources(archive, sources):
    for name, source in sources.items():
        if archive.read(name).replace(b"\r\n", b"\n") != source.read_bytes().replace(
            b"\r\n", b"\n"
        ):
            raise ValueError(f"Source mismatch in release archive for {name}.")


def wheel_metadata(archive, version, requires_python):
    with zipfile.ZipFile(archive) as wheel:
        src = ROOT / "src"
        sources = {
            p.relative_to(src).as_posix(): p for p in (src / "zink_probe").rglob("*.py")
        }
        if {n for n in wheel.namelist() if n.endswith(".py")} != sources.keys():
            raise ValueError("Wheel module list differs from source.")
        verify_sources(wheel, sources)
        metadata = BytesParser().parsebytes(
            wheel.read(f"zink_probe-{version}.dist-info/METADATA")
        )
    if metadata["Version"] != version or metadata["Requires-Python"] != requires_python:
        raise ValueError("Wheel metadata does not match this commit.")
    return metadata.get_all("Requires-Dist", [])


def project_info():
    with (ROOT / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]
    version = project["version"]
    if not re.fullmatch(VERSION, version):
        raise ValueError("Use MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCHrcN.")
    return project


def files_for(version):
    wheel = f"zink_probe-{version}-py3-none-any.whl"
    helper = f"zink-desktop-setup-v{version}.zip"
    platforms = {
        wheel: "macOS, Linux and Windows / Python 3.11+",
        **NATIVE,
        helper: "Desktop setup checks and capture queue scripts",
    }
    return wheel, helper, platforms


def stage(inputs, target, commit, portable_run, native_run):
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Use the full Git commit SHA.")
    project = project_info()
    version = project["version"]
    _, helper, platforms = files_for(version)
    artifacts = {name: only_file(inputs, name) for name in platforms if name != helper}
    target.mkdir(parents=True)
    for name, path in artifacts.items():
        shutil.copyfile(path, target / name)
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
            "native/queue_upgrade.py",
            "native/upgrade_posix_capture.py",
            "native/smoke.py",
            "native/cancel_smoke.py",
            "native/validate_linux_capture.py",
        ):
            archive.writestr(
                zipfile.ZipInfo(name), (ROOT / name).read_bytes(), zipfile.ZIP_DEFLATED
            )
    manifest = describe(target, commit, portable_run, native_run)
    (target / "SHA256SUMS").write_text(checksums(manifest), encoding="utf-8")
    (target / "desktop-release.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    verify(target, commit)


def describe(target, commit, portable_run, native_run):
    project = project_info()
    version = project["version"]
    wheel, _, platforms = files_for(version)
    requirements = wheel_metadata(target / wheel, version, project["requires-python"])
    if not all(type(i) is int and i > 0 for i in (portable_run, native_run)):
        raise ValueError("Expected positive workflow run IDs.")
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
    return {
        "version": version,
        "tag": f"v{version}",
        "prerelease": "rc" in version,
        "commit": commit,
        "requires_python": project["requires-python"],
        "wheel_dependencies": requirements,
        "builds": {"portable": portable_run, "native": native_run},
        "assets": assets,
    }


def checksums(manifest):
    return "".join(f"{row['sha256']}  {row['name']}\n" for row in manifest["assets"])


def verify(target, commit):
    """Recompute the manifest from the checkout and the exact staged files."""
    manifest = json.loads((target / "desktop-release.json").read_text(encoding="utf-8"))
    expected = describe(
        target, commit, manifest["builds"]["portable"], manifest["builds"]["native"]
    )
    if manifest != expected or (target / "SHA256SUMS").read_text(
        encoding="utf-8"
    ) != checksums(expected):
        raise ValueError(
            "Staged manifest or checksums do not match the source and files."
        )
    names = {item["name"] for item in expected["assets"]} | {
        "SHA256SUMS",
        "desktop-release.json",
    }
    if {p.name for p in target.iterdir()} != names or any(
        not p.is_file() or p.is_symlink() or not p.stat().st_size
        for p in target.iterdir()
    ):
        raise ValueError("Unexpected or empty staged file.")
    for name in NATIVE:
        if not name.endswith(".tar.gz"):
            continue
        with tarfile.open(target / name, "r:gz") as archive:
            binary = archive.getmember("zink-ipp")
            info = json.load(archive.extractfile("build-info.json"))
            platform = "Darwin" if "macos" in name else "Linux"
            arch = (
                "x86_64"
                if "x64" in name
                else "arm64"
                if platform == "Darwin"
                else "aarch64"
            )
            if not (
                binary.isfile()
                and binary.mode & 0o111
                and info["platform"] == platform
                and info["architecture"] == arch
                and hashlib.file_digest(
                    archive.extractfile(binary), "sha256"
                ).hexdigest()
                == info["binary_sha256"]
            ):
                raise ValueError(
                    f"Incorrect bridge, permissions or build information in {name}."
                )
    with (
        zipfile.ZipFile(target / "zink-ipp-windows-x64.zip") as runtime,
        zipfile.ZipFile(target / "zink-windows-setup-x64.zip") as setup,
    ):
        wheel, _, _ = files_for(expected["version"])
        embedded = io.BytesIO(setup.read(f"wheel/{wheel}"))
        if set(
            wheel_metadata(embedded, expected["version"], expected["requires_python"])
        ) != set(expected["wheel_dependencies"]):
            raise ValueError(
                "Windows setup bundle uses different wheel dependency metadata."
            )
        verify_sources(
            setup,
            {
                name: ROOT / "native" / name
                for name in (
                    "Install-SelectQueue.ps1",
                    "Remove-SelectQueue.ps1",
                    "Install-SelectTray.ps1",
                    "Update-SelectBridgeWindow.ps1",
                    "Validate-CaptureQueue.ps1",
                    "Windows-QueueCommon.ps1",
                    "schedule_queue_updates.py",
                    "queue_upgrade.py",
                )
            },
        )
        files = {name for name in runtime.namelist() if not name.endswith("/")}
        if not {"zink-ipp.exe", "zink-tray.exe", "SHA256.json"} <= files or any(
            setup.read("runtime/" + name) != runtime.read(name) for name in files
        ):
            raise ValueError("Windows setup contains a mismatched runtime.")
    return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--portable-run", type=int, required=True)
    parser.add_argument("--native-run", type=int, required=True)
    args = parser.parse_args()
    stage(args.inputs, args.target, args.commit, args.portable_run, args.native_run)
