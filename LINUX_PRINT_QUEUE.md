# Linux CUPS capture queue

This queue sends one page from CUPS to a local bridge that saves a prepared
photo and preview. Choose the [direct Bluetooth CLI workflow](UNIFIED_CLI.md#real-job-workflow)
to attempt a physical print on Linux. The current CUPS installer configures
capture only, and physical printing through the Linux adapter remains
unverified.

The capture path was validated on ColorBerry (Debian 12, ARM64) with a native
build, a systemd user service, and a CUPS queue named
**HP_Sprocket_Select_Preserve_Edges_Capture**.

The actual CUPS PDF → PWG raster → PAPPL → Python preparation path passed
portrait and landscape captures at JPEG quality 100 / 4:4:4. A two-page document
was rejected by the frontend before any worker ran. No Bluetooth session or
physical print occurred. The default printer was not changed, and the queue is
not shared with other machines. macOS system-queue installation remains separate.

See the [captured previews and recorded validation](examples/linux-print-queue/README.md).

## Important status limitation before live Linux printing

The frontend recorded the two-page job as **aborted** (IPP state 8), with no
worker claim or JPEG. However, Debian's CUPS queue reported **completed** (state
9, reason `processing-to-stop-point`). A read-only Get-Job-Attributes request to
CUPS confirmed this mismatch. Successful delivery to the local frontend must not
be confused with successful processing or a physical print.

The [CUPS 2.4.2 IPP backend](https://github.com/OpenPrinting/cups/blob/v2.4.2/backend/ipp.c)
can finish polling a remote aborted job and still return success. The revised
POSIX bridge returns a synchronous IPP error for rejected PWG or Apple raster
input. The new Linux device URI directs CUPS to use a single-document
Print-Job request so it sees that submission error. The validation script
checks both spoolers for correct terminal states and correlates each job name
and ID. This covers explicit raster rejection before a worker runs. Continue
to use the capture receipt for worker and asynchronous failures. Live queues
are outside this milestone.

On the Debian 12 ARM64 CI spooler, the two one-page controls both finished
with state 9 in CUPS and PAPPL. The two-page check finished with state 7
(canceled) in CUPS and state 8 (aborted) in PAPPL, with no new worker receipt
or JPEG. [Debian CUPS validation](https://github.com/qayshp/zink-probe/actions/runs/46740218733)

## Install the capture queue

Run from the project checkout as the user who will run the capture service.
You need Python 3.11+ with `venv`, an active systemd user session and a running
CUPS spooler. On Debian and Ubuntu, the spooler path uses the `cups`,
`cups-client` and `cups-filters` packages. The [POSIX build guide](POSIX_PRINT_QUEUE.md)
covers the native bridge, runtime dependencies and source build. Use the
Debian 12 ARM64 archive on that host. The Ubuntu download needs a newer glibc. The
bridge uses its own PAPPL/libcups libraries alongside the system CUPS spooler.

### Prepare the service

If you downloaded the staged setup files, first install the
[matching wheel with the image extra](DOWNLOADS.md#check-before-installing).
Use the `pip install '.[images]'` command below from a source checkout.

Set `ZINK_BRIDGE` to the executable you checked with `--version` in the
POSIX build guide. Use a persistent path so the service can restart after login
or a reboot.

```sh
ZINK_BRIDGE="$PWD/logs/native-build/zink-ipp"
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install '.[images]'
systemctl --user show-environment >/dev/null
lpstat -r

.venv/bin/python native/install_linux_capture.py \
  --binary "$ZINK_BRIDGE" --python "$PWD/.venv/bin/python" --plan-only
```

Review the plan, then run the same command without `--plan-only`.
The installer defaults to Preserve edges, port 8632, and
`~/.local/share/zink-probe/preserve-edges-capture`. It creates private capture
directories and an enabled `zink-select-preserve-edges-capture.service` under
`~/.config/systemd/user`. It runs as the normal user. The service requests
`NoNewPrivileges` and allows Unix/IP socket families; its capture configuration
contains no device address or identity. It listens only on `127.0.0.1`.

`--plan-only` displays the paths, unit and registration command. The installer
refuses existing data or an existing unit rather than overwriting jobs.
`--layout fill --port 8631` prepares a distinct Borderless capture profile.
ColorBerry validated the Preserve edges profile.

### Register in CUPS

Once the service is running, use the two `lpadmin` commands it printed. Check
`lpstat -v` first for an existing queue with the same name so you only register
a new queue. Add `sudo` if your CUPS setup requires administrator access.
The first command retrieves model capabilities using the plain IPP URI. The
second adds the CUPS backend option and enables the queue. If you previously
installed a capture queue, use the updated bridge on a fresh test instance,
or update the existing capture device URI while it is idle after confirming
it points to your service.
Use the generated command if you chose a different port or layout.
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
receipt. The initial development check omitted the requested job-state
attribute and timed out after a successful portrait capture. That result was
retained; the corrected run passed with two more captures and one rejection.
There are three synthetic completed captures in the installed directory.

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
can stage verified Linux bridge archives. It uses the same distribution and
CPU detection as the CLI updater, including Debian 12 ARM64.

## Service management and remaining work

```sh
systemctl --user status zink-select-preserve-edges-capture.service
journalctl --user -u zink-select-preserve-edges-capture.service
lpstat -t
```

An idle-service restart changed the process ID while preserving all 19 captured
artifact/diagnostic files byte-for-byte. The terminal job states persisted and
no work replayed during a five-second observation after the listener returned.
The service remains enabled/running and the CUPS queue idle. This is not a test
of restarting during upload or retracting an accepted hardware job.

Further validation includes actual-spooler cancellation and restart during an
active job. Desktop application UI interaction and physical Linux printing
remain unvalidated.
