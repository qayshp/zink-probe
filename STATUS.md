# Select project status

**Baseline reviewed 2026-12-13 against [main at f12f2d8](https://github.com/qayshp/zink-probe/tree/f12f2d8).**
Upstream had only `main` and no open pull requests at review. [Refresh the checkout](CONTRIBUTING.md#locate-the-baseline)
and check [current issues](https://github.com/qayshp/zink-probe/issues),
[builds](https://github.com/qayshp/zink-probe/actions) and [releases](https://github.com/qayshp/zink-probe/releases)
before relying on this snapshot. See the [roadmap](DRIVER_ROADMAP.md) for outstanding acceptance gates.

## Which version do I have?

- **Development after RC2** uses `0.1.0rc3` for the new
  [release workflow](DOWNLOADS.md#stage-a-version-as-a-maintainer) and
  [opt-in capture updater](UNIFIED_CLI.md#next-launch-capture-upgrades).
  Check GitHub Releases before treating a development version as published.
  Existing schedules and installed listeners are unchanged by a source update.

- [**Desktop RC2**](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc2)
  is a published prerelease (2026-12-26 UTC, `d2d5c1b`).
  [RC2 validation](DESKTOP_RELEASE_VALIDATION.md#rc2-validation) covers the
  public downloads, RC1 upgrade, Mac and Surface loopback captures, Debian CI
  and outstanding Swift scan limitation. No existing queues were upgraded.
- The first desktop **prerelease** was
  [v0.1.0rc1](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc1)
  at `63f7ba2`, 2026-12-01. [Clean-install results](DESKTOP_RELEASE_VALIDATION.md)
  cover paperless use. Automatic updates are [opt-in](UNIFIED_CLI.md#desktop-updates).
  Standalone CLI updates can install. RC1 and RC2 queue schedules only stage downloads.
- Development code through `390adf5` adds a Windows tray with windowless
  listeners and optional socket activation for Mac/Linux capture queues.
  RC2 adds a Start Menu shortcut and backward-compatible update checks.
  See [desktop validation](DESKTOP_RELEASE_VALIDATION.md) and the
  [release list](https://github.com/qayshp/zink-probe/releases) for publication status.
  Use `python -m pip show zink-probe` in the active environment **and** the
  build's source SHA or release manifest. The older [diagnostic CLI](src/zink_probe/cli.py)
  uses the same version string.
- iPhone installs require [Xcode development signing](ios/README.md).
  Record scheme, source SHA and build number together. There is no published
  App Store build. Development access does not establish distribution approval.

## What has worked?

The physical record concerns one Select (model `0x48D3`, firmware `G1L1FA2105AR`).
These are the last recorded observations. A **record** revision points to the
report when the exact installed binary or source is unknown.

| Path | Strongest evidence and limits |
| --- | --- |
| Desktop CLI | Preparation, printer-bound plans, status, submission and [journal recovery](PORTABLE_JOB_ENGINE.md) are implemented. On 2026-10-25 [hardware status](experiments/unified-cli/README.md#read-only-physical-checks) passed on Mac and Windows at `73d5f81`. Linux paired but timed out before any protocol frame in this run. Full CLI jobs were simulated. |
| Windows | [Borderless photo](examples/windows-print-queue/FIRST_PRINT.md), 2026-10-25, record `67c5a1b`. One audited physical print via the Windows spooler and Python engine, quality 100, 4:4:4, one page-counter increment. The operator later reported **two** Windows prints in total. No second comparable trace or build attribution is available. [Preserve edges](examples/windows-preserve-edges/README.md) passed spooler capture on 2026-10-26 (`7c37a9d`). Physical output for this layout remains unconfirmed. |
| macOS | [Read-only adapter](experiments/macos-adapter/README.md), 2026-10-24, `0dffba7`. The [CAL-02](experiments/calibration/FIRST_PRINT.md) and [CAL-03](experiments/calibration/CAL03_PRINT.md) sheets used dedicated senders before the Mac adapter was added. Physical acceptance of the portable Mac driver remains open. The [on-demand system queue](MACOS_PRINT_QUEUE.md#on-demand-capture-verification) woke twice via `lp` with separate captures and no Bluetooth on 2026-12-02 (record `7bbcee5`). Temporary queues were removed. |
| Linux | [Two read-only adapter connections](experiments/linux-adapter/README.md), 2026-10-24 (record `d1f40ac`). The following day's timeout remains unexplained. Debian 12 ARM64 (ColorBerry) had an [installed capture queue](LINUX_PRINT_QUEUE.md) on 2026-10-26 (record `c2e2e44`). RC1 used private CUPS. The older system queue could report a rejected job as successful. Neither a live Linux queue nor a physical Linux print has been validated. |
| iPhone External Accessory | One operator-reported sheet via [Select Probe in Photos](ios/README.md#print-one-photo-from-photos). The submission path appeared in `053aed2` on 2026-10-28. Exact print date and running revision were not recorded. [Later identity binding](https://github.com/qayshp/zink-probe/issues/8) in `1bfa5b1` needs separate physical confirmation. |
| iPhone Bluetooth LE | [Phone and Share diagnostics](ios/ble-tests/PHYSICAL_VALIDATION.md) passed 2026-11-18 (`9400d31`). [Pilot Build 4](ios/BLEOnlyProbe/README.md#physical-validation-without-paper) reached confirmation and cancellation on a known phone on 2026-11-20 (record `35343a6`). This predates rotation, UI changes and the [separate Pilot scheme](https://github.com/qayshp/zink-probe/issues/9) in `1bfa5b1`. Only the opt-in Pilot **main app** enables BLE submission. **No physical BLE upload or sheet is confirmed.** |

**Before touching existing queues**, verify the installed mode and destination.
On 2026-12-03 the Surface [migration](WINDOWS_PRINT_QUEUE.md#upgrade-existing-console-window-queues)
to `390adf5` kept a **live** Borderless listener at port 8631, a port used
for **capture** on fresh installations. Preserve edges remained capture-only.
The signed-in tray recognized both and both replied to read-only IPP requests
(record `f12f2d8`). A fresh sign-in and the scheduled updater still need verification.
On 2026-12-13 the [Windows scheduler fix](WINDOWS_PRINT_QUEUE.md#stage-windows-setup-updates-automatically)
after `2b67c33` passed temporary task registration and removal on Surface,
including short-name ownership and refusal of changed arguments. Both printer
queues and prior startup tasks were preserved. RC1 still contains the older helper.
Scheduled execution, printer connections and phone state were outside this check.
On 2026-12-16, commits `a00c164` through `fea9149` add a Windows tray version
line, automatic-update status lines, a **Check for updates...** action and a
**Zink Probe** Start Menu shortcut. The tray calls the lightweight
`zink_probe.update_check` helper in the wheel instead of the full CLI. The same
change adds `channel` and `installed_version` to
`schedule_queue_updates.py status` on Windows, macOS and Linux. Offline Python
tests cover the helper and scheduler fields. The [Windows job of native run
49723208029](https://github.com/qayshp/zink-probe/actions/runs/49723208029/job/153171472814)
passed the tray compile and UI lifecycle checks and the disposable setup test.
That test ran the helper from the installed queue worker with offline release
metadata and checked the Start Menu shortcut. It did not click the menu or
contact GitHub; an interactive click remains unverified. The same run's Debian
12 ARM64 job failed in the existing CUPS capture test because CUPS had not
loaded the queue PPD before the next `lpadmin` command and print submission.
That race was not related to the Windows changes.

On 2026-12-21, commit `06f2207` fixes the Debian race. The smoke test waits
up to 30 seconds for CUPS to report the queue PPD interface before the second
`lpadmin` command. It records the wait result as `registration_check` in
`validation.json` and writes `registration-check.json` for success or failure.
Unit tests cover the ready, timeout, bridge-exit and registration wiring paths
with a fake clock. The [Debian 12 ARM64 job of native run 50790317705](https://github.com/qayshp/zink-probe/actions/runs/50790317705/job/156738618557)
passed. Its uploaded `validation.json` and `registration-check.json` record
`registration_check` as ready after 1 check in 0.007 seconds, with interface
`/etc/cups/ppd/Zink_CI_Capture.ppd`. The two one-page jobs completed (states
9, 9) and the two-page job was rejected (state 7); both captures recorded
`bluetooth_opened: false`.

On 2026-12-21, the package version in [pyproject.toml](pyproject.toml) changed
from `0.1.0rc1` to `0.1.0rc2`. The package reads its version from
`pyproject.toml` when run from source and from installed package metadata in a
wheel. A test checks that `__version__` matches `pyproject.toml`, and the
[diagnostic CLI](src/zink_probe/cli.py) uses the same string. A live
candidate-channel update check for installed
`0.1.0rc2` reported `installed_newer` against published `v0.1.0rc1` instead of
`up_to_date`, so development builds are distinct from RC1. At that time the only published release was `v0.1.0rc1`.

On 2026-12-26 UTC, [PR #11](https://github.com/qayshp/zink-probe/pull/11)
review found both Surface workers still on RC1 without the new helper. The
tray-only build at `486cb2e` ran as one RC2 process in the signed-in session.
Windows indexed **Zink Probe** in Start. In a separate SSH session the link
launched the verified executable and a second launch exited without a duplicate.
The [tray test](native/Test-SelectTray.ps1) built the menu, matched both tasks
and checked GitHub via the RC1 worker, returning `installed_newer` against RC1.
Queue ports, drivers, configuration hashes, listener PIDs, bridge tasks and
default printer matched before and after. No print, sign-in cycle, manual
menu click or scheduled update run was tested. This was a local tray build,
not a published RC2 bundle.

Mac ARM64 review of `bb234dd` passed native capture for both layouts and
both cancellation cases without Bluetooth. At `4fecad9`, the Python 3.14
suite passed 787 tests with three OS-specific skips. Regression cases include
a stalled PPD query and an installed wheel under another project's directory.

## Reproducible evidence without paper

| Date | Method, revision and coverage |
| --- | --- |
| 2026-12-13 | Clean macOS ARM64 Python 3.14.8 environment, `f12f2d8` with `images,dev`. [Baseline](CONTRIBUTING.md#paperless-baseline) passed including prerequisites, lint, simulated JPEG match and one print start. 772 pytest cases passed, four optional OS/binding checks skipped. [Research tests](RESEARCH.md#reproduce-without-hardware-or-vendor-files) passed, 26 firmware, 8 renderer, 11 calibration. |
| 2026-12-13 | At the same source, Swift 6.4.2 host tests passed for photo preparation, authorization, Python/Swift upload parity, the coordinator and [BLE transfer and interruption](ios/ble-submission-tests/README.md) with both the default and pilot gates. No simulator or physical trial in this review. |
| 2026-12-03 | [Portable core](https://github.com/qayshp/zink-probe/actions/runs/47072098054) at `f12f2d8` passed on macOS, Linux and Windows with Python 3.11 and 3.14. |
| 2026-12-02 UTC | [Native queue](https://github.com/qayshp/zink-probe/actions/runs/46995843564) at `390adf5` passed six hosted jobs, including Windows setup, Ubuntu activation and Debian CUPS checks. [iOS build and Pilot simulator UI](https://github.com/qayshp/zink-probe/actions/runs/46834488399) passed at `5e9ed3c`. The `ios/` tree was unchanged through `f12f2d8`. |

For earlier evidence see [research by question](RESEARCH.md). Tests of captured
files or simulated replies cannot establish hardware compatibility. A status
response cannot validate image transfer. Keep operator observations separate
from trace-backed conclusions.

### Next-launch update and publication rehearsal

On 2026-12-27 Pacific time, development version `0.1.0rc3` based on
`7ab47d3` passed isolated tests on Apple Silicon. An independently built
replacement worker used a temporary RC2 worker's Python and Pillow. With
the public RC2 Mac bridge it captured both layouts at Normal and High,
refused two copies and passed both cancellation checks. The old RC2 worker
remained usable. Separate trials with the published RC1 and RC2 packages
used temporary Mac and Linux service templates on macOS, simulated service
managers and CUPS responses, and real worker preparation. A repeated check
kept the newly configured paths.

The [Windows CI job at b6c0ee5](https://github.com/qayshp/zink-probe/actions/runs/52192135922/job/161394111279)
passed on the same date. Its disposable capture installation used simulated
older worker metadata, injected a task-switch failure, checked restoration,
then restarted the upgraded task and captured again with its old receipts
intact. This exercises Task Scheduler on a runner. A normal Surface sign-in
and an upgrade between two distinct published Windows builds remain untested.

The [offline release tests](tests/test_release_desktop.py) simulate GitHub
draft and publication responses. The [update tests](tests/test_queue_upgrade.py)
exercise partial progress, contention and failed verification. Check the
[Actions runs](https://github.com/qayshp/zink-probe/actions) for the build SHA.
These tests did not update a user's services or authorize a public release.
Next verify real session reloads and check a capture and recovery on disposable
installs. Printer transport, live submission and durable job handling are
unchanged. No sheet or physical device was used.
