# Linux CUPS capture queue

This queue sends one page from CUPS to a local bridge that saves a prepared
photo and preview. Choose the [direct Bluetooth CLI workflow](UNIFIED_CLI.md#real-job-workflow)
to attempt a physical print on Linux. The current CUPS installer configures
capture only, and physical printing through the Linux adapter remains
unverified.

The original capture path was validated on ColorBerry (Debian 12, ARM64)
with a native build, a systemd user service and a CUPS queue named
**HP_Sprocket_Select_Preserve_Edges_Capture**. See the
[captured previews and recorded validation](examples/linux-print-queue/README.md).

## Clean-install check with v0.1.0rc1

On ColorBerry, the published setup ZIP, portable wheel and Debian 12 ARM64
bridge passed SHA-256 verification. A fresh Python 3.11 environment created
a 768 × 1152 Preserve Edges preview and completed one simulated job with an
exact payload match. Direct loopback IPP passed both layouts and two
cancellation cases. The Linux installer plan displayed the loopback
registration commands without writing a service.

A separate unprivileged CUPS instance used a private Unix socket and one
temporary queue. Portrait and landscape submissions completed through the
CUPS PDF → PWG raster → PAPPL → Python path. Both captures produced High
quality 768 × 1152 JPEGs at 4:4:4 and reported `bluetooth_opened: false`.
The deliberately rejected two-page document had no worker receipt or JPEG.
The temporary processes and queue were removed. The original system queue,
its service and the CUPS default matched their pretest state.

## Important status limitation before live Linux printing

In the original system-queue validation, the frontend recorded the two-page job
as **aborted** (IPP state 8), with no worker claim or JPEG. The original CUPS
queue reported **completed** (state 9, reason `processing-to-stop-point`).
The capture receipt is the authoritative result for the worker.

The [CUPS 2.4.2 IPP backend](https://github.com/OpenPrinting/cups/blob/v2.4.2/backend/ipp.c)
can finish polling a remote aborted job and still return success. The revised
POSIX bridge returns a synchronous IPP error for rejected PWG or Apple raster
input. The new Linux device URI directs CUPS to use a single-document
Print-Job request so it sees that submission error. The validation script
checks both spoolers for correct terminal states and correlates each job name
and ID. This covers explicit raster rejection before a worker runs. Continue
to use the capture receipt for worker and asynchronous failures. Live queues
are outside this milestone.

The rc1 bridge on ColorBerry's private CUPS instance and the Debian 12 ARM64
CI spooler both reported state 9 in CUPS and PAPPL for the one-page captures.
Both reported the two-page check as state 7 (canceled) in CUPS and state 8
(aborted) in PAPPL. The previously installed system queue was outside the rc1
test. [Debian CUPS validation](https://github.com/qayshp/zink-probe/actions/runs/46740218733)

## Install the capture queue

Run from the extracted desktop setup ZIP or project checkout as the user who
will run the capture service. You need Python 3.11 or newer with `venv`, an
active systemd user session and a running CUPS spooler. On Debian and Ubuntu,
the spooler path uses the `cups`, `cups-client` and `cups-filters` packages.
Select the Debian 12 ARM64 archive on that host. The Ubuntu download requires
a newer glibc. The bridge uses its own PAPPL/libcups libraries alongside the
system CUPS spooler. [Native build and download guide](POSIX_PRINT_QUEUE.md)

### Prepare the service

Put the matching wheel beside the extracted setup ZIP's `native` directory
and use its actual filename below. From a source checkout, replace the wheel
installation line with `.venv/bin/python -m pip install '.[images]'`. Set `ZINK_BRIDGE`
to the extracted executable and keep it at a persistent path so the service
can restart after login or a reboot. [Downloads and setup checks](DOWNLOADS.md#check-before-installing)

```sh
ZINK_BRIDGE="/absolute/path/to/extracted/zink-ipp"
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install './zink_probe-0.1.0rc2-py3-none-any.whl[images]'
.venv/bin/python native/desktop_preflight.py --installed --bridge "$ZINK_BRIDGE"
systemctl --user show-environment >/dev/null
lpstat -r

.venv/bin/python native/install_linux_capture.py \
  --binary "$ZINK_BRIDGE" --python "$PWD/.venv/bin/python" --plan-only
```

To start the bridge only when CUPS or an application contacts it, include
`--on-demand` in both the planning and installation commands. This requires
a [compatible bridge](POSIX_PRINT_QUEUE.md#run-a-capture-queue-on-demand).
The plan shows the service and its companion socket unit. systemd enables the
socket in the user session, starts the service on the first connection and
keeps the port available after the bridge exits. Querying printer options in
a print dialog can wake it. At rest, the socket should show `active (listening)`
and the service can show `inactive (dead)`.

Review the plan, then run the same command without `--plan-only`.
The installer defaults to Preserve edges, port 8632, and
`~/.local/share/zink-probe/preserve-edges-capture`. It creates private capture
directories and a `zink-select-preserve-edges-capture.service` under
`~/.config/systemd/user`. It runs as the normal user. The service requests
`NoNewPrivileges` and allows Unix/IP socket families; its capture configuration
contains no device address or identity. It listens only on `127.0.0.1`.

`--plan-only` displays the paths, unit and registration command. The installer
refuses existing data or an existing unit rather than overwriting jobs.
`--layout fill --port 8631` prepares a distinct Borderless capture profile.
ColorBerry validated the Preserve edges profile.

### Register in CUPS

Once the service is running or the on-demand socket is listening, use the
two `lpadmin` commands printed by the installer. Check
`lpstat -v` first for an existing queue with the same name so you only register
a new queue. Add `sudo` if your CUPS setup requires administrator access.
The first command retrieves model capabilities using the plain IPP URI. The
second adds the CUPS backend option and enables the queue. If you previously
installed a capture queue, use the updated bridge on a fresh test instance,
or update the existing capture device URI while it is idle after confirming
it points to your service.
Use the generated command if you chose a different port or layout.
The Debian 12 ARM64 smoke test waits up to 30 seconds for CUPS to load the
PPD after the first command before it runs the second command and submits
jobs. It checks `lpstat -l -p` for the PPD interface and records the result as
`registration_check` in `validation.json`. It also writes
`registration-check.json` for both success and failure. A timeout fails the
test.
[OpenPrinting CUPS administration guide](https://openprinting.github.io/cups/doc/admin.html)

```sh
sudo /usr/sbin/lpadmin -p HP_Sprocket_Select_Preserve_Edges_Capture \
  -v ipp://127.0.0.1:8632/ipp/print -m everywhere \
  -o printer-is-shared=false -o printer-error-policy=abort-job \
  -D 'HP Sprocket Select (Preserve edges) (capture)'
sudo /usr/sbin/lpadmin -p HP_Sprocket_Select_Preserve_Edges_Capture \
  -v 'ipp://127.0.0.1:8632/ipp/print?version=1.0' -E
```

Registration submits no document and does not select a default printer. No
password is handled or stored by the installer. ColorBerry's normal user was
denied registration, so the one queue-registration action was separately
authorized and performed as administrator. The service itself stayed unprivileged.

Keep the service's Linux user logged in for the first capture. The service was
tested across an idle restart on ColorBerry. Behavior after logout depends on
the host's systemd user-session configuration.

## Send a first capture

Run the validation command below to send two synthetic one-page PDFs through
the registered CUPS queue and confirm the expected two-page rejection. The
validator checks that it is using the capture service before submitting any
document. For the Borderless profile, use `--queue
HP_Sprocket_Select_Borderless_Capture`, `--service
zink-select-fill-capture.service`, `--port 8631` and the data path
`~/.local/share/zink-probe/fill-capture`.

```sh
.venv/bin/python native/validate_linux_capture.py \
  --root ~/.local/share/zink-probe/preserve-edges-capture \
  --output logs/linux-cups-validation
```

This generates synthetic portrait, landscape and two-page PDFs, requests the
advertised 58 × 87 mm media and High quality, then submits them through `lp`.
Before submission it verifies capture mode, absence of device identity, the
exact CUPS endpoint, the running service's arguments, and idle queues. Those
guards remain active with Python optimization enabled. Existing completed
captures are retained and counted separately; incomplete worker claims block
the check. Use a new output directory each time.

The validator requests job states explicitly from the frontend and from CUPS,
records both, and fails if a rejection appears completed or adds a worker
receipt.

Under the service's data directory, open `jobs/<id>/preview.png` or
`jobs/<id>/safe-area-preview.png`. The prepared photo is `jobs/<id>/image.jpg`.
Check the validator's `validation.json` for capture receipts and CUPS states.
The violet safe-area guide is never in the JPEG.
The complete rendered page receives the conservative inset; cropping already
performed by the application cannot be undone by the queue. Physical edge
retention has not been validated by this capture test.

The failed two-page job's first decoded raster remains under `incoming` for
diagnosis. No engine journal or protocol frame log was created. Do not turn a
capture directory into a live configuration or replay its existing files.

## Keep the bridge current

The optional [systemd user timer](POSIX_PRINT_QUEUE.md#stage-native-bridge-updates-automatically)
can stage verified Linux bridge archives. The post-RC2 scheduler can also
[prepare a capture upgrade for the next service load](POSIX_PRINT_QUEUE.md#apply-a-capture-upgrade-at-the-next-service-load).
To install standalone CLI updates automatically, use a
separate virtual environment. [Standalone CLI updates](UNIFIED_CLI.md#automatic-updates-for-a-standalone-cli)

In rc1 testing, two temporary systemd user timers ran the shipped native and
CLI updater commands. The native updater downloaded the Debian 12 ARM64
archive and reverified it on a repeat check. A disposable standalone
environment installed the public rc1 wheel from a synthetic older version,
recorded the result, throttled an immediate repeat and accepted opt-out. The
queue worker environment refused standalone automatic installation. Both
timers were removed after the check.

## Service management and remaining work

For an on-demand Preserve edges install, inspect
`systemctl --user status zink-select-preserve-edges-capture.socket`. To
prevent new activations while servicing an idle queue, stop the socket and
the identically named `.service` together. Start the `.socket` to restore
on-demand operation. An install made without `--on-demand` uses the service
alone.

```sh
systemctl --user status zink-select-preserve-edges-capture.service
journalctl --user -u zink-select-preserve-edges-capture.service
lpstat -t
```

The [2026-10-26 ColorBerry report](examples/linux-print-queue/README.md)
(`c2e2e44`) records an idle-service restart that changed the process ID,
preserved all 19 captured and diagnostic files byte-for-byte and retained
terminal job states. No replay was seen during five seconds after restart.
The service was enabled and running and the queue idle at the end of that
test. It predates the revised device URI and socket activation.

On 2026-12-02, [CI at `390adf5`](https://github.com/qayshp/zink-probe/actions/runs/46995843564)
exercised two socket activations on Ubuntu x64 and ARM64. The
[activation test](native/systemd_activation_smoke.py) uses temporary
systemd user units and direct IPP. It checks distinct service invocations,
idle exits, one new receipt per wake and no replay. It bypasses CUPS.
To reproduce on a disposable Linux user session with the source checkout,
matching on-demand bridge and image worker, run
`.venv/bin/python native/systemd_activation_smoke.py "$ZINK_BRIDGE" logs/systemd-activation`.
Use a fresh output path. This test reloads the user service manager and
starts and removes its own temporary units.

Further validation includes actual-spooler cancellation and restart during an
active job. Desktop application UI interaction and physical Linux printing
remain unvalidated.
