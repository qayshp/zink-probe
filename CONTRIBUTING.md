# Continue work on Zink Probe

Start with [status and evidence](STATUS.md), then choose one [roadmap item](DRIVER_ROADMAP.md).
The platform guides describe use. Source and tests at your selected revision
define behavior. Old experiments explain how we got here.

## Locate the baseline

Clone [the repository](https://github.com/qayshp/zink-probe) or use an existing
checkout. From its root, inspect before changing anything.

```sh
git status --short --branch
git remote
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
python -m ruff check src tests native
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
| Archived evidence | [Offline checks](RESEARCH.md#offline-evidence-checks) identify the input and limitations of each audit. Use the synthetic tests in a clean checkout. Keep raw traces and photos private. |
| Releases and updates | [Staging guide](DOWNLOADS.md#stage-a-version-as-a-maintainer) → [workflow](.github/workflows/desktop-release.yml) → [release gates](native/release_desktop.py). For [capture upgrades](UNIFIED_CLI.md#next-launch-capture-upgrades), start at [scheduler](native/schedule_queue_updates.py) and [handoff](native/queue_upgrade.py). Run `python -m pytest -q tests/test_release_desktop.py tests/test_queue_update_scheduler.py tests/test_queue_upgrade.py tests/test_upgrade_posix_capture.py`. No schedule or release is created. |

## Inspect an installation

With access to the affected account, inspect privately. Avoid posting task
names with account IDs, log content or device identifiers. Inventory only,
without starting a service or calling a printer.

- Windows PowerShell: `Get-ScheduledTask -TaskPath '\' -TaskName 'ZinkProbe-*' | Get-ScheduledTaskInfo`.
  Inspect the user, trigger, action, last result and next run in Task Scheduler.
  Match each listener's PID and configured mode to the actual queue. A port
  or task name alone can be misleading on [older installations](STATUS.md#installed-and-scheduled-state).
- macOS: `launchctl list | grep -F org.zink-probe.` and compare loaded jobs
  with the files in `~/Library/LaunchAgents/`. A saved plist can differ from a loaded job.
- Linux: `systemctl --user list-units --all 'zink-select-*' 'org.zink-probe.*'`
  and `systemctl --user list-timers --all 'org.zink-probe.*'`. Verify loaded
  commands, socket activation and the last run in the user journal.

For each queue worker use its own interpreter with
`python -I -B -c "from importlib.metadata import version; print(version('zink-probe'))"`.
Match the bridge and tray to their release hashes or build record separately.
Use `python native/schedule_queue_updates.py status --target queue` and repeat
with `--target cli` for saved schedule records. These do not query the OS.
Check the standalone CLI environment's `.zink-updates/policy.json` separately.
Compare loaded and [next-launch](UNIFIED_CLI.md#next-launch-capture-upgrades)
paths and record version, channel, last successful check and any uncertainty.
Do not use `run` to inspect a schedule. It can install an update.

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

Use this at a handoff or major milestone. Ordinary patches need only the
affected sections. The [review standard](https://gist.github.com/qayshp/0238dd40b2e951c3fa985c6e8af80c61/93c3e27cf8ace05f9883520d63aca439ef65f54a)
informs the procedure below. A checkout is sufficient to follow it.

1. Establish the [baseline](#locate-the-baseline). Inspect `git worktree list`,
   `git branch -avv`, `git stash list`, `git status --short --ignored` and
   `git log --oneline main..BRANCH` for each refreshed branch (replace
   `BRANCH` with its ref). For divergent
   tips use `git cherry -v main BRANCH` and read the actual diffs. Preserve
   concurrent work. Inventory ignored paths privately with
   `git ls-files --others --ignored --exclude-standard --directory`. Never
   bulk-add logs. Recover useful methods with explicit inputs and synthetic tests.
2. Reconcile code, open and recently closed issues/PRs, manifests, CI jobs
   and dated reports. Note cancellations separately from failing assertions.
   Check [installed versions and schedules](STATUS.md#installed-and-scheduled-state)
   where authorized. Record last success, unknowns and how to verify them.
3. Inspect the staged diff, commit authorship, release file lists, runtime and
   CI logs, artifact uploads and integration destinations. Preserve intentional
   attribution. Report surprises privately without quoting identifiers. Get
   approval before changing access or history. Keep local paths, signing
   material, journals, images and original vendor code out of public records.
4. Follow a clean paperless path, verify relative links and distinguish
   executed commands from inspected procedures. Ask an independent reader
   with only the checkout to find the baseline, choose a task, reproduce a
   check, and identify its evidence limit, failed approaches and approval
   boundary. Fix gaps in the owning guide. Record what could not be checked.
