# Continue work on Zink Probe

Start with [status and evidence](STATUS.md), then choose one [roadmap item](DRIVER_ROADMAP.md).
The platform guides describe use. Source and tests at your selected revision
define behavior. Old experiments explain how we got here.

## Locate the baseline

Clone [the repository](https://github.com/qayshp/zink-probe) or use an existing
checkout. From its root, inspect before changing anything.

```sh
git status --short --branch
git remote -v
git log -1 --format="%h %cs %s"
git ls-remote --symref origin HEAD "refs/heads/*"
```

Use the upstream URL in place of `origin` for a fork. Keep remote URLs private
if your checkout embeds credentials. The last command needs
network access and leaves local refs untouched. Start new work from current
upstream `main`. If it differs from the [checkpoint](STATUS.md), review the
intervening changes and any [pull requests](https://github.com/qayshp/zink-probe/pulls)
before reusing results. For release bugs, match the tag and manifest commit.
Keep local edits, plans and journals intact. Do not reset a shared checkout.

## Paperless baseline

Use Python 3.11+ with pip and venv. Check the version first, especially on
macOS. In a fresh clone use `python3 -m venv .venv` then
`. .venv/bin/activate` on macOS/Linux. In Windows PowerShell use
`py -3 -m venv .venv` then `.\.venv\Scripts\Activate.ps1`. If activation is
restricted, substitute `.\.venv\Scripts\python.exe` and
`.\.venv\Scripts\zink.exe` below. No policy change is needed.

```sh
python -m pip install ".[images,dev]"
python native/desktop_preflight.py --installed
python -m ruff check src tests
python -m pytest -q -rs
```

Installation needs a package index or cached dependencies. Repeat installation
after source changes, or use `-e` for an editable install. The remaining checks
work offline without credentials, native Bluetooth extras, a printer or other
repositories. Native-only skips depend on OS and extras. See the
[portable CI recipe](.github/workflows/ci.yml) for the wheel, native imports,
lint of the helper scripts and formatting targets.

To exercise the full CLI, use a **new** trial directory. Stop on any error.
Replace `trial-01` throughout for another run. Inspect the first `show` for
`"simulated": true` before continuing.

```sh
python -c "from pathlib import Path; Path('logs/trial-01').mkdir(parents=True)"
zink prepare examples/image-preparation/source.png logs/trial-01/preview --mode preserve-edges
zink plan logs/trial-01/preview logs/trial-01/job --simulated
zink show logs/trial-01/job
```

Open `logs/trial-01/preview/preview.html` locally. Only for that simulated plan, run

```sh
zink submit logs/trial-01/job --journal logs/trial-01/jobs.sqlite
zink show logs/trial-01/job --journal logs/trial-01/jobs.sqlite
```

Expect `payload_bytes_match: true`, `print_start_count: 1` in the simulation
and `completed` in the journal. No printer connection is made. The simulation
checks protocol behavior. Capture goes further by exercising rendering through
a local queue, and needs an isolated listener or disposable host.

## Choose one path

| Area | Trace and focused checks |
| --- | --- |
| Image or CLI | [CLI](src/zink_probe/unified_cli.py) → [image processing](src/zink_probe/images.py) → [saved plan](src/zink_probe/jobs/saved_plan.py). Compare the preview and JPEG with [image policy](IMAGE_PREPARATION.md). Run `python -m pytest -q tests/test_images.py tests/test_unified_cli.py`. |
| Desktop transport or recovery | [Job engine](src/zink_probe/jobs/engine.py), [journal](src/zink_probe/jobs/journal.py), [simulator](src/zink_probe/jobs/simulator.py) and platform streams in [jobs](src/zink_probe/jobs/). Run `python -m pytest -q tests/test_jobs.py tests/test_enrollment.py` and the relevant `tests/test_*_stream.py`. Read [failure semantics](PORTABLE_JOB_ENGINE.md) before changing a transition. |
| File → Print | Local [PAPPL bridge](native/select-app.c) → [Python worker](src/zink_probe/ipp_worker.py) → capture or guarded submission. Start with `python -m pytest -q tests/test_ipp_worker.py`. For native builds follow [Windows](WINDOWS_PRINT_QUEUE.md) or [POSIX](POSIX_PRINT_QUEUE.md) and the [pinned CI inputs](.github/workflows/native-queue.yml). Hosted installer tests change queues. Use disposable systems. |
| iPhone | [Select the target](ios/README.md#continue-development-without-a-phone) → [Swift coordinator](ios/PrintCore/README.md) → accessory or [BLE adapter](ios/BLE_SUBMISSION.md). Use macOS with Swift/Xcode for [offline BLE tests](ios/ble-submission-tests/README.md) and the [iOS CI recipe](.github/workflows/ios-probe.yml). No provisioning is needed for host logic. |
| Protocol or calibration | Start with [research by question](RESEARCH.md) and its offline tests. Compare [diagnostic request policy](src/zink_probe/protocol.py) to [probe behavior](MACOS_PROBE.md). A nearby printer is unnecessary for fixture work. |

## Guardrails for contributors

- Use synthetic inputs. A real job binds the selected Select identity and
  prepared JPEG. Keep readiness checks, one outstanding mutation, exact ACKs,
  single-copy queue limits and durable intent before transmission. Preserve
  unresolved claims across restarts. Use [read-only reconciliation](UNIFIED_CLI.md)
  for uncertain jobs. A fresh journal, another host or a new plan can bypass
  local protection. A completed transfer alone cannot prove a sheet emerged.
- Get operator agreement before device access or changing a real install.
  Separate read-only checks from pairing, clock/settings writes, live queue
  activation and a specific physical print. Even a read can wake the printer.
  Never run old one-sheet senders or clear attempt records. Only maintainers
  authorize signing, publishing and deployment.
- Keep private profiles, raw frames, journal databases, captures, photos and
  signing material outside Git. Even when Git ignores `logs/`,
  other users or backups may still have access. Review diffs and logs before sharing.
  Use the [artifact guide](RESEARCH.md#if-a-deeper-reproduction-needs-an-external-artifact)
  for authorized inputs or ask the maintainer for a sanitized fixture.

## Leave a continuation point

Update documentation with the change. Edit the applicable guide for behavior,
the experiment report for evidence and rationale, [status](STATUS.md) for a
significant new verification or blocker, and the [roadmap](DRIVER_ROADMAP.md)
for a change in agreed direction. Record date, tested revision/build, environment,
test method, observed result, limits and the next acceptance check. If a build
is unidentifiable, say so. Keep issue discussions authoritative for task progress.
Link corrections beside old claims. Check changed links, `git diff --check` and
the focused tests. State what you ran, skipped or only inspected.

## Milestone review

Compare upstream branches, open and recently closed issues/PRs, release manifests,
CI job details and dated reports. Separate branch builds from installed copies.
Walk the first-use instructions in a clean environment, verify relative links
and commands, then ask a reader with just the checkout to reproduce a safe
check and identify what remains blocked. Fix gaps in the owning guide and link
to it from the entry points. Ordinary patches only need the affected sections.
