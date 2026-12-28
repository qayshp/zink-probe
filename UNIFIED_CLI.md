# Unified Select CLI

`zink` joins offline preparation and the portable single-job engine to the
macOS, Linux and Windows RFCOMM adapters. Python 3.11+ is required. This is a
command-line backend, not an installed OS print queue.

## Install

For the downloadable wheel and a complete preview-to-print example, use the
[first-print guide](FIRST_PRINT.md). For a source install, open the repository
folder after cloning it or choosing **Code → Download ZIP** and extracting it.
[Repository source](https://github.com/qayshp/zink-probe)

On macOS or Linux, check that `python3 --version` is 3.11 or later (use the
versioned executable if needed), then run `python3 -m venv .venv` and
`source .venv/bin/activate`. On Windows PowerShell, check
`py -3 --version`, run `py -3 -m venv .venv`, and use
`.\.venv\Scripts\python.exe` in place of `python` below if your environment
is not activated. Run the install command for your host.

| Host | Command |
| --- | --- |
| macOS | `python -m pip install -e ".[images,macos]"` |
| Linux with BlueZ | `python -m pip install -e ".[images,linux]"` |
| Windows 64-bit x64/ARM64 | `python -m pip install -e ".[images]"` |
| Offline work on any of the three | `python -m pip install -e ".[images]"` |

Use `zink --help` or `python -m zink_probe.unified_cli --help`. Previous
`zink-prepare`, `zink-simulate`, `zink-*-check` and diagnostic `zink-probe`
commands remain supported. Native libraries load only for the selected adapter;
help and simulation do not load or open Bluetooth. Planning/submission require
Pillow to decode-check JPEGs; read-only status does not need Pillow.

## Commands

| Command | Purpose | Printer access |
| --- | --- | --- |
| `prepare INPUT BUNDLE` | EXIF/sRGB, fill/fit/preserve-edges, JPEG and safe-area previews | None |
| `enroll --list` | List likely Select candidates from the Windows or Linux pairing cache | None |
| `enroll --address MAC --output FILE` | Verify one selected printer and save a private profile on Windows or Linux | Read-only |
| `plan BUNDLE JOB --profile FILE` | Snapshot the JPEG and bind the printer, name, copies and stable UUID | None |
| `show JOB [--journal FILE]` | Validate job; display optional journal record | None |
| `status --profile FILE` | Identity, firmware, battery, status, queue, config and counters | Read-only |
| `submit JOB --profile FILE --journal FILE` | Preflight, allocate, upload and observe this one job | **Prints for a real plan** |
| `reconcile JOB --profile FILE --journal FILE` | Observe an already attempted job without resending | Read-only |
| `update check`, `update download DIR`, `update install` | Check for a release, download a verified file or update the CLI virtual environment | None |

Status and reconciliation enforce the diagnostic request allowlist before I/O.
Status defaults to one fresh connection; `--sessions 2` or `3` adds checks with
two-second gaps, stopping at the first failure. Configuration and counters must
remain unchanged. JSON includes status/battery, queue, firmware and counters;
the private trace retains full identity, capability and configuration replies.

## Enroll a Select on Windows or Linux

For real jobs, work in a private directory outside the checkout. The sample
paths for profiles, photos, plans and journals are relative to that directory.

Pair the awake Select in the desktop's Bluetooth settings, then run
`zink enroll --list`. The list contains locally cached paired candidates whose
names match a Select. It includes their Classic address and local adapter for
selection. Figure out which entry belongs to the printer you intend to use and
pass its address explicitly. If a renamed printer is missing from the list,
use its Classic address from the OS Bluetooth tools. If the same printer is
paired through two adapters, add `--adapter hciN` on Linux or `--adapter RADIO_MAC`
on Windows. Add the same argument when enrolling the chosen address.

```sh
zink enroll --list
zink enroll --address PRINTER_MAC --output select-printer.json
zink status --profile select-printer.json
```

Enrollment opens one bounded RFCOMM session, verifies the Select model and
matches the printer-reported Bluetooth address to the selected pairing. It
saves the canonical 16-byte protocol device ID with the paired address, platform,
and any explicitly selected adapter. The output directory must already exist.
The new file is private and can be passed to the Windows queue installer as
`-DeviceConfig`. Enrollment writes no raw trace. Choose a new path to enroll
again. For a failed connection, wake the printer, bring it nearby, and check
Bluetooth power and pairing in the operating system before retrying explicitly.

On macOS, obtain both identifiers through the [read-only discovery probe](FIRST_PRINT.md#get-the-printer-identity-for-desktop-printing).
The manual CLI route remains available on each platform. For real commands
that use separate identifiers, `--transport auto` chooses this host's native
adapter, and `--adapter` optionally selects Linux `hciN` or a Windows local-radio MAC.
Explicit `macos`, `linux`, or `windows` must match the running OS.

## Entirely offline example

Run from the repository root with the virtual environment activated.
The [example image](examples/image-preparation/source.png) comes with the
source checkout. In a setup ZIP, substitute a local test image. Use fresh
output names, stop on any failure and keep the `--simulated` and
`--transport simulated` options shown. This path uses no Bluetooth.

```sh
zink prepare examples/image-preparation/source.png prepared-photo --mode fill
zink plan prepared-photo simulated-job --simulated
zink status --transport simulated
zink submit simulated-job --journal simulated-jobs.sqlite
zink show simulated-job --journal simulated-jobs.sqlite
zink reconcile simulated-job --journal simulated-jobs.sqlite
```

Open `prepared-photo/preview.html` before planning. Successful simulated
submission reports `payload_bytes_match: true` and `print_start_count: 1`.
Repeating submission of **this simulated plan with the same journal**
exits with code 1 and `SubmissionBlocked` before opening a connection. The terminal
reconciliation above reads the saved completed record locally.

## Real job workflow

On Windows and Linux, use the profile saved during enrollment. Status reads
the paired printer again. The remaining commands in this block work offline.

```sh
zink status --profile select-printer.json
zink prepare photo.jpg prepared-photo --mode preserve-edges --quality 100 --subsampling 4:4:4
zink plan prepared-photo photo-job --profile select-printer.json --name PHOTO --copies 1 --allow-alternative-sampling
zink show photo-job
```

**This next command prints.** Use it only when ready to spend the selected sheets:

```sh
zink submit photo-job --profile select-printer.json --journal select-jobs.sqlite
```

Keep and reuse that journal for this printer. If the outcome is uncertain:

```sh
zink show photo-job --journal select-jobs.sqlite
zink reconcile photo-job --profile select-printer.json --journal select-jobs.sqlite
```

For the manual route on macOS, [compare both transport identities](FIRST_PRINT.md#get-the-printer-identity-for-desktop-printing)
first. With verified identifiers, replace `--profile select-printer.json` with `--address PRINTER_MAC --device-id PROTOCOL_DEVICE_ID`
for `status`, `--device-id PROTOCOL_DEVICE_ID` for `plan`, and
`--address PRINTER_MAC` for `submit` and `reconcile`. Live preflight uses the
device ID from the saved plan and verifies it at connection time.

Preparation defaults remain quality 90, baseline JPEG, optimized Huffman and
4:2:0. Alternate 4:2:2/4:4:4 sampling needs explicit opt-in when planning.
Quality 100 / 4:4:4 worked in [CAL-03](experiments/calibration/CAL03_PRINT.md)
and the [first Windows queue print](examples/windows-print-queue/FIRST_PRINT.md).
Those jobs demonstrate acceptance on the tested Select. The visual benefit
remains unmeasured. JPEG bytes transfer unchanged.
No PhotoFix, thermal compensation, sharpening, speed or heater controls are added.

## Persistence and recovery

Plans contain `image.jpg` and `job.json`. The checksummed intent binds a
canonical UUID, printer identity, real/simulated mode, copies, name, JPEG hash,
size, header properties and declared encoder quality. Bundle hash/size and
encoding metadata are checked first. Creating/loading a plan parses headers
and fully decodes the image; this does not guarantee rejection of every possible
entropy error by the decoder. Encoder quality is declared metadata, not inferred.
Planning/submission never re-encode. New directories are required; later edits
to the source bundle cannot change the planned JPEG.

Checksums detect mistakes, not a hostile author rewriting checksums too. Keep
plans and journals trusted; do not edit them to force retries. A simulated plan
cannot select a native adapter or Bluetooth address. A real plan cannot switch
to simulation at submission: create a separate simulation-only plan.

The same local ID is never reallocated within a journal. An unresolved printer
claim blocks different plans too; the engine's atomic SQLite claim still guards
races after the CLI's early check. A possibly sent mutation followed by timeout,
lost reply or cancellation records uncertainty and closes the owned connection.
There is no automatic retry, reconnect, upload resume, cancel or force-clear.
Creating a new plan is an intentional new job, not recovery. Independent journals
on other computers do **not** provide cross-host duplicate prevention. Coordinate
printer ownership and retain the original journal when changing hosts.

`--timeout` bounds each exchange (15 seconds by default);
`--observation-timeout` bounds completion observation (180 seconds);
`--operation-timeout` bounds open/preflight/upload/observation together (300
seconds). Values must be finite, positive and at most 300. Status has its own
`--session-timeout` (90 seconds). A hung synchronous OS call can exceed Python's
deadline. Interrupts retain pending state. If the allocation reply was lost,
read-only reconciliation may remain uncertain because the remote job ID is
unknown. A page-counter guess does not clear that claim.

`completed` is conservative protocol evidence, not visual confirmation of a
sheet: `physical_ejection_confirmed` stays false. A close error is surfaced even
after established protocol completion.

## Desktop updates

Update commands contact the public GitHub Releases API. The check reports the
current CLI version and whether a newer matching asset is available. The
download verifies the asset size and SHA-256 from GitHub before saving it.
The destination must already exist. [GitHub release asset metadata](https://docs.github.com/en/rest/releases/assets)

Desktop update schedules are opt-in and per user. The standalone CLI can
install its own update. Print-dialog queues download a verified package by
default. Optional [next-launch upgrades](#next-launch-capture-upgrades) apply
only to selected capture queues. Both use the same release channels.

| Platform | Daily schedule | Package staged for the Print-dialog queue |
| --- | --- | --- |
| macOS | `launchd` LaunchAgent in the logged-in user's session | Matching macOS native bridge archive |
| Windows | Task Scheduler runs windowless `pythonw.exe` in the signed-in user's session | Complete Windows setup ZIP |
| Linux | `systemd` user timer | Matching Linux native bridge archive, including the Debian 12 ARM64 build |

See [RC1 clean-install validation](DESKTOP_RELEASE_VALIDATION.md) for the
tested hosts and the remaining Windows scheduler checks. On Windows, the tray
menu shows the installed version and automatic-update state. Its **Check for
updates...** action runs the lightweight `python -I -m zink_probe.update_check`
helper from an installed queue worker. The wheel includes this helper, which
reports the Windows setup release check without loading the full CLI.
[Windows tray menu](WINDOWS_PRINT_QUEUE.md#using-the-tray-icon)

```sh
zink update check
zink update download .
python -m zink_probe.unified_cli update install --channel candidate
```

The default channel accepts stable releases. Add `--channel candidate` to
check, download, or install a release candidate. The candidate channel also
offers newer stable releases. An installed version is never downgraded.
Run the install command from the CLI's activated virtual environment. The
explicit install uses the verified wheel and the environment's current
dependencies. On Windows, use the `python -m` invocation so the running
`zink.exe` launcher does not hold the file that pip needs to replace.

### Automatic updates for a standalone CLI

Use a dedicated, non-editable wheel environment. Run these commands from
the source checkout or extracted desktop setup bundle. On Windows, first
review the [RC1 removal issue and updated helper](WINDOWS_PRINT_QUEUE.md#stage-windows-setup-updates-automatically).
Manual checks avoid registering a task.

```sh
python -m zink_probe.unified_cli update auto enable --channel candidate
python native/schedule_queue_updates.py enable --target cli --channel candidate
python -m zink_probe.unified_cli update auto status
```

Use the same channel in both commands. The CLI's own policy determines which
versions it installs. Select `--channel stable` for stable releases only. Each desktop account can
set up one standalone CLI schedule. The scheduled task runs
the same digest-verified installer at most once per day and skips when the
environment is in use. Use a dedicated CLI environment. For a Print-dialog
queue, use the native package scheduler below. System, editable, and
queue-managed installs use their own installation path.

To stop automatic CLI updates, run `python -m zink_probe.unified_cli update
auto disable` and `python native/schedule_queue_updates.py disable --target cli`.
On Windows RC1, the first command turns off automatic CLI installation even if
the second leaves the task registered. See the [Windows scheduler ownership
fix and recovery steps](WINDOWS_PRINT_QUEUE.md#stage-windows-setup-updates-automatically).

### Automatic downloads for Print-dialog queues

Use `python native/schedule_queue_updates.py enable --channel candidate`
from a standalone, installed CLI environment to stage a matching native queue
package. This downloads it to a separate directory for later maintenance.
Apply a native update during an idle window using the appropriate queue guide.
`python native/schedule_queue_updates.py status` also shows the saved
`channel` and `installed_version` when a schedule is enabled.

To download the native IPP bridge for the current macOS, Linux, or Windows host,
use `zink update download . --target queue`. On Windows, the complete setup
archive can be requested with `--target windows-setup`, as used by the scheduler.
Add `--installed-version X.Y.Z` when the installed queue package's release
version is known. This saves the archive for inspection and an idle maintenance
window. Queue registration, services, and saved jobs are untouched by the
update command. See the
[macOS/Linux queue guide](POSIX_PRINT_QUEUE.md) and [Windows queue guide](WINDOWS_PRINT_QUEUE.md).

The updater selects the Debian 12 archive on matching Linux ARM64 hosts.
It reports `no_release` when your channel has no published release.
See [the version staging procedure](DOWNLOADS.md#stage-a-version-as-a-maintainer)
for tag and asset names.

### Next-launch capture upgrades

This requires the post-RC2 setup scripts. Existing schedules remain download-only.
Use the [Windows instructions](WINDOWS_PRINT_QUEUE.md#automatic-capture-upgrades)
or [macOS/Linux instructions](POSIX_PRINT_QUEUE.md#apply-a-capture-upgrade-at-the-next-service-load)
for prerequisites, paths, commands and rollback. Add `--apply-capture fill`
or `--apply-capture preserve-edges` to **enable**, together with the actual
`--installed-version` of that layout's worker. Specify both layouts only if
their starting versions match. Never infer the mode from a name or port.
A legacy Windows installation can have a live listener at 8631.

The schedule saves the chosen layouts and a copy of the local maintenance
helpers. It checks those copies before use. Use the new setup archive to
disable and re-enable the schedule to refresh the helpers. Upgrading the
standalone CLI alone leaves them unchanged. Daily checks and explicit
`run` share the same installation policy. For a report without applying
a pending upgrade, use `status`.

| Result | What to expect |
| --- | --- |
| `downloaded` / `already_staged` | Archive available. Ordinary download-only schedules make no service changes. |
| `next_launch` | The selected service definitions reference new runtimes. Existing processes may still use the old version until next login or a full service reload. |
| `deferred` | Inspect the per-layout results. A busy or unrecognized installation keeps its current runtime. An independently successful layout keeps its new one. |
| `busy` / `error` | Another check is running or a verification failed. Inspect the report before intervening. |

`capture_versions` records the versions configured for the **next** launch,
and `installed_version` tracks the oldest of those versions for release lookup.
Even `up_to_date` does not confirm which process is running. A crash between
switching a service and saving its version can be reconciled on the next
check of that release. A different unexpected version requires inspection.

The updater checks GitHub's release digests, builds a separate worker offline
using the installed Pillow files, and tests image encoding before a switch.
If the installed dependencies no longer meet the new wheel's requirements,
use manual maintenance. No automatic Python or system dependency upgrades,
tray replacement, service restart, live worker replacement or job retry occurs.
Keep the previous runtime and recovery files. Disabling the schedule stops
future checks and leaves any configured upgrade in place.

## Output and privacy

Commands emit JSON and help follows argparse conventions. Explicit
`enroll --list` shows cached Bluetooth names and addresses so you can select a
printer. Enrollment results omit the protocol device ID. It stays in the
private profile and subsequent plans and traces. The user-supplied job name
appears in the local job summary.

| Exit | Meaning |
| --- | --- |
| 0 | Operation succeeded; submission/reconciliation established completion |
| 1 | Validation, connection, preflight, rejection or other failure; inspect JSON |
| 2 | Invalid command-line arguments |
| 3 | This attempted job remains unresolved/stopped/uncertain |
| 130 | User interruption; inspect journal before further action |

Status success means a valid snapshot, not necessarily print readiness. `show`
succeeds when inspection succeeds even if the record is uncertain. Refusal when
a *different* job owns the unresolved printer claim returns 1.

Traces default to `logs/<UTC>-zink-<command>-<random>.jsonl`, exclusively created
and immediately flushed. New plans/directories/files request POSIX modes
0700/0600; Windows follows the containing account directory's ACL. Traces can
include identity/configuration data and entire image uploads. Keep plans,
journals and traces private. The enrollment profile requests POSIX mode 0600
or an explicit owner/System ACL on Windows. Existing files are never overwritten.

## Validation boundary

The new tests cover preparation through simulated completion, 90/4:2:0 and
100/4:4:4, exact payload transfer, damaged/changed plans, source independence,
native dispatch without Bluetooth, wrong identity/battery/paused preflight,
connection failures, lost allocation/status replies, cancellation/deadlines,
duplicate/unresolved guards and allowlisted reconciliation. Enrollment tests
cover cached candidate selection, rejection of wrong devices, private profiles
and the live identity recheck with a simulated printer. CI runs the installed
CLI workflow on macOS/Linux/Windows with Python 3.11 and 3.14. Hardware validation
of the underlying CLI adapter for this milestone was read-only. First-use
enrollment on a physical Select remains to be verified on Windows and Linux.
See [recorded software/hardware results and the frame audit](experiments/unified-cli/README.md),
including the unresolved ColorBerry connection timeouts.

See [portable engine](PORTABLE_JOB_ENGINE.md), [preparation](IMAGE_PREPARATION.md),
[macOS](experiments/macos-adapter/README.md), [Linux](LINUX_ADAPTER.md) and
[Windows](WINDOWS_ADAPTER.md) for the underlying contracts and limitations.
