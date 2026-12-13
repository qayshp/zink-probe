# Install and make your first HP Sprocket Select print

Start here for the **HP Sprocket Select**. The software is still a pilot.
Choose your platform, check the printer, and preview one photo before sending it.

## Choose your platform

| Platform | Start here | Evidence to date |
| --- | --- | --- |
| **Windows** | [Install a capture queue, then activate File → Print](WINDOWS_PRINT_QUEUE.md#installation-and-capture-first-validation) | A photo printed from the Windows dialog using the live Borderless queue. The Preserve edges queue passed a previous Windows spooler capture. RC1 captured through private loopback IPP on Surface. |
| **macOS** | [Use the desktop CLI](#use-the-cli-on-macos-or-linux) or [set up a capture-only Print-dialog queue](MACOS_PRINT_QUEUE.md) | The CLI adapter passed read-only printer checks and simulation. Both RC1 layouts passed through system CUPS using `lp`. Capture from an ordinary app's Print dialog remains unverified. |
| **Linux** | [Use the desktop CLI](#use-the-cli-on-macos-or-linux) or [set up a capture-only CUPS queue](LINUX_PRINT_QUEUE.md) | The adapter passed read-only checks, with later connection timeouts on the same host. RC1 captured single pages and surfaced a two-page rejection through private CUPS on ColorBerry. A physical print through either Linux path is unverified. |
| **iPhone** | [Build and sign Select Probe, then share one image from Photos](ios/README.md#print-one-photo-from-photos) | A user reported a physical print with the development-signed External Accessory app. The separate [BLE Pilot](ios/BLEOnlyProbe/README.md#one-sheet-ble-pilot) has passed phone-to-printer readiness checks and simulated prints. A physical BLE print is unverified. |
| **Android** | [Use the official HP Sprocket app](https://play.google.com/store/apps/details?id=com.hp.impulse.sprocket) | Zink Probe has no Android app. The official app opened shared images after one-time terms acceptance in [two Android emulator trials](ANDROID_SHARING.md). |

Windows requires Python, an administrator for queue installation, and a private
printer identity before live activation. On iPhone, you currently need a Mac
with Xcode and a development-signed build. There is no App Store install for
this project. See [Apple's device setup guide](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices).

Already installed an early Windows build? Check the
[existing task and mode](WINDOWS_PRINT_QUEUE.md#upgrade-existing-console-window-queues)
before following new capture setup instructions.

The desktop development build adds a [single Windows tray icon](WINDOWS_PRINT_QUEUE.md#using-the-tray-icon)
and [optional on-demand capture queues for macOS and Linux](POSIX_PRINT_QUEUE.md#run-a-capture-queue-on-demand).
Use a current Native IPP queue build for those features. RC1 predates them.

## Get the desktop build

Install [Python 3.11 or newer](https://www.python.org/downloads/). Check the
version of the interpreter you will use below before creating the virtual
environment. A Mac's `/usr/bin/python3` may still be Python 3.9. If your
`python3` is older than 3.11, use the full path or versioned command for the
newer interpreter, such as `python3.14`. Create a fresh virtual environment
if an earlier attempt used the older interpreter.
From the source checkout or staged setup archive, run
`python3 native/desktop_preflight.py` (Windows `py -3 native/desktop_preflight.py`)
before installing. See [Downloads and setup checks](DOWNLOADS.md).

Start with the [published `v0.1.0rc1` release](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc1)
or a newer version from [GitHub Releases](https://github.com/qayshp/zink-probe/releases).
For a command-line install download the portable wheel. The Windows queue
setup ZIP includes its own wheel. For macOS/Linux queues get the matching
bridge, setup bundle and wheel. The [download guide](DOWNLOADS.md#choose-your-files)
lists the files, including temporary development artifacts. If a build has
expired, follow the [source installation](UNIFIED_CLI.md#install).

In a terminal in the folder containing the downloaded wheel, use the file's
actual name if the version differs from the examples.

**macOS**

```sh
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "./zink_probe-0.1.0rc1-py3-none-any.whl[images,macos]"
zink --help
```

**Linux**

```sh
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "./zink_probe-0.1.0rc1-py3-none-any.whl[images,linux]"
zink --help
```

Linux may require your distribution's Python venv package. Real printing also
requires a working BlueZ system service, a powered Bluetooth adapter, and an
existing pairing. See [Linux requirements](LINUX_ADAPTER.md).

**Windows PowerShell, for the optional CLI**

```powershell
py -3 --version
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".\zink_probe-0.1.0rc1-py3-none-any.whl[images]"
.\.venv\Scripts\zink.exe --help
```

If the Python launcher `py` is unavailable, use the installed Python 3.11+
interpreter. In the examples below, use `.\.venv\Scripts\zink.exe` in place
of `zink` if your PowerShell environment is not activated. The
[Windows queue installer](WINDOWS_PRINT_QUEUE.md#installation-and-capture-first-validation)
creates its own separate environment.

Automatic desktop updates are opt-in. A standalone CLI can install its own
updates. A Print-dialog queue can stage a package for you to install while idle.
Select the candidate channel to receive prereleases. [Update instructions](UNIFIED_CLI.md#desktop-updates) ·
[RC1 clean-install results](DESKTOP_RELEASE_VALIDATION.md)

## Try the desktop workflow without paper

Work in a private folder outside source control. Plans, previews, profiles
and traces can contain your photo and printer identity. Replace `my-photo.jpg`
with a photo you can safely keep there. Use a new output name on subsequent runs.

```sh
zink prepare "my-photo.jpg" preview --mode preserve-edges
zink plan preview simulated-job --simulated
zink show simulated-job
```

Stop on any error. Check for `"simulated": true` before running

```sh
zink submit simulated-job --journal simulated.sqlite
```

Open `preview/preview.html` in your browser to see the approximate safe area.
The **Preserve edges** layout leaves extra room around the photo for the printer's
trim. It may leave white margins. A successful simulation reports
`payload_bytes_match: true` and `print_start_count: 1`. The simulated job never
opens Bluetooth.

## Get the printer identity for desktop printing

Pair the awake printer using the target desktop's Bluetooth settings. The
address required for printing is the printer's **Classic Bluetooth MAC**
(six colon-separated pairs), and the second value is its **32-hex-character
protocol device ID**. These are separate from the operating system's BLE
identifier. Keep both values private.

**Windows and Linux.** List the paired candidates, then replace `PRINTER_MAC`
with the Classic address of the one you want. The output directory must already
exist and `select-printer.json` must be a new file.

```sh
zink enroll --list
zink enroll --address PRINTER_MAC --output select-printer.json
```

Enrollment opens a read-only connection to the selected device and verifies
its model and identity. The resulting private profile also works as
`-DeviceConfig` for the Windows queue installer. If several different devices
look alike, identify the intended one in Bluetooth settings before selecting
it. If the same address appears on multiple radios, add `--adapter hciN` on
Linux or `--adapter RADIO_MAC` on Windows using the adapter in the listing.
If the list is empty, confirm the OS pairing and the computer's Bluetooth
power. For a renamed Select missing from the list, enter the Classic address
from your operating system's Bluetooth tools. See the
[enrollment reference](UNIFIED_CLI.md#enroll-a-select-on-windows-or-linux).

**macOS.** Pair for Classic Bluetooth first. With the macOS extra installed,
run [the diagnostic command](https://github.com/qayshp/zink-probe/blob/main/MACOS_PROBE.md) `zink-probe probe`.
Compare `ble.identity` and `rfcomm.identity` in the result. Both must show the
**same** `bluetooth_mac` and 32-hex-digit `device_id` for your Select before you
use them. Stop if either is missing or differs, even if the command succeeded.
If more than one Select is nearby, use `zink-probe discover` and
`zink-probe probe --ble-id UUID` to select the intended advertisement. The UUID
is only used for that selection. If asked, grant Bluetooth access to the
terminal or Python in **System Settings → Privacy & Security → Bluetooth**.
If the probe cannot connect, wake the printer
and close another app's active printer session before retrying the read.

## Use the CLI on macOS or Linux

The same CLI also works on Windows as an alternative to File → Print.

The following commands work on Windows and Linux with the enrollment profile.
For macOS, replace the entire `--profile select-printer.json` argument with
`--address PRINTER_MAC --device-id DEVICE_ID` for `status` and `--device-id DEVICE_ID`
for `plan`.

```sh
zink status --profile select-printer.json
zink plan preview photo-job --profile select-printer.json --copies 1
zink show photo-job
```

Check for `identity_matched: true`, `print_status: idle`, `queue_status: empty`,
no system flags, and at least 30% battery. Submission checks readiness again
before it starts the job.
Planning creates a **new, real job** from the prepared photo. The next command
sends one print to the printer. On macOS, use `--address PRINTER_MAC` in place
of `--profile select-printer.json` for both `submit` and `reconcile`.

```sh
zink submit photo-job --profile select-printer.json --journal select-jobs.sqlite
```

Use the same journal for subsequent prints on this host. A completed status
is the software's evidence. Check whether exactly one sheet emerged. If the
outcome is uncertain, keep the original job and journal, then check the
result without sending the photo again:

```sh
zink show photo-job --journal select-jobs.sqlite
zink reconcile photo-job --profile select-printer.json --journal select-jobs.sqlite
```

For connection options, output, and error recovery, see the
[desktop CLI reference](UNIFIED_CLI.md).
