import hashlib
import io
import json
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from zink_probe import updates

_ASSET = "zink_probe-0.2.0-py3-none-any.whl"
_PAYLOAD = b"verified download fixture"
_SHA256 = hashlib.sha256(_PAYLOAD).hexdigest()
_LATEST = "https://api.github.com/repos/qayshp/zink-probe/releases/latest"
_CANDIDATES = "https://api.github.com/repos/qayshp/zink-probe/releases?per_page=20"
_RELEASE = "https://github.com/qayshp/zink-probe/releases"


def _release(name=_ASSET, *, size=len(_PAYLOAD), digest=f"sha256:{_SHA256}"):
    return {
        "draft": False,
        "prerelease": False,
        "tag_name": "v0.2.0",
        "assets": [
            {
                "name": name,
                "state": "uploaded",
                "size": size,
                "digest": digest,
                "browser_download_url": f"{_RELEASE}/download/v0.2.0/{name}",
            }
        ],
    }


def _mock_release(monkeypatch, release, *, response=lambda: io.BytesIO(_PAYLOAD)):
    calls = []

    def open_url(url, allowed, *, accept):
        calls.append(url)
        if url == _LATEST:
            assert allowed == {"api.github.com"}
            assert accept == "application/vnd.github+json"
            return io.BytesIO(json.dumps(release).encode())
        assert url == f"{_RELEASE}/download/v0.2.0/{release['assets'][0]['name']}"
        assert allowed == {
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        }
        assert accept == "application/octet-stream"
        return response()

    monkeypatch.setattr(updates, "_open", open_url)
    return calls


def test_no_stable_release_keeps_filesystem_untouched(monkeypatch, tmp_path):
    def check(url, *args, **kwargs):
        raise HTTPError(url, 404, "not found", {}, None)

    monkeypatch.setattr(updates, "_open", check)
    result = updates.download("cli", tmp_path, installed="0.1.0")
    assert result == {
        "status": "no_release",
        "target": "cli",
        "installed_version": "0.1.0",
        "release_url": _RELEASE,
    }
    assert not list(tmp_path.iterdir())


def test_github_error_is_distinct_from_no_release(monkeypatch):
    def unavailable(url, *args, **kwargs):
        raise HTTPError(url, 403, "rate limited", {}, None)

    monkeypatch.setattr(updates, "_open", unavailable)
    with pytest.raises(updates.UpdateError, match="HTTP 403"):
        updates.check("cli")


def test_release_metadata_is_read_with_a_size_bound(monkeypatch):
    _mock_release(monkeypatch, _release())
    monkeypatch.setattr(updates, "_METADATA_LIMIT", 10)
    with pytest.raises(updates.UpdateError, match="allowed size"):
        updates.check("cli")


@pytest.mark.parametrize(
    "installed,status",
    [("0.2.0", "up_to_date"), ("0.10.0", "installed_newer")],
)
def test_current_and_newer_versions_do_not_download(
    monkeypatch, tmp_path, installed, status
):
    calls = _mock_release(monkeypatch, _release())
    result = updates.download("cli", tmp_path, installed=installed)
    assert result["status"] == status
    assert result["latest_version"] == "0.2.0"
    assert calls == [_LATEST]
    assert not list(tmp_path.iterdir())


def test_absent_platform_asset_is_reported(monkeypatch, tmp_path):
    calls = _mock_release(monkeypatch, _release("source.zip"))
    result = updates.download("cli", tmp_path)
    assert result["status"] == "asset_missing"
    assert result["asset_name"] == _ASSET
    assert calls == [_LATEST]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "system,machine,asset",
    [
        ("Darwin", "arm64", "zink-ipp-macos-arm64.tar.gz"),
        ("Darwin", "x86_64", "zink-ipp-macos-x64.tar.gz"),
        ("Linux", "aarch64", "zink-ipp-linux-arm64.tar.gz"),
        ("Linux", "x86_64", "zink-ipp-linux-x64.tar.gz"),
        ("Windows", "AMD64", "zink-ipp-windows-x64.zip"),
        ("Windows", "ARM64", "zink-ipp-windows-x64.zip"),
    ],
)
def test_queue_package_is_selected_for_host(monkeypatch, system, machine, asset):
    monkeypatch.setattr(updates.platform, "system", lambda: system)
    monkeypatch.setattr(updates.platform, "machine", lambda: machine)
    monkeypatch.setattr(updates.platform, "freedesktop_os_release", lambda: {})
    calls = _mock_release(monkeypatch, _release(asset))
    result = updates.check("queue")
    assert result["status"] == "available"
    assert result["asset_name"] == asset
    assert calls == [_LATEST]


