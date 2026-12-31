"""Retrieve the reviewed RC2 release and RC3 Actions packages, never build from source."""

import hashlib
import json
import os
import platform
import subprocess
import tarfile
import zipfile
from pathlib import Path

REPO = "qayshp/zink-probe"
STAGE_ID = 18197743040
ARCHIVE_HASH = "a4e359d297f675775ff2f6c2c20a2be2a218d18f9136c4c23a4f6ff5e69048ae"
MANIFESTS = {
    "0.1.0rc2": "da13cd01d5c5e2d441fe4dc999cef2769527e6f55d3ecd0e11734900a6649f13",
    "0.1.0rc3": "3220ed5c471b2e4b6c9d9c2fdf95e06e3c45418966f5558405f07453939097a6",
}


def verify(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected SHA-256 for {path.name}")


def unpack(root, version):
    manifest = root / "desktop-release.json"
    verify(manifest, MANIFESTS[version])
    info = json.loads(manifest.read_bytes())
    if info["version"] != version or len(info["assets"]) != 9:
        raise ValueError("Unexpected desktop release")
    for item in info["assets"]:
        verify(root / item["name"], item["sha256"])
    print(f"Verified {version} at {info['commit']} with nine packages")
    if platform.system() == "Windows":
        with zipfile.ZipFile(root / "zink-windows-setup-x64.zip") as bundle:
            bundle.extractall(root / "windows")
    else:
        arch = {"x86_64": "x64", "aarch64": "arm64"}[platform.machine()]
        with zipfile.ZipFile(root / f"zink-desktop-setup-v{version}.zip") as bundle:
            bundle.extractall(root / "setup")
        with tarfile.open(root / f"zink-ipp-linux-{arch}.tar.gz") as bundle:
            bundle.extract("zink-ipp", root / "bridge", filter="data")


def main():
    trial = Path(os.environ["ZINK_TRIAL"])
    trial.mkdir(mode=0o700)
    old = trial / "old"
    old.mkdir()
    subprocess.run(
        ["gh", "release", "download", "v0.1.0rc2", "--repo", REPO, "-D", old],
        check=True,
    )
    unpack(old, "0.1.0rc2")
    archive = trial / "rc3.zip"
    with archive.open("xb") as out:
        subprocess.run(
            ["gh", "api", f"repos/{REPO}/actions/artifacts/{STAGE_ID}/zip"],
            stdout=out,
            check=True,
        )
    verify(archive, ARCHIVE_HASH)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(trial / "new")
    unpack(trial / "new", "0.1.0rc3")


if __name__ == "__main__":
    main()
