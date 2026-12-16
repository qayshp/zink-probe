"""Lightweight release check that does not load the full unified CLI."""

import argparse
import json

from . import updates


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--target", choices=updates.TARGETS, default="cli")
    root.add_argument(
        "--installed-version",
        help="Installed native queue or setup release version, if known",
    )
    root.add_argument(
        "--channel",
        choices=updates.CHANNELS,
        default="stable",
        help="Accept prereleases only on the candidate channel",
    )
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    output = {
        "command": "update",
        "operation": "check",
        "printer_access": False,
        "target": args.target,
        "installed_version": args.installed_version,
    }
    try:
        output.update(
            updates.check(
                args.target,
                installed=args.installed_version,
                channel=args.channel,
            )
        )
        code = 0
    except Exception as error:
        output.update(
            status="error",
            error=f"{type(error).__name__}: {str(error) or 'Update check failed'}",
        )
        code = 1
    output["ok"] = code == 0
    print(json.dumps(output, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
