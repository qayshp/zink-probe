"""Opt-in capture maintenance. Never load installers from a downloaded archive."""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tarfile
import venv
import zipfile
from email.parser import BytesParser
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory

_LIMIT = 256 * 1024 * 1024


def _child(*command, timeout=120):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env={**os.environ, "PIP_CONFIG_FILE": os.devnull},
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "helper failed"
        raise ValueError(detail[-1500:])
    return result.stdout.strip()


def _copy_pillow(destination):
    # Same interpreter/ABI, one image dependency. Never import from the old
    # environment via .pth or copy arbitrary site packages into the worker.
    pillow = distribution("Pillow")
    if not re.fullmatch(r"13\.\d+\.\d+", pillow.version) or not pillow.files:
        raise ValueError("Expected a wheel installation of Pillow 13.x.")
    source = Path(sysconfig.get_path("platlib")).resolve()
    if not source.is_relative_to(Path(sys.prefix).resolve()):
        raise ValueError("The queue needs private image dependencies.")
    for entry in pillow.files:
        if "__pycache__" in entry.parts or entry.suffix == ".pyc":
            continue
        if (
            entry.is_absolute()
            or ".." in entry.parts
            or not entry.parts
            or entry.parts[0].lower()
            not in {"pil", "pillow.libs", f"pillow-{pillow.version}.dist-info"}
        ):
            raise ValueError("Unrecognized Pillow wheel layout.")
        original = Path(entry.locate())
        if original.resolve() != source / entry or not original.is_file():
            raise ValueError("Expected local, regular Pillow files.")
        output = destination / entry
        output.parent.mkdir(parents=True, exist_ok=True)
        with original.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)


def prepare_worker(destination, wheel, version):
    """Build beside the old worker. Caller owns the new directory and rollback."""
    from zink_probe import updates

    updates._version(version)
    if sys.prefix == sys.base_prefix or not sys.flags.isolated:
        raise ValueError("Use the existing worker virtual environment with -I.")
    if wheel.name != f"zink_probe-{version}-py3-none-any.whl" or not wheel.is_file():
        raise ValueError("Expected the matching worker wheel.")
    if not destination.is_absolute() or not wheel.is_absolute():
        raise ValueError("Use absolute worker and wheel paths.")
    with zipfile.ZipFile(wheel) as archive:
        metadata = BytesParser().parsebytes(
            archive.read(f"zink_probe-{version}.dist-info/METADATA")
        )
    if (
        metadata["Version"] != version
        or metadata["Name"] != "zink-probe"
        or "images" not in metadata.get_all("Provides-Extra", [])
        or any("@" in dep for dep in metadata.get_all("Requires-Dist", []))
    ):
        raise ValueError("Unsupported worker metadata. Install this release manually.")
    destination.mkdir(mode=0o700)
    venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(destination)
    python = destination / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = Path(
        _child(
            python, "-I", "-c", "import sysconfig;print(sysconfig.get_path('platlib'))"
        )
    )
    if not site.resolve().is_relative_to(destination.resolve()):
        raise ValueError("The new worker needs its own site packages.")
    _copy_pillow(site)
    pip = (
        python,
        "-I",
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "--require-virtualenv",
        "--no-input",
    )
    # An updated images extra that needs a different Pillow must defer, not
    # silently activate with incompatible dependencies or query a package index.
    _child(*pip, "install", "--no-index", f"{wheel}[images]")
    _child(*pip, "check")
    # Exercise the actual installed encoder and reserve the new environment
    # before it can be referenced by any service.
    actual = _child(
        python,
        "-I",
        "-c",
        """
from io import BytesIO
from importlib.metadata import version
from PIL import Image, ImageCms
from zink_probe import ipp_worker, update_cli
image = Image.new("RGB", (4, 6))
image.save(BytesIO(), "JPEG")
image.save(BytesIO(), "PNG")
update_cli.reserve_queue_environment()
print(version("zink-probe"))
""",
    )
    if actual != version:
        raise ValueError("The prepared worker version differs from this release.")


