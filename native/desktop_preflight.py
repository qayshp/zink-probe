"""Check desktop setup prerequisites before installing zink-probe."""

import argparse
import importlib.util
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def check_python():
    if sys.version_info < (3, 11):
        raise ValueError(
            "Use Python 3.11 or newer. Invoke this script and create the virtual "
            "environment with that interpreter (for example, python3.14 on macOS "
            "or py -3.14 on Windows)."
        )
    if not all(importlib.util.find_spec(name) for name in ("ensurepip", "venv")):
        raise ValueError(
            "This Python cannot create a venv with pip. Install your distribution's "
            "python3-venv package or a full desktop Python."
        )


def check_bridge(path):
    bridge = path.resolve()
    if not bridge.is_file():
        raise ValueError(
            "Extract the matching native archive, then pass its executable."
        )
    if sys.platform == "darwin":
        hint = "Choose the matching Mac architecture and install Homebrew jpeg-turbo, libpng and openssl@3."
    elif sys.platform == "linux":
        hint = "Use the archive for this Linux distribution and architecture. Run ldd on the executable to list missing libraries."
    else:
        hint = "Extract the entire Windows runtime including its DLLs. Use Windows x64 or ARM64 with x64 emulation."
    try:
        version = subprocess.run(
            [str(bridge), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        detail = (getattr(error, "stderr", None) or str(error)).strip()
        raise ValueError(f"Native bridge did not start. {hint}\n{detail}") from error
    if not version.startswith("zink-ipp "):
        raise ValueError("Expected the extracted zink-ipp executable.")
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bridge",
        type=Path,
        help="Check and start the native bridge's version command",
    )
    parser.add_argument(
        "--installed",
        action="store_true",
        help="Check Python and the installed image worker",
    )
    args = parser.parse_args()
    print(f"Python {platform.python_version()} at {sys.executable}")
    print(f"{platform.system()} {platform.machine()}")
    try:
        check_python()
        if args.installed:
            try:
                from PIL import Image  # noqa: F401

                from zink_probe import ipp_worker  # noqa: F401
            except ImportError as error:
                raise ValueError(
                    "Install the zink-probe wheel with the [images] extra in this virtual environment."
                ) from error
            print("Image worker available.")
        if args.bridge:
            print(check_bridge(args.bridge))
            if sys.platform != "win32" and not all(
                shutil.which(name) for name in ("lpadmin", "lpstat")
            ):
                raise ValueError(
                    "Install the platform's CUPS client commands for a Print-dialog capture queue."
                )
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print("Desktop prerequisites passed.")


if __name__ == "__main__":
    main()
