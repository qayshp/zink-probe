"""Check and download verified zink-probe release assets without installing them."""

import hashlib
import json
import os
import platform
import re
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

_REPOSITORY = "qayshp/zink-probe"
_LATEST = f"https://api.github.com/repos/{_REPOSITORY}/releases/latest"
_CANDIDATES = f"https://api.github.com/repos/{_REPOSITORY}/releases?per_page=20"
_RELEASES = f"https://github.com/{_REPOSITORY}/releases"
_API_HOSTS = frozenset({"api.github.com"})
_ASSET_HOSTS = frozenset(
    {
        "github.com",
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    }
)
_VERSION_PATTERN = r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})"
_RELEASE_VERSION_PATTERN = _VERSION_PATTERN + r"(?:rc([1-9][0-9]{0,8}))?"
CHANNELS = ("stable", "candidate")
TARGETS = ("cli", "queue", "windows-setup")
_METADATA_LIMIT = 1024 * 1024
_ASSET_LIMIT = 256 * 1024 * 1024
_CHUNK_SIZE = 64 * 1024
_SOCKET_TIMEOUT = 15
_NOT_FOUND = object()


class UpdateError(ValueError):
    """A release or download could not be verified."""


def _version(value, *, stable=False):
    pattern = _VERSION_PATTERN if stable else _RELEASE_VERSION_PATTERN
    match = re.fullmatch(pattern, value)
    if not match:
        raise UpdateError(
            "Expected a stable version in MAJOR.MINOR.PATCH form"
            if stable
            else "Expected a version in MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCHrcN form"
        )
    number = tuple(map(int, match.groups()[:3]))
    candidate = None if stable else match[4]
    return number + (candidate is None, int(candidate or 0))


def _queue_asset():
    system = platform.system()
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64"):
        arch = "arm64"
    elif machine in ("amd64", "x86_64"):
        arch = "x64"
    else:
        raise UpdateError("No native queue builds are available for this architecture")
    if system == "Windows":
        return "zink-ipp-windows-x64.zip"
    if system == "Linux" and arch == "arm64":
        try:
            release = platform.freedesktop_os_release()
        except OSError:
            release = {}
        if release.get("VERSION_ID") == "12" and (
            release.get("ID") == "debian"
            or "debian" in release.get("ID_LIKE", "").split()
        ):
            return "zink-ipp-debian12-arm64.tar.gz"
    if system in ("Darwin", "Linux"):
        os_name = "macos" if system == "Darwin" else "linux"
        return f"zink-ipp-{os_name}-{arch}.tar.gz"
    raise UpdateError("No native queue builds are available for this operating system")


def _verify_url(url, hosts):
    try:
        parts = urlsplit(url)
    except ValueError as error:
        raise UpdateError("Invalid GitHub update URL") from error
    if parts.scheme != "https" or parts.netloc not in hosts or parts.fragment:
        raise UpdateError("Update requests must use HTTPS on a trusted GitHub host")


class _GitHubRedirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _verify_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, hosts, *, accept):
    _verify_url(url, hosts)
    request = Request(
        url, headers={"Accept": accept, "User-Agent": "zink-probe-updater"}
    )
    return build_opener(_GitHubRedirect(hosts)).open(request, timeout=_SOCKET_TIMEOUT)


def _chunks(response, limit, deadline):
    total = 0
    while monotonic() < deadline:
        chunk = response.read1(min(_CHUNK_SIZE, limit - total + 1))
        if monotonic() >= deadline:
            break
        if not chunk:
            return
        total += len(chunk)
        if total > limit:
            raise UpdateError("GitHub response exceeds the allowed size")
        yield chunk
    raise UpdateError("GitHub update request timed out")


def _release_metadata(url):
    deadline = monotonic() + 30
    try:
        with _open(url, _API_HOSTS, accept="application/vnd.github+json") as reply:
            contents = b"".join(_chunks(reply, _METADATA_LIMIT, deadline))
    except HTTPError as error:
        error.close()
        if error.code == 404:
            return _NOT_FOUND
        raise UpdateError(f"GitHub release check failed (HTTP {error.code})") from error
    except (OSError, HTTPException) as error:
        raise UpdateError("Could not read release metadata from GitHub") from error
    try:
        return json.loads(contents)
    except (ValueError, RecursionError) as error:
        raise UpdateError("Invalid GitHub release metadata") from error


def _valid_release(release):
    return (
        isinstance(release, dict)
        and release.get("draft") is False
        and type(release.get("prerelease")) is bool
        and isinstance(release.get("assets"), list)
    )


def _release_version(tag, *, stable):
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise UpdateError("Expected a GitHub release tag starting with v")
    return _version(tag[1:], stable=stable)


def _latest_release(channel):
    if channel == "candidate":
        releases = _release_metadata(_CANDIDATES)
        if releases is _NOT_FOUND:
            return None
        if not isinstance(releases, list):
            raise UpdateError("Expected a list of published GitHub releases")
        eligible = {}
        for release in releases:
            if not _valid_release(release):
                continue
            tag = release.get("tag_name")
            try:
                order = _release_version(tag, stable=not release["prerelease"])
            except UpdateError:
                continue
            is_final = order[3]
            if is_final and release["prerelease"]:
                continue  # Do not accept a stable tag marked as a prerelease.
            if order in eligible:
                raise UpdateError("Expected one GitHub release per version")
            eligible[order] = release
        return eligible[max(eligible)] if eligible else None
    release = _release_metadata(_LATEST)
    if release is _NOT_FOUND:
        return None
    if not _valid_release(release) or release.get("prerelease") is not False:
        raise UpdateError("Expected metadata for a published stable GitHub release")
    return release


