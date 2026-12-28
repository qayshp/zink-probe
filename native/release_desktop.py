"""Plan desktop builds and publish only reviewed draft bytes from main."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from native import stage_desktop as stage


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def api(path, *args):
    return json.loads(gh("api", "repos/{owner}/{repo}/" + path, *args))


def trusted_build(run, commit, workflow):
    return (
        run["path"] == ".github/workflows/" + workflow
        and run["head_branch"] == "main"
        and run["head_sha"] == commit
        and run["head_repository"]["full_name"] == os.environ["GITHUB_REPOSITORY"]
        and run["conclusion"] == "success"
        and run["status"] == "completed"
    )


def reusable(workflow, commit, required):
    # Only reuse a CI push from main. A PR can share a SHA and artifact names.
    runs = api(
        f"actions/workflows/{workflow}/runs?branch=main&event=push&head_sha={commit}&per_page=1"
    )["workflow_runs"]
    if (
        not runs
        or runs[0]["event"] != "push"
        or not trusted_build(runs[0], commit, workflow)
    ):
        return ""
    run = runs[0]["id"]
    assets = api(f"actions/runs/{run}/artifacts?per_page=100")["artifacts"]
    return (
        str(run) if required <= {a["name"] for a in assets if not a["expired"]} else ""
    )


def check_request(mode, tag, draft_run, commit):
    if os.environ["GITHUB_REF"] != "refs/heads/main" or mode not in (
        "stage",
        "draft",
        "publish",
    ):
        raise ValueError("Use stage, draft or publish on main.")
    expected = "v" + stage.project_info()["version"]
    if (mode != "stage" or tag) and tag != expected:
        raise ValueError(f"Confirm the version in pyproject.toml with tag {expected}.")
    if mode == "publish":
        if not re.fullmatch(r"[1-9][0-9]*", draft_run):
            raise ValueError("Supply the reviewed draft run ID.")
        run = api(f"actions/runs/{draft_run}")
        if run["event"] != "workflow_dispatch" or not trusted_build(
            run, commit, "desktop-release.yml"
        ):
            raise ValueError(
                "Expected a successful draft workflow at this exact commit."
            )
    elif draft_run:
        raise ValueError("Only publish accepts a draft run ID.")


def plan(commit):
    native = {name.partition(".")[0] for name in stage.NATIVE}
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        for key, workflow, required in (
            ("portable", "ci.yml", {"zink-probe-wheel-ubuntu-latest"}),
            ("native", "native-queue.yml", native),
        ):
            run = reusable(workflow, commit, required)
            print(f"{key}={run}", file=output)
            print(key, "reusing run " + run if run else "building on this commit")


def find_release(tag, commit):
    refs = api(f"git/matching-refs/tags/{tag}")
    for ref in refs:
        if ref["ref"] == "refs/tags/" + tag and ref["object"]["sha"] != commit:
            raise ValueError("Existing Git tag belongs to another revision.")
    matches = [
        item
        for page in api("releases?per_page=100", "--paginate", "--slurp")
        for item in page
        if item["tag_name"] == tag
    ]
    if len(matches) > 1:
        raise ValueError("Several releases use this tag.")
    return matches[0] if matches else None


def missing_assets(directory, remote):
    expected = {p.name: p for p in directory.iterdir()}
    for asset in remote:
        path = expected.pop(asset["name"], None)
        if (
            not path
            or asset["state"] != "uploaded"
            or asset["size"] != path.stat().st_size
            or asset["digest"]
            != "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        ):
            raise ValueError(
                "Unexpected or mismatched release asset. No assets will be replaced."
            )
    return sorted(expected.values())


def release(directory, mode, tag, commit, draft_run):
    manifest = stage.verify(directory, commit)
    if manifest["tag"] != tag or mode not in ("draft", "publish"):
        raise ValueError("Unexpected release request.")
    candidate = manifest["prerelease"]
    marker = f"<!-- zink-desktop {commit} {draft_run} -->"
    remote = find_release(tag, commit)
    if remote is None:
        if mode != "draft":
            raise ValueError("No matching draft. Publish never creates a release.")
        url = "https://github.com/" + os.environ["GITHUB_REPOSITORY"]
        notes = (
            f"Desktop {'prerelease' if candidate else 'release'} for HP Sprocket Select. "
            f"[First print]({url}/blob/{commit}/FIRST_PRINT.md) · "
            f"[Downloads and requirements]({url}/blob/{commit}/DOWNLOADS.md) · "
            f"[Tested builds]({url}/actions/runs/{draft_run})\n\n"
            "Start in capture mode. The packages are unsigned. See desktop-release.json "
            f"and SHA256SUMS for the complete file list and digests.\n\n{marker}\n\n"
        )
        gh(
            "release",
            "create",
            tag,
            "--draft",
            "--target",
            commit,
            "--title",
            "Zink Probe " + tag,
            "--generate-notes",
            "--notes",
            notes,
            *(["--prerelease"] if candidate else []),
        )
        remote = find_release(tag, commit)

    def validate(item, *, draft):
        if (
            not item
            or item["target_commitish"] != commit
            or item["draft"] is not draft
            or item["tag_name"] != tag
            or item["prerelease"] is not candidate
            or marker not in (item["body"] or "")
        ):
            raise ValueError(
                "Release is not the expected draft or publication for this run."
            )
        return missing_assets(directory, item["assets"])

    def verify_published(item):
        if (
            validate(item, draft=False)
            or api(f"git/ref/tags/{tag}")["object"]["sha"] != commit
        ):
            raise ValueError("Check the published files and tag before proceeding.")

    # If publication succeeded just before a runner stopped, only verify it.
    if mode == "publish" and not remote["draft"]:
        verify_published(remote)
        print(f"Already published and verified at {remote['html_url']}")
        return
    missing = validate(remote, draft=True)
    release_id = remote["id"]
    if mode == "draft" and missing:
        # No --clobber. Rerunning just this job fills missing uploads only.
        gh("release", "upload", tag, *map(str, missing))
        remote = api(f"releases/{release_id}")
        missing = validate(remote, draft=True)
    if missing:
        raise ValueError("Release is missing assets.")
    if mode == "publish":
        api(
            f"releases/{release_id}",
            "--method",
            "PATCH",
            "-F",
            "draft=false",
            "-f",
            "make_latest=" + ("false" if candidate else "true"),
        )
        remote = api(f"releases/{release_id}")
        verify_published(remote)
    summary = f"Verified all assets at {remote['html_url']} (draft run {draft_run})"
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open(
            "a", encoding="utf-8"
        ) as output:
            print(summary, file=output)


def main():
    commit = os.environ["GITHUB_SHA"]
    mode = os.environ["MODE"]
    tag = os.environ.get("TAG", "")
    reviewed_run = os.environ.get("DRAFT_RUN", "")
    check_request(mode, tag, reviewed_run, commit)
    if sys.argv[1:] == ["plan"]:
        if mode != "publish":
            plan(commit)
    elif sys.argv[1:] == ["release"] and mode in ("draft", "publish"):
        run = reviewed_run or os.environ["GITHUB_RUN_ID"]
        target = Path("staged-assets")
        gh("run", "download", run, "-n", "desktop-release-candidate", "-D", str(target))
        release(target, mode, tag, commit, run)
    else:
        raise ValueError("Expected plan or an explicitly requested release.")


if __name__ == "__main__":
    main()
