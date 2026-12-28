# Windows File → Print → HP Sprocket Select

The first standard Windows queue uses **Microsoft IPP Class Driver**, a local
PAPPL process, and this project's existing Python preparation/job engine. It is
an experimental photo printer integration, not an HP-provided driver. The native
queue process is x64; Windows ARM64 emulation runs it on Surface while Python,
Bluetooth, and Microsoft's print driver remain ARM64 native.

**One real photo printed successfully from Surface's Windows print dialog on
2026-10-25**, at quality 100 / 4:4:4. The user confirmed physical output and a
close preview match with slightly more edge cropping. The engine observed
printing, complete upload acknowledgement, a one-page counter increment and
return to idle. See the [acceptance report](examples/windows-print-queue/FIRST_PRINT.md).

## Installation and capture-first validation

Start with **Windows 11** and **64-bit desktop Python 3.11 or newer**. The
physical Windows spooler checks used an ARM64 Surface with native ARM64 Python
and the x64 bridge running through Windows emulation. Your PowerShell session
also needs `Add-Printer` with the `IppURL` parameter and administrator access
under the Windows account that will print. The installer expects an ASCII
installation path without quotes. [Microsoft IPP command reference](https://learn.microsoft.com/en-us/powershell/module/printmanagement/add-printer?view=windowsserver2025-ps#-ippurl)

### 1. Download and extract Windows setup

Get **zink-windows-setup-x64.zip** from the
[project downloads](DOWNLOADS.md) and extract it completely. The ZIP contains
the native bridge, a matching Python wheel, setup scripts and dependency
notices. Follow the downloads page for Actions artifacts if there is no
release asset. Setup downloads the wheel's image dependency from your
configured Python package index.

### 2. Check and install the capture queue

Open **Windows PowerShell** as administrator under the account that will print.
Change to the extracted folder containing `Install-SelectQueue.ps1`. The printer
can stay off for setup and capture. On an existing installation, first
[check the queue mode and task](#upgrade-existing-console-window-queues).
Port 8631 was used for **live** printing in the original setup.

```powershell
.\Install-SelectQueue.ps1 -Preflight
.\Install-SelectQueue.ps1
```

Preflight checks Python and venv support, the native executable, Windows IPP
commands, install directory permissions and whether the loopback port is
available. It makes no installation changes. If you have several Python
versions, add `-Python 'C:\path\to\python.exe'` to both commands. For source
builds, `-NativeDirectory` and `-Wheel` can point to matching unpackaged files.

Setup creates **HP Sprocket Select (capture)** using **Microsoft IPP Class
Driver**. The queue listens on `127.0.0.1:8631` through the bridge's per-user
logon task. You can close the PowerShell setup window. RC2 provides one notification-area icon for all installed queues. The
published `v0.1.0rc1` bundle still uses console windows.

If PowerShell refuses to load the installer, run `Get-ExecutionPolicy` and
`Get-ExecutionPolicy -List` in that session. An effective policy of
`Restricted` blocks script files, including `-Preflight` and `-PlanOnly`.
The RC1 and RC2 setup scripts are unsigned. If your policy blocks it, you can still
prepare photos and run simulated jobs with the standalone CLI. Use your
organization's approved installation process for queue setup.
[Standalone CLI setup](WINDOWS_ADAPTER.md#installation-and-read-only-use) · [Microsoft PowerShell execution policies](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies)

### 3. Preview a single captured page

```powershell
.\Validate-CaptureQueue.ps1
```

The validator checks the Windows queue's exact IPP address, the process
that owns its loopback listener, and the process's capture configuration.
It sends one synthetic portrait page through the Windows spooler, then reports
that page's preview and receipt paths and confirms the queue is empty. Open the
printed `Preview` path in your image viewer. The receipt reports `captured` and
`bluetooth_opened: false`.

To preview your own photo, choose **HP Sprocket Select (capture)** and use
color, **58 × 87 mm**, one page and one copy. Your files and processing stay on
the computer. `-Test Landscape` runs one synthetic landscape page.
`-Test MultipageRejection` is a developer test that deliberately leaves
failure evidence. Use it on a disposable Windows account or VM with its own
capture installation and pass the matching explicit `-Root` and `-Port`.

### 4. Pair, enroll and enable the live queue

1. Wake the Select and pair it under **Settings → Bluetooth & devices → Add
   device → Bluetooth**. Close other apps connected to the Select before
   enrolling it. [Microsoft Bluetooth pairing guide](https://support.microsoft.com/en-us/windows/hardware/bluetooth/pair-a-bluetooth-device-in-windows)
2. In the same PowerShell window, use the CLI installed with the capture
   bridge. Replace the example address with your Select's address from the
   list. Enrollment verifies the protocol identity and saves it to the named
   private profile.

   ```powershell
   $task = Get-ScheduledTask -TaskName 'ZinkProbe-Select'
   $bin = Split-Path -Parent $task.Actions[0].Execute
   $zink = Join-Path (Split-Path -Parent $bin) 'venv\Scripts\zink.exe'
   $profile = Join-Path $env:LOCALAPPDATA 'ZinkProbe\device.json'
   & $zink enroll --list
   & $zink enroll --address AA:BB:CC:DD:EE:FF --output $profile
   & $zink status --profile $profile
   ```

   Run the readiness check with the printer awake. The engine also checks
   readiness immediately before it sends a job.
   [Windows Bluetooth troubleshooting](WINDOWS_ADAPTER.md#troubleshooting)
3. Explicitly enable the live queue after reviewing the capture preview.

   ```powershell
   .\Install-SelectQueue.ps1 -Mode Live -DeviceConfig $profile -Preflight
   .\Install-SelectQueue.ps1 -Mode Live -DeviceConfig $profile
   ```

The live queue appears as **HP Sprocket Select**. It has its own logon task and
loopback port, `8641` by default. **HP Sprocket Select (capture)** stays
available on port `8631` for paperless previews. Private captures and job
records carry forward when you remove and reinstall a queue using the same
profile and options. For custom ports, pass `-Port` consistently to setup,
validation and removal. If the capture port is custom, also pass it as
`-CapturePort` when enabling Live. Setup submits no print job.

## Using the tray icon

This section requires the post-RC1 windowless build. Check the
[setup bundle](DOWNLOADS.md) and installed tasks before troubleshooting a
missing icon. Each queue still needs its own listener. Installing only the
tray leaves existing console-window listeners unchanged.

Print from **File → Print** as usual. To see both queues, click the printer
icon near the Windows clock. Check **Show hidden icons** if it is tucked away.
For example, Surface used **Borderless - Print** for physical output
and **Preserve edges - Capture only** for local previews. Opening the menu
or inspecting a queue submits no job. The menu lists the layouts and modes you actually
installed, so its entries may differ. Click a queue's **Open print queue** to
see jobs in Windows, or **Printers & scanners** for settings.

The menu shows the running tray **version** (for example `Version 0.1.0rc2`).
A tray-only upgrade leaves queue workers at their existing versions. If the
tray was already running, choose **Quit tray icon** and reopen **Zink Probe**
from Start to load the new version. The update line shows the saved channel
and whether the schedule is on. Newer builds distinguish downloads from
[automatic upgrades for selected capture queues](#automatic-capture-upgrades).
Another line reports the last check, including deferrals and changes configured
for the next launch. This does not report the version of a running listener.

**Check for updates...** calls the lightweight `zink_probe.update_check`
helper in one installed queue's Python environment. With an RC1 worker the
tray calls its existing `updates.check` function directly. Both check the Windows
setup bundle on GitHub without submitting a print job. The check uses the
channel saved for automatic updates. Without a saved schedule, a prerelease build checks the candidate
channel and a stable build checks the stable channel. A message shows the
installed version and whether a newer release is available. The check does
not download or install anything. For automatic downloads, enable
[the schedule below](#stage-windows-setup-updates-automatically).

Setup adds a **Zink Probe** shortcut to the current account's Start Menu. It
starts `zink-tray.exe` when the tray is not running. The tray executable is
stored under `%LOCALAPPDATA%\ZinkProbeTray\<sha256>\`. Each queue's bridge and
Python worker are stored under
`%LOCALAPPDATA%\ZinkProbe\<profile>\<mode>\runtime\<id>\`. Removing the last
Select queue removes the shared tray task and its Start Menu shortcut.
If setup finds a shortcut with a different target or custom arguments, it
stops before replacing it. Check the existing shortcut and rename it if needed.

For a read-only check from the source tree, run
`./native/Test-SelectTray.ps1 -InspectInstalled -CheckRelease` in PowerShell.
This compiles the checkout's tray code, inspects existing tasks and queries
GitHub through an installed worker. It uses the checkout's version. Verify the
running tray version separately. Omit `-CheckRelease` to stay offline.

**Quit tray icon** closes the menu app. Queues continue accepting jobs. The
icon starts again at your next sign-in. To bring it back sooner, open **Zink
Probe** from the Start Menu or run `Install-SelectTray.ps1` again from the new
setup bundle under the same account.
The icon reports the state of each **bridge**. A stopped bridge has a **Start
bridge and process queued jobs** action. Starting a live bridge can process
work already waiting in Windows. The icon does not poll the Bluetooth printer.

The current Windows IPP setup starts a small, windowless listener at sign-in
for each installed queue. Windows contacts that listener to get capabilities,
status and to deliver a job. The image and Bluetooth worker starts when a job
arrives.

Windows 11 24H2 introduced a second route. A packaged Print Support App can
declare both virtual queues and Windows can start its background task for
each print job. Adopting that route would require a new queue package, a
renderer for the document Windows hands it, and verification of the handoff
to the paired Select and its existing job journal. The current release path
uses the proven IPP queues. [Microsoft virtual printer design guide](https://learn.microsoft.com/en-us/windows-hardware/drivers/devapps/print-support-app-v4-design-guide) · [Windows version requirements](https://learn.microsoft.com/en-us/uwp/api/windows.graphics.printing.workflow.printworkflowvirtualprintersession)

### Upgrade existing console-window queues

Use the RC2 **zink-windows-setup-x64.zip** bundle that includes
`Update-SelectBridgeWindow.ps1`. Open PowerShell under the Windows account
that installed the queues. Add the shared tray and Start Menu shortcut, then
inspect the bridge tasks.

```powershell
.\Install-SelectTray.ps1
Get-ScheduledTask -TaskPath '\' -TaskName 'ZinkProbe-Select*' | Select-Object TaskName, State
.\Update-SelectBridgeWindow.ps1 -TaskName 'ZinkProbe-Select' -PlanOnly
.\Update-SelectBridgeWindow.ps1 -TaskName 'ZinkProbe-Select-PreserveEdges' -PlanOnly
```

These two names match the original Surface setup, including its older live
Borderless task. A newer live installation has a task ending in `-Live`. Use
the names reported on your computer and pass your original `-Root` if you
chose a custom location. For each queue that reports `Windowless: False`,
run the same update command without `-PlanOnly`. This stages a matching
bridge and worker for the task's **next start** and preserves the queue, its
port, settings and job history. A console already in use stays open to finish
its work. The next normal sign-in picks up the change. No queue removal or
test print is needed. [Windows task update behavior](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/set-scheduledtask)

On December 3, 2026, the original two Surface queues were switched to the
windowless build from commit `390adf5`. Both new bridge processes answered
read-only IPP queries in the signed-in Windows session. One tray process
recognized both queues and their running tasks. The queue names, ports,
default printer, saved job records and PowerShell policy were preserved.
The check submitted zero jobs. The original task definitions were saved
in the installing user's `%LOCALAPPDATA%\ZinkProbe\startup-backups` directory.

That migration retained a legacy **live** Borderless task named
`ZinkProbe-Select` on port 8631. A fresh installation uses that same
name and port for capture. Verify the actual mode, queue and endpoint
before submitting anything. The migration check did not establish a clean
next sign-in. At a normal sign-in, check for one tray icon, no console windows
and the expected listeners without submitting a job.

## First physical print

1. Load the Select with its photo paper, wake it, and stay signed in on
   Windows under the account that paired it.
2. In your app's **Print** dialog, choose **HP Sprocket Select**. Select
   **58 × 87 mm** (some dialogs display a custom media name), color, one page,
   and one copy. Choose the orientation and fit/fill in the app's preview.
3. Send the job once and wait for the sheet. The recorded first print took
   just under two minutes from the engine's claim to protocol completion.
   If no sheet emerges or Windows reports an error, inspect the private job
   receipt and bridge log before submitting again. See [the first-print timings](examples/windows-print-queue/FIRST_PRINT.md#recorded-transaction)
   and [private records and recovery](#private-records-and-recovery).

The Windows renderer supplies the complete page. The bridge preserves that
layout and resamples it to 768 × 1152 before JPEG encoding. The printer can lose
some content near the edge even if the preview looks complete. An optional
[Preserve edges queue](PRESERVE_EDGES.md#windows-file--print-option) now insets the
whole rendered page on white, while the original queue keeps borderless fill.
That second queue was installed on Surface **in capture mode only** as
**HP Sprocket Select (Preserve edges) (capture)**. Its portrait/landscape Windows
spooler checks passed; see the [installation evidence and previews](examples/windows-preserve-edges/README.md).
It saves prepared pages locally and has not physically printed.

| Standard quality selection | JPEG produced by the worker |
| --- | --- |
| Draft (IPP 3) | quality 85, 4:2:0 |
| Normal (IPP 4, default) | quality 90, 4:2:0 |
| High/Best (IPP 5) | quality 100, 4:4:4 |

Applications differ in which quality controls they expose. The bridge implements
the standard IPP quality attribute; an app that does not send it uses Normal.
These settings change image encoding only. They do not alter heater temperature,
paper speed, firmware LUTs, or firmware color processing. The advertised
600 × 600 DPI is a **Windows page-rendering resolution**, not a claim about the
Select's physical heater grid. The Bluetooth payload is still 768 × 1152.

The user who paired the Select must be logged in. A per-user scheduled task
starts the bridge at logon. The printer must be powered on, nearby, and available
to this host. The bridge listens only on `127.0.0.1`; it is not shared on the LAN,
does not require a firewall exception, and does not change the default printer.

## Supported scope and validation limits

- One page and one copy per job. Multi-page jobs are rejected before **any** page
  is submitted, even when the first raster page was decoded successfully.
- Windows applications can render through the native IPP driver to PWG raster.
  The PAPPL endpoint also accepts JPEG/PNG via its built-in raster filters. It
  does **not** advertise native PDF input; a Windows application renders the PDF.
- Capture mode validates Windows spooling, page geometry and JPEG preparation
  without opening Bluetooth. The differently named capture queue must not be
  mistaken for the live printer.
- Simulated jobs validate complete protocol execution and payload equality.
  Read-only Bluetooth checks validate the real adapter separately. One physical
  photo through this Windows queue has now passed with user confirmation;
  interrupted printing, cancellation and paper-out behavior remain unvalidated.
  The installed Surface environment's [two-connection read-only follow-up](examples/windows-print-queue/README.md#successful-read-only-hardware-follow-up)
  succeeded on 2026-10-25 after an earlier connection timeout, with an independent
  70-request/70-reply frame audit and unchanged settings/page counters.
- Queue availability describes the local bridge. It is not a continuous live
  battery/paper/temperature reading. Actual identity and readiness are checked
  when a job connects, before any mutating protocol command.
- Cancellation stops the worker while preserving durable claims. Once a device
  has accepted a job it may still print. No software claim guarantees that
  cancellation can retract a physically started sheet.
- A timeout or uncertain result is not retried automatically. Windows reports a
  failed/aborted job; inspect the private result and journal before resubmitting.
  A new Print action creates a new job, so do not blindly repeat it after a
  possible transfer. Claims protect this installation's journal, not independent
  computers or unrelated CLI journals.

### Surface clean-install results for `v0.1.0rc1`

The published bundle passed archive and runtime checksum checks on ARM64
Surface. A fresh virtual environment with native Python 3.12.10 and Pillow
installed the included wheel, created a Preserve Edges preview, and completed
one simulated job with an exact payload match. The x64 bridge captured
synthetic jobs directly over an isolated loopback connection in both layouts
at Normal and High quality. Capture produced four local jobs, rejected a
two-copy request, and opened zero Bluetooth connections.

The Surface session showed `Undefined` at each named execution-policy scope
and an effective `Restricted` policy. The unsigned installer had no
`Zone.Identifier` stream. Preflight for both layouts and the dry-run plan
stopped before setup ran. Read-only inspection of the existing Preserve Edges
capture queue confirmed the private Microsoft IPP Class Driver route to
`127.0.0.1:8632`, zero pending jobs, and zero listeners on that port. The
direct loopback test exercised the bridge without submitting a job through
the Windows spooler. The existing queues and default printer matched the
baseline afterward, and the test consumed zero sheets.

## Optional Preserve edges queue

Add `-PreparationMode PreserveEdges` to the installer arguments to create a
separate **HP Sprocket Select (Preserve edges) (capture)** queue. It uses port 8632
and a separate `preserve-edges` subdirectory/task/runtime, leaving the existing
borderless queue available. `-PlanOnly` previews those choices without changing
the computer. `Validate-CaptureQueue.ps1 -PreparationMode PreserveEdges` selects
that profile for a later explicitly requested capture-only OS spooler check.

Live activation uses the same flag plus `-Mode Live -DeviceConfig ...`; it
requires an existing borderless Live configuration for the same printer so both
layouts share its durable job journal. Do not create independent journals for
two queues targeting the same printer. Detailed placement and preview limitations
are in [Preserve edges](PRESERVE_EDGES.md). The Preserve edges profile was deployed
to Surface in Capture mode on 2026-10-26, keeping the existing live borderless
queue unchanged. Its failed synthetic multi-page queue item was removed after
validation; diagnostic files remain private. Live activation has not been done.

## Private records and recovery

`%LOCALAPPDATA%\ZinkProbe\live` contains:

- `config.json`: expected device identity and Bluetooth endpoint.
- `jobs.sqlite`: the shared durable engine journal for this queue.
- `jobs\<UUID>`: immutable claim, prepared JPEG, decoded preview, separate safe-area PNG, preparation
  manifest, raw protocol trace and result (when the worker finishes).
- `incoming`: temporary raw pages; successful pages are removed after a durable
  receipt is written. Failed/uncertain raster data is retained.
- `spool`: PAPPL queue state and its spool files; `bridge.log` is its diagnostic log.

Image previews and traces remain private and are retained for diagnosis; this
initial implementation has no automatic retention cleanup. Do not erase journals
or failed claims to force retries. Use the existing read-only protocol tools to
check the device and investigate uncertain work first. An aborted job with no
final receipt may mean a stopped worker, not that the printer received nothing.

If the queue is unavailable, check the corresponding task and listener first.
The defaults below are for **new installations**. See the
[legacy exception](#upgrade-existing-console-window-queues) before using
them on an upgraded host. Borderless capture uses `ZinkProbe-Select` and
`8631`. The Preserve edges profiles use `ZinkProbe-Select-PreserveEdges-Live`
and `8642` for live, or `ZinkProbe-Select-PreserveEdges` and `8632` for capture.

```powershell
Get-ScheduledTask -TaskName 'ZinkProbe-Select-Live' | Select-Object TaskName, State
Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 8641 -State Listen
```

If setup fails, review its rollback message. A successful rollback restores the
prior registered queues and tasks. The mode's private directory is retained for
diagnosis and allows a retry with the same settings. If rollback needs
inspection, check the named task, queue and mode-specific `bridge.log` before
retrying.

Remove an idle queue created by this installer from the same elevated Windows
PowerShell window. Select the queue explicitly. If it is the Windows default,
first choose a different default under **Printers & scanners**.

```powershell
.\Remove-SelectQueue.ps1 -Mode Capture
.\Remove-SelectQueue.ps1 -Mode Live    # Only if you want to remove the live queue
```

Add `-PreparationMode PreserveEdges` and any custom `-Root` or `-Port` that
you used at setup. Removal unregisters that queue and its managed task, keeping
private captures and journals. A queue from an older prototype setup may use
the same capture-era task name for Live on port `8631`. The new scripts stop
if ownership differs. Check the existing task before planning a migration.

## Stage Windows setup updates automatically

Run the update helper from the extracted setup bundle with a virtual
environment containing this project's wheel. The daily, opt-in task launches
the environment's `pythonw.exe` as the installing user with limited
privileges, while that user has an interactive Windows session. The candidate
channel includes prereleases. [Microsoft Task Scheduler logon types](https://learn.microsoft.com/en-us/windows/win32/taskschd/principal-logontype)

With RC1, use a manual update check if you want to avoid registering a
schedule. The tray version line and **Check for updates...** action need a
post-RC1 setup bundle. Surface reproduced a task removal issue described below.

```powershell
.\.venv\Scripts\python.exe .\schedule_queue_updates.py enable --channel candidate
.\.venv\Scripts\python.exe .\schedule_queue_updates.py status
.\.venv\Scripts\python.exe .\schedule_queue_updates.py run
```

Pass `--installed-version` if you know the currently installed setup version.
The helper verifies and saves the complete Windows setup archive in the
reported data directory’s `staged/<version>` folder. `status` displays the
saved `channel` and `installed_version` and the last result, and `run` checks
immediately. The tray menu reads the same saved schedule and last result. Its
**Check for updates...** action uses the installed tray version and saved
channel. The default schedule only downloads packages. The installer will
refuse to overwrite an existing queue. When its ownership check passes,
`disable` removes the update-only task and keeps the staged archives.

### Automatic capture upgrades

With the **post-RC2** helper, opt in individually for current-user capture
queues installed under the default root. Live queues, legacy shared workers
and the shared tray are excluded. Use the **worker's** installed version
from its Python environment, not the tray version. For example, run
`& 'C:\path\to\venv\Scripts\python.exe' -I -m pip show zink-probe` using the
first quoted argument of the capture task's action.

From the new setup directory, with a separate installed CLI environment,
the following example selects a Preserve edges capture worker at RC2. If a
download schedule already exists, disable it before enabling the new one.

```powershell
.\.venv\Scripts\python.exe .\schedule_queue_updates.py enable --channel candidate --installed-version 0.1.0rc2 --apply-capture preserve-edges
.\.venv\Scripts\python.exe .\schedule_queue_updates.py status
```

Add `--apply-capture fill` to include a Borderless capture worker at the same
version. A legacy **live** task named `ZinkProbe-Select` is still live even
on port 8631. The upgrade helper rejects it. Keep the existing PowerShell
policy and user privileges. If local policy or task permissions block the
update, inspect `last_queue_check` in the status report.

On a newer release the helper checks the task owner, capture settings,
registered loopback endpoint, worker version, idle spool and listener.
It builds a separate runtime using the matching wheel and existing Pillow,
verifies it, then changes only the task's **next** launch. The current
listener continues to run. A normal sign-in activates the new worker and
bridge. After an interrupted switch, a retry checks the registered runtime
against the staged file hashes before accepting a matching worker version.
`next_launch` means the change was configured. `deferred` means at
least one layout needs another check. Inspect `capture_versions` for partial
success. Use `Validate-CaptureQueue.ps1 -CheckOnly` with the corresponding
layout and port after sign-in to check routing without submitting a page.

If the task switch fails, the helper attempts to restore its prior action
when the task still matches the attempted update. It keeps the previous
runtime and records the previous action in the new runtime's
`previous-action.json`. A failure at the next sign-in requires inspection.
Disable the update schedule and compare the registered action and saved
configuration hash to that record before restoring the old action in Task
Scheduler. Keep the jobs, configuration, and both runtime directories.
Disabling updates does not undo a configured task change.

### Earlier Windows update checks

**RC1 results on Surface.** A direct queue update check downloaded the
published Windows setup ZIP, and a repeat verified the staged copy and
reported `already_staged`. The standalone CLI updater recorded `up_to_date`
when invoked directly through `python.exe` and windowless `pythonw.exe`.
A temporary task for the standalone CLI registered with the expected command
and reported a fresh run time and exit code 0. The environment recorded zero
update attempts in that test. Surface had no interactive session for the
test account, so scheduled update execution remains unverified there.

**RC1 task removal.** Windows returned a short account name for the temporary
task's principal. The name resolved to the correct security identifier (SID).
`disable --target cli` compared the raw name against the qualified name or SID
and refused removal. The test removed its temporary task after checking its
name, command, and resolved SID. For a manual queue update without a schedule,
use `update check` or `update download` with `--target windows-setup` and
`--channel candidate` in the standalone CLI. [CLI update commands](UNIFIED_CLI.md#desktop-updates)

**After RC1.** The [updated scheduler](native/schedule_queue_updates.py)
resolves a short or qualified account name to a SID before comparison, as
the [bridge migration](native/Update-SelectBridgeWindow.ps1) does. It accepts
the current account's SID directly. An unknown or different owner, changed
logon type or privilege level, changed action, extra action or running check
blocks removal. Keep the task and saved configuration together when investigating
a refusal.

If RC1 left the task registered, use the newer helper from a source checkout
under the same Windows account. From the repository root run
`python native/schedule_queue_updates.py disable --target cli` for the CLI
schedule or substitute `--target queue` for staged downloads. Follow the
[separate CLI opt-out](UNIFIED_CLI.md#automatic-updates-for-a-standalone-cli)
to turn off automatic installation. Updating the wheel alone does not replace
the script in an extracted setup bundle.

**Surface verification, 2026-12-13.** On Windows 11 ARM64 with Python 3.12.10,
the [regression test](tests/test_queue_update_scheduler.py) failed on the short
name at `2b67c33` and passed with scheduler Git blob `7cfed21c59de`.
Run `python -m pytest -q tests/test_queue_update_scheduler.py` on Windows to
exercise real account resolution with simulated task commands. A separate
live check registered a unique temporary CLI task with a no-op Python action.
Windows returned a short name. Mismatched arguments blocked removal, then
the matching request removed only that task. The two Sprocket printer
names, ports, drivers, job counts and exported Zink Probe task definitions
matched before and after. No scheduled update or print was run.

## Implementation and reproducibility

[`native/select-app.c`](native/select-app.c) supplies PAPPL's raster callbacks.
It buffers an entire bounded page (maximum 4096 on either axis), requires an exact
8-bit chunky sRGB raster, and dispatches the worker only after successful end of
the whole job. It has no raw printer-byte path. The worker is a fresh Python
process, which also accommodates macOS's main-thread IOBluetooth requirements.
[`ipp_worker.py`](src/zink_probe/ipp_worker.py) validates the private input location,
dimensions, 2:3 page ratio and complete byte count; prepares the image through the
existing API; and calls the existing durable engine. Capture mode exits before
constructing a transport.

The native workflow builds PAPPL commit
`02050bdbd4b3e610180c0433f47b7bf2c4569e44` with its pinned Windows NuGet dependencies.
[`patch_pappl.py`](native/patch_pappl.py) applies three exact-source replacements
to make IPP copy advertising/defaults/validation honor `copies_supported` instead
of hardcoding 999. It fails if the pinned source changes. The separate reference
PAPPL checkout is untouched. The pinned JPEG package uses v142 import-library
paths; the build explicitly selects those ABI-compatible imports under v143.

The workflow runs a real loopback IPP capture test for Normal and High JPEG jobs in both layouts,
checks media/copy/format capabilities, and rejects two copies. Portable worker
tests run with the existing macOS/Linux/Windows matrix. Surface's actual Windows
spooler test is separate from that CI evidence.

## macOS and Linux foundation

The [macOS and Linux builds](POSIX_PRINT_QUEUE.md) share the IPP frontend and
Python worker. Both have capture-only CUPS installers and optional socket
activation in RC2. See [macOS capture](MACOS_PRINT_QUEUE.md)
and [Linux capture](LINUX_PRINT_QUEUE.md) for OS-specific checks and remaining
failure and recovery cases. Windows live acceptance does not establish live
support through either CUPS queue.
