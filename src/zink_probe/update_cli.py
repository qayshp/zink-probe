"""Explicit update commands for the CLI and platform queue downloads."""

import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from . import updates

PACKAGE = "zink-probe"


def add_arguments(parser):
    operations = parser.add_subparsers(dest="update_command", required=True)
    check = operations.add_parser("check", help="Check the latest stable release")
    download = operations.add_parser("download", help="Save a verified release asset")
    for operation in (check, download):
        operation.add_argument("--target", choices=("cli", "queue"), default="cli")
        operation.add_argument(
            "--installed-version",
            help="Installed native queue release version, if known",
        )
    download.add_argument("directory", type=Path, help="Existing download directory")
    operations.add_parser(
        "install", help="Install the verified CLI wheel into this virtual environment"
    )


def run(args, output):
    output.update(operation=args.update_command, printer_access=False)
    if args.update_command == "install":
        return _install(output)
    if args.target == "cli" and args.installed_version is not None:
        raise ValueError("--installed-version applies only to the queue")
    installed = version(PACKAGE) if args.target == "cli" else args.installed_version
    if args.update_command == "check":
        output.update(updates.check(args.target, installed=installed))
        return 0
    output.update(updates.download(args.target, args.directory, installed=installed))
    return int(output["status"] in {"no_release", "asset_missing"})


def _install(output):
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Activate the zink virtual environment first.")
    if sys.platform == "win32":
        main = sys.modules.get("__main__")
        spec = getattr(main, "__spec__", None)
        if getattr(spec, "name", None) != "zink_probe.unified_cli":
            raise RuntimeError(
                "On Windows, use python -m zink_probe.unified_cli update install "
                "so the zink.exe launcher can be replaced."
            )
    with TemporaryDirectory(prefix="zink-update-") as directory:
        result = updates.download("cli", Path(directory), installed=version(PACKAGE))
        output.update({key: value for key, value in result.items() if key != "path"})
        if result["status"] != "downloaded":
            return int(result["status"] in {"no_release", "asset_missing"})
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "install",
                "--no-index",
                result["path"],
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if process.returncode:
            output["status"] = "install_failed"
            raise RuntimeError(
                process.stderr.strip() or "pip could not install the wheel"
            )
    output["status"] = "installed"
    output["installed_version"] = version(PACKAGE)
    if output["installed_version"] != result["latest_version"]:
        output["status"] = "installation_unverified"
        raise RuntimeError(
            "The installed CLI version did not match the verified wheel."
        )
    return 0
