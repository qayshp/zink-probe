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

### 1. Download the three pieces

Choose successful runs for the **same commit** so the bridge, worker, and
installer come from the same build. Sign in to GitHub to download the
artifacts. If they have expired, a project collaborator can build a matching
set. You can [try the desktop simulator](FIRST_PRINT.md#try-the-desktop-workflow-without-paper)
from a source install while waiting for the native download.
[GitHub artifact download guide](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)

| What to get | Where it comes from | What you use locally |
| --- | --- | --- |
| `zink-ipp-windows-x64` | [Native IPP queue workflow](https://github.com/qayshp/zink-probe/actions/workflows/native-queue.yml) | Extract the GitHub download, then extract the inner `zink-ipp-windows-x64.zip`. Use the folder that directly contains `zink-ipp.exe`, its DLLs and `SHA256.json`. Keep the license files with them. |
| `zink-probe-wheel-windows-latest` | [Portable core workflow](https://github.com/qayshp/zink-probe/actions/workflows/ci.yml) | Extract the GitHub download and keep the `.whl` file intact. |
| Matching source | The commit shown in both workflow runs | Download its source ZIP or check out that commit. The ZIP URL is `https://github.com/qayshp/zink-probe/archive/<commit>.zip`. The `native` folder contains the PowerShell installer. |

### 2. Create the capture queue

Open PowerShell **as administrator under the account that will print**, go to
the extracted source folder, and replace the sample paths below. Installation
fetches the wheel's image dependency from the configured Python package index.
The printer can stay off during capture setup.

```powershell
$setup = @{
    NativeDirectory = 'C:\path\to\extracted-runtime'
    Wheel = 'C:\path\to\zink_probe-0.1.0-py3-none-any.whl'
    Python = 'C:\path\to\python.exe'
}
& ($setup.Python) -c "import sys, struct; print(sys.version.split()[0], struct.calcsize('P') * 8)"
(Get-Command Add-Printer).Parameters.ContainsKey('IppURL')
.\native\Install-SelectQueue.ps1 @setup -PlanOnly
```

Look for Python 3.11 or newer with `64`, and `True` from the parameter check.
The plan should name **HP Sprocket Select (capture)** and show the default
port `8631`. `-PlanOnly` shows the proposed layout without checking the files
or installing anything.
Once the paths and plan are right, use the same PowerShell session and run:

```powershell
.\native\Install-SelectQueue.ps1 @setup
Get-Printer -Name 'HP Sprocket Select (capture)' |
    Select-Object Name, DriverName, PortName
```

The queue should use **Microsoft IPP Class Driver**. The installer creates a
private runtime under `%LOCALAPPDATA%\ZinkProbe` and a scheduled task that runs
as the current user at logon. The local bridge listens on `127.0.0.1:8631` by
default.

If PowerShell reports that the downloaded script is unsigned, check the
effective policy with `Get-ExecutionPolicy`. For `RemoteSigned`, Microsoft
documents reviewing the script and its source before using the file's
**Properties → Unblock** control. Follow your organization's signing policy
on managed computers. [Microsoft PowerShell signing guide](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_signing#run-unsigned-scripts-using-the-remotesigned-policy)

### 3. Preview a single captured page

In a photo application, send **one page, one copy** of a test image to **HP
Sprocket Select (capture)**. Use color and **58 × 87 mm** paper in the app's
preview. Find the newest job under `%LOCALAPPDATA%\ZinkProbe\capture\jobs`.
Open `preview.png` and check that `result.json` says `captured` and
`"bluetooth_opened": false`. This stays on the computer and uses no paper.

For additional synthetic tests, `Validate-CaptureQueue.ps1` also checks
landscape and rejection of a two-page job. That last case can leave a failed
capture spooler entry and diagnostic raster in
`capture\incoming`. Use the single-page test above for normal setup. If you ran
the rejection test, resolve its capture-only queue entry and archive the
confirmed failed capture raster before progressing to Live. The installer
also refuses to activate over incomplete capture worker records.
[Capture validation script](native/Validate-CaptureQueue.ps1)

### 4. Pair and verify the printer before enabling Live

1. Wake the Select and pair it under **Settings → Bluetooth & devices → Add
   device → Bluetooth**. Close any other app connected to this printer before
   running the check. [Microsoft Bluetooth pairing guide](https://support.microsoft.com/en-us/windows/hardware/bluetooth/pair-a-bluetooth-device-in-windows)
2. Obtain its trusted Classic Bluetooth address and 32-hex-digit protocol
   device ID. Use an existing private configuration for this exact printer, or
   run the [macOS read-only probe](README.md#discover-and-probe) on the same
   Select. From a successful probe copy `rfcomm.identity.bluetooth_mac` and
   `rfcomm.identity.device_id`. Windows pairing and the Windows check do not
   provision the protocol ID. Keep the capture queue if you have only Windows
   and have not yet obtained those values.
3. Save the two values in a private `device.json` outside the source tree.
   Here is the file format. Replace both example values with your actual ones.

   ```json
   {
     "address": "AA:BB:CC:DD:EE:FF",
     "device_id": "00000000000000000000000000000000"
   }
   ```

4. Use the capture installation's Python environment for one read-only
   connection on Windows. In the elevated session from step 2:

   ```powershell
   $root = Join-Path $env:LOCALAPPDATA 'ZinkProbe'
   $deviceConfig = Join-Path $root 'device.json'  # Or the path where you saved it
   $device = Get-Content -LiteralPath $deviceConfig -Raw | ConvertFrom-Json
   $checkLog = Join-Path $root "check-before-live-$([guid]::NewGuid()).jsonl"
   & (Join-Path $root 'venv\Scripts\python.exe') -m zink_probe.jobs.windows_probe `
       --address $device.address --device-id $device.device_id --sessions 1 --log $checkLog
   ```

   Look for `"ok": true`, `"identity_matched": true`, and a status reporting
   `"print_status": "idle"`, `"queue_status": "empty"`, zero system flags, and
   at least 30% battery. The live job checks readiness again just before
   submission. [Windows connection troubleshooting](WINDOWS_ADAPTER.md#troubleshooting)

5. Finish any pending capture and confirm the capture queue is empty. Rerun the
   installer with the same `$setup` and private configuration:

   ```powershell
   Get-PrintJob -PrinterName 'HP Sprocket Select (capture)'
   ```

   When that command returns an empty list, run:

   ```powershell
   .\native\Install-SelectQueue.ps1 @setup -Mode Live -DeviceConfig $deviceConfig
   Get-Printer -Name 'HP Sprocket Select' | Select-Object Name, DriverName
   ```

Live activation stops the capture task, creates a fresh `live` data directory,
and renames the empty capture queue to **HP Sprocket Select**. Your capture
files remain available in the capture directory. The installer submits no job.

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
That second queue is now installed on Surface **in capture mode only** as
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

If the queue is unavailable, check the local task and listener first. The
commands below use the default borderless profile and port. For Preserve edges,
use `ZinkProbe-Select-PreserveEdges` and `8632`.

```powershell
Get-ScheduledTask -TaskName 'ZinkProbe-Select' | Select-Object TaskName, State
Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 8631 -State Listen
```

If installation stopped partway, preserve the existing folders and inspect
the current task, queue and mode-specific `bridge.log` before proceeding. A
queue that appears in Windows can still have a stopped bridge or an unavailable
Bluetooth printer.

The scheduled task is **ZinkProbe-Select**. To remove the integration while idle,
remove the named Windows printer, stop/unregister that task, and retain the private
directory until every outstanding device job is understood. No Bluetooth pairing
needs to be removed. The installer deliberately refuses to overwrite an existing
mode's data directory; upgrades must preserve journals and stop the idle bridge
before replacing its binaries.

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

The [native macOS/Linux build and capture tests](POSIX_PRINT_QUEUE.md) now use
the same IPP frontend, preparation and job engine. Both platform builds pass
loopback raster/preparation and cancellation tests. Next install the correct
user service and register a local IPP queue with macOS's print system. A subsequent
[Linux capture milestone](LINUX_PRINT_QUEUE.md) now installs a user service and
CUPS queue on ColorBerry, with actual PDF captures and restart checks. Its
documented failure-status mismatch must be resolved before live Linux printing.
Validate remaining OS behavior and recovery before a separately authorized sheet.
Linux uses BlueZ; macOS uses its existing IOBluetooth/PyObjC backend.