def _copy_verified(path, result, destination):
    """Take a private snapshot and verify it again before use."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size != result["size"]:
        raise ValueError("Expected a regular staged download of the recorded size.")
    output = destination / path.name
    with path.open("rb") as src, output.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    with output.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != result["sha256"]:
            raise ValueError("Staged download changed before preparation.")
    return output


def _windows_files(archive, destination, name):
    # Extract only the versioned wheel and runtime tree, never PowerShell
    # scripts from the download. Avoid OS-specific archive path semantics.
    budget = _LIMIT
    seen = set()
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            path = info.filename
            if info.is_dir() or not path.startswith(("wheel/", "runtime/")):
                continue
            parts = path.split("/")
            budget -= info.file_size
            if (
                budget < 0
                or len(seen) > 2048
                or path.lower() in seen
                or stat.S_ISLNK(info.external_attr >> 16)
                or (parts[0] == "wheel" and path != f"wheel/{name}")
                or any(
                    not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.+-]*", p)
                    or p.endswith(".")
                    or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", p)
                    for p in parts
                )
            ):
                raise ValueError("Unexpected Windows runtime archive entry.")
            seen.add(path.lower())
            output = destination.joinpath(*parts)
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with bundle.open(info) as src, output.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    wheel = destination / "wheel" / name
    binary = destination / "runtime" / "zink-ipp.exe"
    if not wheel.is_file() or not binary.is_file():
        raise ValueError("Expected a matching Windows wheel and bridge.")
    return binary, wheel


def _posix_binary(archive, destination):
    binary = destination / "zink-ipp"
    with tarfile.open(archive, mode="r|gz") as bundle:
        for member in bundle:
            if member.name != "zink-ipp":
                continue
            if binary.exists() or not member.isfile() or not 0 < member.size <= _LIMIT:
                raise ValueError("Unexpected bridge archive entry.")
            with bundle.extractfile(member) as src, binary.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    if not binary.exists():
        raise ValueError("The bridge is missing from the archive.")
    binary.chmod(0o700)
    return binary


def _prepare_files(result, destination, stage_asset):
    from zink_probe import updates

    archive = _copy_verified(Path(result["path"]), result, destination)
    version = result["latest_version"]
    name = f"zink_probe-{version}-py3-none-any.whl"
    try:
        if sys.platform == "win32":
            return _windows_files(archive, destination, name)
        worker = updates.check("cli", channel=result.get("channel", "stable"))
        if (
            worker["status"] != "available"
            or worker["tag"] != result["tag"]
            or worker["asset_name"] != name
        ):
            raise ValueError(
                "Matching worker unavailable or release changed. Recheck later."
            )
        staged = stage_asset(worker, Path(result["path"]).parent)
        wheel = _copy_verified(Path(staged["path"]), worker, destination)
        return _posix_binary(archive, destination), wheel
    except (tarfile.TarError, zipfile.BadZipFile, EOFError) as exc:
        raise ValueError("Could not read the staged runtime archive.") from exc


def _activate(base, binary, wheel, layout, expected, version):
    if sys.platform == "win32":
        shell = (
            Path(os.environ["SystemRoot"])
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        task = {
            "fill": "ZinkProbe-Select",
            "preserve-edges": "ZinkProbe-Select-PreserveEdges",
        }[layout]
        command = [
            shell,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            base / "Update-SelectBridgeWindow.ps1",
            "-TaskName",
            task,
            "-ExpectedVersion",
            expected,
            "-UpgradeVersion",
            version,
            "-NativeDirectory",
            binary.parent,
            "-Wheel",
            wheel,
        ]
    else:
        command = [
            sys.executable,
            "-I",
            "-B",
            base / "upgrade_posix_capture.py",
            "--layout",
            layout,
            "--expected-version",
            expected,
            "--version",
            version,
            "--binary",
            binary,
            "--wheel",
            wheel,
        ]
    result = _child(*command, timeout=180)
    if result.splitlines()[-1:] not in (["ZINK_UPDATED"], ["ZINK_CURRENT"]):
        raise ValueError(
            "Could not confirm future queue configuration. Inspect the installation."
        )
    return "configured" if result.endswith("ZINK_UPDATED") else "already_configured"


def apply(root, settings, result, stage_asset, save):
    from zink_probe import updates

    versions = settings["capture_versions"]
    version = result["latest_version"]
    outcomes = {}
    with TemporaryDirectory(dir=root) as temp:
        binary, wheel = _prepare_files(result, Path(temp), stage_asset)
        for layout, current in versions.items():
            if updates._version(current) >= updates._version(version):
                outcomes[layout] = "already_configured"
                continue
            try:
                state = _activate(
                    root / "capture-upgrade", binary, wheel, layout, current, version
                )
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                outcomes[layout] = {"deferred": str(exc)}
                continue
            # Each layout owns its own service. A partial success, including a
            # retry after an interruption, must not force reinstalling the first.
            outcomes[layout] = state
            versions[layout] = version
            settings["installed_version"] = min(versions.values(), key=updates._version)
            save(root / "schedule.json", settings)
    return {
        **result,
        "status": "deferred"
        if any(isinstance(r, dict) for r in outcomes.values())
        else "next_launch",
        "capture": outcomes,
    }