def test_queue_update_uses_debian_arm64_archive(monkeypatch):
    monkeypatch.setattr(updates.platform, "system", lambda: "Linux")
    monkeypatch.setattr(updates.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(
        updates.platform,
        "freedesktop_os_release",
        lambda: {"ID": "debian", "VERSION_ID": "12"},
    )
    expected = "zink-ipp-debian12-arm64.tar.gz"
    calls = _mock_release(monkeypatch, _release(expected))
    assert updates.check("queue")["asset_name"] == expected
    assert calls == [_LATEST]


@pytest.mark.parametrize(
    "key,value,message",
    [
        ("digest", None, "SHA-256 digest"),
        ("digest", "sha1:0000", "SHA-256 digest"),
        ("size", True, "invalid size"),
        ("size", 300_000_000, "invalid size"),
        ("state", "starter", "uploaded"),
        ("browser_download_url", "https://example.com/file.whl", "expected release"),
    ],
)
def test_asset_metadata_must_be_verifiable(monkeypatch, key, value, message):
    release = _release()
    release["assets"][0][key] = value
    calls = _mock_release(monkeypatch, release)
    with pytest.raises(updates.UpdateError, match=message):
        updates.check("cli")
    assert calls == [_LATEST]


@pytest.mark.parametrize(
    "key,value",
    [("draft", True), ("prerelease", True), ("tag_name", "v0.2.0-rc.1")],
)
def test_unstable_release_is_rejected(monkeypatch, key, value):
    release = _release()
    release[key] = value
    _mock_release(monkeypatch, release)
    with pytest.raises(updates.UpdateError, match="stable"):
        updates.check("cli")


def test_only_verified_asset_appears_in_destination(monkeypatch, tmp_path):
    calls = _mock_release(monkeypatch, _release())
    result = updates.download("cli", tmp_path, installed="0.1.9")
    output = tmp_path / _ASSET
    assert result["status"] == "downloaded"
    assert result["sha256"] == _SHA256
    assert result["path"] == str(output)
    assert output.read_bytes() == _PAYLOAD
    assert list(tmp_path.iterdir()) == [output]
    assert calls == [_LATEST, f"{_RELEASE}/download/v0.2.0/{_ASSET}"]


@pytest.mark.parametrize(
    "contents", [_PAYLOAD[:-1], _PAYLOAD + b"x", b"x" * len(_PAYLOAD)]
)
def test_download_length_and_digest_must_match(monkeypatch, tmp_path, contents):
    _mock_release(monkeypatch, _release(), response=lambda: io.BytesIO(contents))
    with pytest.raises(updates.UpdateError, match="size"):
        updates.download("cli", tmp_path)
    assert not list(tmp_path.iterdir())


def test_interrupted_download_leaves_no_partial_file(monkeypatch, tmp_path):
    class Disconnected(io.BytesIO):
        def read1(self, size=-1):
            if self.tell():
                raise ConnectionResetError
            return super().read1(1)

    _mock_release(monkeypatch, _release(), response=lambda: Disconnected(_PAYLOAD))
    with pytest.raises(updates.UpdateError, match="download"):
        updates.download("cli", tmp_path)
    assert not list(tmp_path.iterdir())


def test_existing_file_prevents_download_and_is_not_overwritten(monkeypatch, tmp_path):
    output = tmp_path / _ASSET
    output.write_bytes(b"keep")
    calls = _mock_release(monkeypatch, _release())
    with pytest.raises(updates.UpdateError, match="already contains"):
        updates.download("cli", tmp_path)
    assert calls == [_LATEST]
    assert output.read_bytes() == b"keep"


def test_file_created_during_download_is_kept(monkeypatch, tmp_path):
    output = tmp_path / _ASSET

    def response():
        output.write_bytes(b"concurrent result")
        return io.BytesIO(_PAYLOAD)

    _mock_release(monkeypatch, _release(), response=response)
    with pytest.raises(updates.UpdateError, match="already contains"):
        updates.download("cli", tmp_path)
    assert output.read_bytes() == b"concurrent result"
    assert list(tmp_path.iterdir()) == [output]


@pytest.mark.parametrize(
    "location",
    [
        "http://github.com/",
        "https://github.com.example.com/",
        "https://github.com@example.com/",
        "https://github.com:444/",
    ],
)
def test_redirect_targets_are_checked_before_opening(location):
    redirects = updates._GitHubRedirect(updates._ASSET_HOSTS)
    request = Request(f"{_RELEASE}/download/v0.2.0/{_ASSET}")
    with pytest.raises(updates.UpdateError, match="GitHub host"):
        redirects.redirect_request(request, None, 302, "redirect", {}, location)


def test_github_asset_redirect_accepts_the_release_cdn():
    redirects = updates._GitHubRedirect(updates._ASSET_HOSTS)
    request = Request(f"{_RELEASE}/download/v0.2.0/{_ASSET}")
    location = "https://release-assets.githubusercontent.com/signed-asset?token=example"
    redirected = redirects.redirect_request(
        request, None, 302, "redirect", {}, location
    )
    assert redirected.full_url == location


def _candidate(version, *, prerelease=True):
    wheel = f"zink_probe-{version}-py3-none-any.whl"
    release = _release(wheel)
    release.update(tag_name=f"v{version}", prerelease=prerelease)
    release["assets"][0]["browser_download_url"] = (
        f"{_RELEASE}/download/v{version}/{wheel}"
    )
    return release


def test_candidate_orders_numeric_versions_and_exact_wheel(monkeypatch, tmp_path):
    releases = [
        _candidate("0.1.0", prerelease=False),
        _candidate("0.2.0rc2"),
        _candidate("0.2.0rc10"),
        _candidate("0.3.0rc9") | {"draft": True},
        _candidate("0.4.0"),  # Stable tag marked as a prerelease.
    ]
    paths = []

    def open_url(url, hosts, *, accept):
        paths.append(url)
        if url == _CANDIDATES:
            return io.BytesIO(json.dumps(releases).encode())
        return io.BytesIO(_PAYLOAD)

    monkeypatch.setattr(updates, "_open", open_url)
    checked = updates.check("cli", installed="0.2.0rc2", channel="candidate")
    downloaded = updates.download_checked(checked, tmp_path)
    wheel = "zink_probe-0.2.0rc10-py3-none-any.whl"
    assert checked["asset_name"] == wheel and checked["status"] == "available"
    assert downloaded["status"] == "downloaded"
    assert (tmp_path / wheel).read_bytes() == _PAYLOAD
    assert paths == [_CANDIDATES, f"{_RELEASE}/download/v0.2.0rc10/{wheel}"]


def test_candidate_never_replaces_same_stable_version(monkeypatch):
    releases = [_candidate("0.1.0rc1")]
    monkeypatch.setattr(
        updates,
        "_open",
        lambda *args, **kwargs: io.BytesIO(json.dumps(releases).encode()),
    )
    assert (
        updates.check("cli", installed="0.1.0", channel="candidate")["status"]
        == "installed_newer"
    )
    releases.append(_candidate("0.1.0", prerelease=False))
    assert (
        updates.check("cli", installed="0.1.0rc1", channel="candidate")[
            "latest_version"
        ]
        == "0.1.0"
    )


def test_stable_channel_accepts_running_candidate_but_only_offers_stable(monkeypatch):
    calls = _mock_release(monkeypatch, _release())
    checked = updates.check("cli", installed="0.2.0rc1")
    assert checked["latest_version"] == "0.2.0" and checked["status"] == "available"
    assert calls == [_LATEST]


def test_windows_setup_is_a_distinct_verified_asset(monkeypatch):
    monkeypatch.setattr(updates.platform, "system", lambda: "Windows")
    monkeypatch.setattr(updates.platform, "machine", lambda: "AMD64")
    asset = "zink-windows-setup-x64.zip"
    _mock_release(monkeypatch, _release(asset))
    assert updates.check("windows-setup")["asset_name"] == asset
    monkeypatch.setattr(updates.platform, "system", lambda: "Darwin")
    with pytest.raises(updates.UpdateError, match="only on Windows"):
        updates.check("windows-setup")
