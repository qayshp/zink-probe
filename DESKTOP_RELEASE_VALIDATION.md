# Desktop release candidate validation

## RC2 validation

[Desktop RC2](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc2)
was published as a prerelease on 2026-12-26 UTC at `d2d5c1b30462be134ca8c259f2994d13e037c771`.
The [portable](https://github.com/qayshp/zink-probe/actions/runs/51913874148)
and [native](https://github.com/qayshp/zink-probe/actions/runs/51913873193)
runs passed all twelve jobs before [staging](https://github.com/qayshp/zink-probe/actions/runs/51917280347).
The macOS Python 3.14 job required two retries for runner capacity.
The separate [code scan](https://github.com/qayshp/zink-probe/actions/runs/51913873256)
passed five languages. GitHub canceled Swift before runner assignment and
declined a retry of that managed workflow. Swift is outside the desktop assets
and unchanged from the [successful scan at 9cb41b6](https://github.com/qayshp/zink-probe/actions/runs/51910543654).

- **Integrity.** All nine payloads matched manifest sizes and SHA-256 sums.
  Both wheels matched the source modules after line-ending normalization.
  The setup ZIP matched 17 source files. The Windows bundle contained the
  same runtime as the standalone archive. All five POSIX binaries matched
  their build metadata and had executable permissions. All 11 public files,
  including the manifest and checksums, downloaded byte-for-byte as staged.
- **Apple Silicon Mac and ARM64 Surface.** Clean environments with Python
  3.14.8 and 3.12.10 respectively used the portable and Windows-bundled
  wheels. Each passed preparation, one simulated submission with matching
  payload, and private loopback IPP capture in both layouts at Normal and
  High quality. Both rejected two copies. The Mac passed both cancellation
  cases and on-demand planning. Surface's installed queues, listener PIDs,
  bridge tasks and default printer were unchanged. The separate disposable
  [Windows CI install](https://github.com/qayshp/zink-probe/actions/runs/51913873193/job/160505156260)
  exercised the spooler, shortcut, rollback and removal.
- **Linux.** [Debian 12 ARM64 CI](https://github.com/qayshp/zink-probe/actions/runs/51913873193/job/160505155940)
  saw the PPD on its second check (0.262 s). CUPS completed portrait and
  landscape captures and canceled the two-page job. Native Ubuntu x64
  and ARM64 tests passed. No RC2 run on ColorBerry.
- **Public update path.** A disposable installation of the published RC1 CLI
  discovered and installed RC2 on the candidate channel. The Mac query
  selected the Apple Silicon archive. On Surface the manual release check
  selected the Windows setup ZIP for RC1 and reported RC2 current.
  No automatic schedule was changed.

These checks used no paper or physical printer. The [remaining platform
checks](#remaining-checks) still apply. GitHub marked both research alerts
fixed without dismissal. The desktop dependency boundary is described below.

## Pillow dependency review

On 2026-12-26 both Dependabot alerts covered the same
[ImageMath advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9).
PyPI had no patched release yet. The two research requirements now use
[upstream's fix](https://github.com/python-pillow/Pillow/commit/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08)
with an archive digest. The isolated macOS ARM64 build (Python 3.14,
Pillow 13.1.0.dev0, libjpeg-turbo 3.2.0) passed 8 renderer, 4 JPEG and 3
firmware-header unit tests. All 18 host re-encodings of the CAL-03 bitmap
matched the [original hashes and metrics](experiments/jpeg-quality/results.json).
No firmware run or new physical comparison was needed.

RC2's optional desktop image extra still uses published Pillow 13.x wheels.
13.0.0 contains the affected code. The driver does not perform ImageMath
division or modulo. [Preparation](src/zink_probe/images.py) accepts JPEG and
PNG files and rejects signed integer images, covered by
[regression tests](tests/test_images.py). This assessment is specific to this
driver. When a patched release is available, raise the image extra minimum
and replace both research source pins with that release after rechecking
the image fixtures. Preserve the versions in the historical reports.

## RC1 validation

The [published `v0.1.0rc1` candidate](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc1)
was tested from clean environments on December 1, 2026. The release manifest
identifies commit `63f7ba2aa2ca9e0eb3652211dc85e6ce52a782ca`. The downloads used
for each host were checked against the published size and SHA-256. We used
synthetic pages and capture-only configurations, preserved the existing queues
and defaults, and removed the temporary services, queues and update schedules.
No jobs reached the physical printer.

| Host | Clean install and capture | Update check |
| --- | --- | --- |
| macOS 27.2.1, Apple Silicon / Python 3.14.8 | The installed wheel prepared a safe-area preview and ran a simulated job with an exact payload match. Two temporary queues captured Borderless and Preserve edges through the system CUPS spooler using `lp`. Each completed once and produced a 768 × 1152 JPEG at 4:4:4 with High quality. Restarting the idle Preserve edges LaunchAgent preserved the receipt and preview without replay. | A temporary CLI LaunchAgent found RC1 current and throttled the immediate repeat. A separate LaunchAgent staged and verified the Apple Silicon queue archive using an older-version test value. The repeat reported `already_staged`. |
| Surface, Windows 11 ARM64 / Python 3.12.10 | The published Windows bundle's wheel and x64 bridge passed offline preparation, simulated submission, and private loopback IPP capture for both layouts at Normal and High quality. The bridge rejected two copies. | The standalone updater ran when invoked directly with both `python.exe` and `pythonw.exe`. The queue updater verified and staged the full Windows setup ZIP and reported `already_staged` on repeat. A temporary scheduled task registered, but the account had no interactive session for the test, so scheduled execution remains unverified. |
| ColorBerry, Debian 12 ARM64 / Python 3.11.2 | The installed wheel passed preparation and simulation. The native bridge captured both layouts. A private CUPS instance accepted portrait and landscape single-page jobs. CUPS reported the two-page job canceled and PAPPL reported it aborted, with no extra worker or JPEG. | Temporary systemd user timers exercised both update paths. The CLI installed RC1 from a synthetic older version and throttled the repeat. The queue updater verified and staged the Debian 12 ARM64 archive. |

## Build provenance

The release manifest links the successful [portable build](https://github.com/qayshp/zink-probe/actions/runs/46745161048)
and [native build](https://github.com/qayshp/zink-probe/actions/runs/46745160758).
[Staging](https://github.com/qayshp/zink-probe/actions/runs/46747006148)
used the same commit.

On 2026-12-13, all nine payloads matched their sizes and SHA-256 values in
`desktop-release.json` and the digests in `SHA256SUMS`. All 17 entries in
the generic setup ZIP matched files in the tagged source tree byte for byte.
The Windows setup ZIP contains the original console bridge and lacks the tray
installer and migration script. See [post-RC1 changes](STATUS.md).
This was archive inspection only. The clean installs above took place earlier.

There are also failed checks on that SHA. The [tag portable run](https://github.com/qayshp/zink-probe/actions/runs/46747333957),
[tag iOS run](https://github.com/qayshp/zink-probe/actions/runs/46747333874)
and [main code scan](https://github.com/qayshp/zink-probe/actions/runs/46745159714)
show canceled macOS jobs. GitHub reported that the affected jobs could not
acquire hosted runners. Those runs are incomplete. Use the manifest run IDs
when assessing the desktop artifacts.

## Remaining checks

- **macOS.** The system-queue test used `lp`. Print-dialog media and quality
  controls in ordinary apps, system-spooler failure and cancellation, the
  packaged Bluetooth permission path, and a physical print through the queue
  remain unverified. [macOS integration plan](MACOS_INTEGRATION_PLAN.md)
- **Windows.** Surface's `Restricted` PowerShell policy blocked the installer
  plan and preflight. This run left that policy and the existing queue in place.
  The RC1 direct IPP test used a private listener. The earlier
  [Windows spooler and paper test](examples/windows-print-queue/FIRST_PRINT.md)
  remains separate evidence. RC1 also rejected removal of its own update task
  when Windows returned the same account under a different name format. The
  test task was removed after verifying its ownership. See the later
  [source fix and Surface verification](WINDOWS_PRINT_QUEUE.md#stage-windows-setup-updates-automatically).
- **Linux.** The expected rejection status was observed in the private ColorBerry
  spooler. The already installed queue was left in place. Physical printing and
  the status check through the existing system queue remain separate acceptance
  steps. [Linux queue guide](LINUX_PRINT_QUEUE.md) · [CUPS status issue](https://github.com/qayshp/zink-probe/issues/5)

See the [download and setup checks](DOWNLOADS.md) and the
[update instructions](UNIFIED_CLI.md#desktop-updates) for a fresh installation.
