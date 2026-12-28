"""Exercise a real virtual-environment upgrade against offline release responses."""

import hashlib
import io
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


def install(path):
    from zink_probe import updates

    payload = path.read_bytes()
    version = path.name.split("-")[1]
    tag = f"v{version}"
    url = f"{updates._RELEASES}/download/{tag}/{path.name}"
    release = {
        "draft": False,
        "prerelease": "rc" in version,
        "tag_name": tag,
        "assets": [
            {
                "name": path.name,
                "state": "uploaded",
                "size": len(payload),
                "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
                "browser_download_url": url,
            }
        ],
    }

    def response(request_url, hosts, *, accept):
        if request_url == updates._LATEST and not release["prerelease"]:
            return io.BytesIO(json.dumps(release).encode())
        if release["prerelease"] and request_url.partition("?")[
            0
        ] == updates._LATEST.removesuffix("/latest"):
            return io.BytesIO(json.dumps([release]).encode())
        if request_url == url:
            return io.BytesIO(payload)
        raise AssertionError(f"Unexpected release URL {request_url}")

    updates._open = response
    sys.argv = ["zink", "update", "install"]
    if release["prerelease"]:
        sys.argv.extend(["--channel", "candidate"])
    runpy.run_module("zink_probe.unified_cli", run_name="__main__", alter_sys=True)


def rehearse(path):
    project = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="zink-update-rehearsal-") as temporary:
        root = Path(temporary)
        earlier = root / "earlier"
        shutil.copytree(project / "src", earlier / "src")
        shutil.copyfile(project / "LICENSE", earlier / "LICENSE")
        metadata = (project / "pyproject.toml").read_text(encoding="utf-8")
        (earlier / "pyproject.toml").write_text(
            re.sub(r'(?m)^version = "[^"]+"$', 'version = "0.0.0"', metadata, count=1),
            encoding="utf-8",
        )
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel"], cwd=earlier, check=True
        )
        (old_wheel,) = (earlier / "dist").glob("*.whl")
        env_dir = root / "env"
        venv.EnvBuilder(with_pip=True).create(env_dir)
        python = env_dir / (
            "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
        )
        subprocess.run(
            [python, "-m", "pip", "install", f"{old_wheel}[images]"], check=True
        )
        # Exercise the same isolated, offline worker setup as both platform
        # helpers. The first environment remains usable for the CLI upgrade.
        replacement = root / "capture worker"
        subprocess.run(
            [
                python,
                "-I",
                project / "native/schedule_queue_updates.py",
                "prepare-worker",
                "--destination",
                replacement,
                "--wheel",
                path,
                "--version",
                path.name.split("-")[1],
            ],
            check=True,
        )
        if not (replacement / ".zink-updates/queue-worker").is_file():
            raise ValueError("Replacement worker isn't reserved for queue use.")
        if (env_dir / ".zink-updates/queue-worker").exists():
            raise ValueError("Preparing a worker modified the old environment.")
        invocation = [python, Path(__file__).resolve(), path, "--install-fixture"]
        result = subprocess.run(invocation, check=True, capture_output=True, text=True)
        report = json.loads(result.stdout)
        if (
            report["status"] != "installed"
            or report["installed_version"] != path.name.split("-")[1]
        ):
            raise ValueError(f"Unexpected upgrade result {report}")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    wheel = Path(sys.argv[1]).resolve()
    (install if sys.argv[2:] == ["--install-fixture"] else rehearse)(wheel)