def _native_asset(target):
    if target == "windows-setup":
        if platform.system() != "Windows":
            raise UpdateError("The Windows setup bundle is available only on Windows")
        _queue_asset()  # Also reject unsupported processor architectures.
        return "zink-windows-setup-x64.zip"
    return _queue_asset() if target == "queue" else None


def check(target: str, *, installed: str | None = None, channel="stable") -> dict:
    """Describe the newest release on the selected channel and its host asset."""
    if target not in TARGETS:
        raise UpdateError("Update target must be cli, queue or windows-setup")
    if channel not in CHANNELS:
        raise UpdateError("Update channel must be stable or candidate")
    installed_version = None if installed is None else _version(installed)
    # Validate the target and host before contacting GitHub.
    native_asset = _native_asset(target)
    result = {
        "status": "no_release",
        "target": target,
        "installed_version": installed,
        "release_url": _RELEASES,
    }
    if channel != "stable":
        result["channel"] = channel
    release = _latest_release(channel)
    if release is None:
        return result
    tag = release.get("tag_name")
    latest_version = _release_version(tag, stable=not release["prerelease"])
    version = tag[1:]
    name = native_asset or f"zink_probe-{version}-py3-none-any.whl"
    result.update(
        tag=tag,
        latest_version=version,
        asset_name=name,
        release_url=f"{_RELEASES}/tag/{tag}",
    )
    if installed_version is not None and installed_version >= latest_version:
        result["status"] = (
            "up_to_date" if installed_version == latest_version else "installed_newer"
        )
        return result
    matches = [
        asset
        for asset in release["assets"]
        if isinstance(asset, dict) and asset.get("name") == name
    ]
    if not matches:
        result["status"] = "asset_missing"
        return result
    if len(matches) != 1 or matches[0].get("state") != "uploaded":
        raise UpdateError(
            "Expected one uploaded GitHub release asset for this platform"
        )
    asset = matches[0]
    size = asset.get("size")
    digest = asset.get("digest")
    sha256 = (
        digest.removeprefix("sha256:")
        if isinstance(digest, str) and digest.startswith("sha256:")
        else None
    )
    _validate_asset(size, sha256)
    url = f"{_RELEASES}/download/{tag}/{name}"
    if asset.get("browser_download_url") != url:
        raise UpdateError(
            "GitHub release asset URL does not match the expected release"
        )
    result.update(status="available", size=size, sha256=sha256)
    return result


def _validate_asset(size, sha256):
    if type(size) is not int or not 0 < size <= _ASSET_LIMIT:
        raise UpdateError("GitHub release asset has an invalid size")
    if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise UpdateError("GitHub release asset has no valid SHA-256 digest")


def download(
    target: str, destination: Path, *, installed: str | None = None, channel="stable"
) -> dict:
    """Save a verified release asset in an existing directory without overwriting."""
    result = check(target, installed=installed, channel=channel)
    return download_checked(result, destination)


def download_checked(result: dict, destination: Path) -> dict:
    """Save the exact asset selected by check, with no second metadata lookup."""
    if result["status"] != "available":
        return result
    tag = result.get("tag")
    target = result.get("target")
    _release_version(tag, stable=result.get("channel", "stable") != "candidate")
    expected_asset = _native_asset(target) or f"zink_probe-{tag[1:]}-py3-none-any.whl"
    if target not in TARGETS or result.get("asset_name") != expected_asset:
        raise UpdateError("Update did not select the expected release asset")
    _validate_asset(result.get("size"), result.get("sha256"))
    if not destination.is_dir():
        raise UpdateError("Update destination must be an existing directory")
    output = destination / result["asset_name"]
    if os.path.lexists(output):
        raise UpdateError("Update destination already contains the release asset")
    url = f"{_RELEASES}/download/{result['tag']}/{result['asset_name']}"
    deadline = monotonic() + 180
    try:
        with TemporaryDirectory(dir=destination, prefix=".zink-update-") as directory:
            temporary = Path(directory) / output.name
            digest = hashlib.sha256()
            with (
                temporary.open("wb") as file,
                _open(url, _ASSET_HOSTS, accept="application/octet-stream") as reply,
            ):
                for chunk in _chunks(reply, result["size"], deadline):
                    digest.update(chunk)
                    file.write(chunk)
                if (
                    file.tell() != result["size"]
                    or digest.hexdigest() != result["sha256"]
                ):
                    raise UpdateError(
                        "Downloaded release asset failed size or SHA-256 verification"
                    )
            if os.name == "nt":
                # Windows rename fails if the destination exists. POSIX rename replaces it.
                temporary.rename(output)
            else:
                os.link(temporary, output)
    except FileExistsError as error:
        raise UpdateError(
            "Update destination already contains the release asset"
        ) from error
    except HTTPError as error:
        error.close()
        raise UpdateError(
            f"GitHub asset download failed (HTTP {error.code})"
        ) from error
    except (OSError, HTTPException) as error:
        raise UpdateError(
            "Could not download and save the verified release asset"
        ) from error
    return {**result, "status": "downloaded", "path": str(output)}
