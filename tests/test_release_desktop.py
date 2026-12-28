"""Local fixtures for the release workflow. No network, tags or real uploads."""

import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest

from native import release_desktop as release
from native import stage_desktop as stage

SHA = "a" * 40
TAG = "v" + stage.project_info()["version"]


@pytest.fixture(autouse=True)
def local_only(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/name")
    monkeypatch.setattr(release, "gh", lambda *args: pytest.fail(str(args)))


def run(workflow="ci.yml", event="push"):
    return {
        "id": 343,
        "event": event,
        "head_branch": "main",
        "head_sha": SHA,
        "head_repository": {"full_name": "owner/name"},
        "status": "completed",
        "conclusion": "success",
        "path": ".github/workflows/" + workflow,
    }


@pytest.mark.parametrize(
    "override",
    [
        {"event": "pull_request"},
        {"head_repository": {"full_name": "another/fork"}},
        {"head_sha": "b" * 40},
        {"head_branch": "testing"},
        {"conclusion": "failure"},
        {"path": ".github/workflows/unrelated.yml"},
        {"status": "queued"},
        {},
    ],
)
def test_reuse_only_exact_successful_push(monkeypatch, override):
    artifact = {"name": "wheel", "expired": False}

    def api(path):
        if "/artifacts?" in path:
            return {"artifacts": [artifact]}
        return {"workflow_runs": [run() | override]}

    monkeypatch.setattr(release, "api", api)
    assert release.reusable("ci.yml", SHA, {"wheel"}) == ("" if override else "343")
    assert release.reusable("ci.yml", SHA, {"wheel", "missing"}) == ""
    artifact["expired"] = True
    assert release.reusable("ci.yml", SHA, {"wheel"}) == ""


def test_modes_and_version_gate(monkeypatch):
    release.check_request("stage", "", "", SHA)
    release.check_request("draft", TAG, "", SHA)
    for mode, tag, reviewed in [
        ("publish", TAG, ""),
        ("publish", TAG, "1/.."),
        ("publish", "", "1"),
        ("draft", "", ""),
        ("draft", TAG, "1"),
        ("draft", "v0.0.9bad", ""),
        ("another", TAG, ""),
    ]:
        with pytest.raises(ValueError):
            release.check_request(mode, tag, reviewed, SHA)
    prior = run("desktop-release.yml", "workflow_dispatch")
    monkeypatch.setattr(release, "api", lambda path: prior)
    release.check_request("publish", TAG, "343", SHA)
    with pytest.raises(ValueError):
        release.check_request("publish", TAG, "343", "b" * 40)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/development")
    with pytest.raises(ValueError):
        release.check_request("draft", TAG, "", SHA)


@pytest.fixture
def staged(tmp_path):
    source = tmp_path / "artifacts"
    target = tmp_path / "staged"
    source.mkdir()
    project = stage.project_info()
    version = project["version"]
    wheel, helper, _ = stage.files_for(version)
    with zipfile.ZipFile(source / wheel, "w") as archive:
        for path in (stage.ROOT / "src" / "zink_probe").rglob("*.py"):
            archive.write(path, path.relative_to(stage.ROOT / "src").as_posix())
        archive.writestr(
            f"zink_probe-{version}.dist-info/METADATA",
            f"Version: {version}\nRequires-Python: {project['requires-python']}\n",
        )
    for name in stage.NATIVE:
        if name.endswith(".tar.gz"):
            info = {
                "platform": "Darwin" if "macos" in name else "Linux",
                "architecture": "x86_64"
                if "x64" in name
                else "arm64"
                if "macos" in name
                else "aarch64",
                "binary_sha256": hashlib.sha256(b"bridge").hexdigest(),
            }
            with tarfile.open(source / name, "w:gz") as archive:
                for item, data in [
                    ("zink-ipp", b"bridge"),
                    ("build-info.json", json.dumps(info).encode()),
                ]:
                    record = tarfile.TarInfo(item)
                    record.size = len(data)
                    record.mode = 0o755
                    archive.addfile(record, io.BytesIO(data))
        else:
            setup = "setup" in name
            with zipfile.ZipFile(source / name, "w") as archive:
                if setup:
                    archive.write(source / wheel, "wheel/" + wheel)
                    for path in (stage.ROOT / "native").iterdir():
                        if path.suffix == ".ps1" or path.name in (
                            "schedule_queue_updates.py",
                            "queue_upgrade.py",
                        ):
                            archive.write(path, path.name)
                for item in ["zink-ipp.exe", "zink-tray.exe", "SHA256.json"]:
                    archive.writestr(("runtime/" if setup else "") + item, b"same")
    stage.stage(source, target, SHA, 123, 456)
    with zipfile.ZipFile(target / helper) as archive:
        assert {"native/queue_upgrade.py", "native/upgrade_posix_capture.py"} <= set(
            archive.namelist()
        )
    return target


def test_recheck_manifest_and_checksum(staged):
    assert len(list(staged.iterdir())) == 11
    with pytest.raises(ValueError, match="manifest"):
        stage.verify(staged, "f" * 40)
    for name in ["SHA256SUMS", "zink-ipp-windows-x64.zip"]:
        path = staged / name
        original = path.read_bytes()
        path.write_bytes(original + b"X")
        with pytest.raises(ValueError, match="manifest"):
            stage.verify(staged, SHA)
        path.write_bytes(original)
    (staged / "extra").write_bytes(b"X")
    with pytest.raises(ValueError, match="Unexpected"):
        stage.verify(staged, SHA)


def test_tag_collision(monkeypatch):
    conflicting = {"ref": "refs/tags/" + TAG, "object": {"sha": "b" * 40}}
    monkeypatch.setattr(release, "api", lambda *args: [conflicting])
    with pytest.raises(ValueError, match="another revision"):
        release.find_release(TAG, SHA)


@pytest.mark.parametrize("candidate", [True, False])
def test_draft_retry_promote_without_rebuilding_or_overwriting(
    monkeypatch, staged, candidate
):
    tag = "v1.2.3rc1" if candidate else "v1.2.3"
    monkeypatch.setattr(
        stage, "verify", lambda *args: {"tag": tag, "prerelease": candidate}
    )
    item = {}
    writes = []

    def api(path, *args):
        if path.startswith("git/matching-refs"):
            return []
        if path.startswith("git/ref/"):
            return {"object": {"sha": SHA}}
        if path.startswith("releases?"):
            return [[item] if item else []]
        assert path == "releases/1"
        if args:
            assert args == (
                "--method",
                "PATCH",
                "-F",
                "draft=false",
                "-f",
                "make_latest=" + ("false" if candidate else "true"),
            )
            item["draft"] = False
            writes.append("publish")
        return item

    def gh(*args):
        assert args[0] == "release" and args[2] == tag
        assert "--clobber" not in args
        writes.append(args[1])
        if args[1] == "create":
            assert "--draft" in args and "--generate-notes" in args
            assert ("--prerelease" in args) == candidate
            item.update(
                id=1,
                target_commitish=SHA,
                tag_name=tag,
                draft=True,
                body=args[args.index("--notes") + 1],
                prerelease=candidate,
                assets=[],
                html_url="https://example.invalid",
            )
        else:
            assert args[1] == "upload"
            for path in map(Path, args[3:]):
                item["assets"].append(
                    {
                        "name": path.name,
                        "state": "uploaded",
                        "size": path.stat().st_size,
                        "digest": "sha256:"
                        + hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                )

    monkeypatch.setattr(release, "api", api)
    monkeypatch.setattr(release, "gh", gh)
    with pytest.raises(ValueError, match="No matching draft"):
        release.release(staged, "publish", tag, SHA, "123")
    release.release(staged, "draft", tag, SHA, "123")
    release.release(staged, "draft", tag, SHA, "123")
    assert writes == ["create", "upload"] and len(item["assets"]) == 11
    item["assets"].pop()
    with pytest.raises(ValueError, match="missing"):
        release.release(staged, "publish", tag, SHA, "123")
    release.release(staged, "draft", tag, SHA, "123")
    assert len(item["assets"]) == 11
    with pytest.raises(ValueError, match="expected draft"):
        release.release(staged, "publish", tag, SHA, "999")
    saved = item["assets"][0]["digest"]
    item["assets"][0]["digest"] = "sha256:" + "f" * 64
    for mode in ["draft", "publish"]:
        with pytest.raises(ValueError, match="mismatched"):
            release.release(staged, mode, tag, SHA, "123")
    item["assets"][0]["digest"] = saved
    release.release(staged, "publish", tag, SHA, "123")
    release.release(staged, "publish", tag, SHA, "123")
    with pytest.raises(ValueError, match="expected draft"):
        release.release(staged, "draft", tag, SHA, "123")
    assert writes == ["create", "upload", "upload", "publish"]
