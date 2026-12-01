# macOS Print-dialog capture queue

The development installer adds a local **HP Sprocket Select (Preserve Edges)
(capture)** or **HP Sprocket Select (Borderless) (capture)** destination to
the macOS Print dialog. Choose one photo or a one-page document. The bridge
saves a JPEG and previews on the Mac. The capture queue works with the printer
powered off. For a direct Bluetooth job, use the [desktop CLI](FIRST_PRINT.md).

## Plan and install

Use the logged-in Mac account from Terminal. Install Python 3.11 or newer
and follow the [native build guide](POSIX_PRINT_QUEUE.md#use-a-ci-build) to
download or build the bridge for your CPU. Keep the executable and the virtual
environment in stable paths. If you downloaded the staged setup files, install
the [matching wheel with the image extra](DOWNLOADS.md#check-before-installing)
before invoking the installer. From a source checkout, install the image worker
as shown below. Use the bridge's
actual location in the command below.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install '.[images]'
ZINK_BRIDGE="$PWD/logs/native-download/zink-ipp"
.venv/bin/python native/install_macos_capture.py plan --binary "$ZINK_BRIDGE"
```

The plan shows the private data location, LaunchAgent, CUPS command, and exact
loopback endpoint. To use the Borderless layout, add `--layout fill` to each
invocation. The installer defaults to ports 8632 for Preserve Edges and 8631
for Borderless. Use `--port` with an unused port if needed.

Run the same command with `install` in place of `plan`. The installer checks
that the bridge and Python worker run, that the user launch session is
available, and that the queue name, service name, port and data directory are
free. It starts the user's LaunchAgent, verifies that this process owns the
loopback listener, then registers the non-shared local CUPS queue. It does not
set the default printer. CUPS registration depends on your account's printer
management permissions. Run the installer without `sudo` so the agent and
files belong to your Mac account.

## Capture one page

1. Open a photo in Preview and choose **File → Print**.
2. Choose the destination ending in **(capture)**. Pick the **58 × 87 mm**
   media if the dialog offers a choice. Use one page and one copy.
3. Click **Print**. Look for a new directory under the planned data path's
   `jobs` folder. Open `preview.png` or `safe-area-preview.png`, and check
   that `result.json` reports `captured` and `bluetooth_opened: false`.
   The safe-area overlay is for viewing. The encoded image is `image.jpg`.

Use the job receipt to check the result. Both layouts completed one-page
captures through temporary queues using the macOS system spooler and `lp`.
An idle LaunchAgent restart reopened the Borderless listener while retaining
the capture files byte-for-byte. The temporary queues and agents were
removed after testing. The graphical Preview dialog, login startup and
spooler status for rejected or interrupted jobs still need validation. See
the [Linux status notes](LINUX_PRINT_QUEUE.md#important-status-limitation-before-live-linux-printing).

## Keep the bridge current

Use the optional per-user [automatic download schedule](POSIX_PRINT_QUEUE.md#stage-native-bridge-updates-automatically)
to stage verified bridge archives. Apply a staged archive separately, with
the queue idle, so the LaunchAgent continues to use the intended runtime.

## Remove the queue or inspect a setup problem

Use the same binary, layout, port and data-path arguments with `remove` when
the queue is idle. Only a matching LaunchAgent and loopback queue are removed.
Saved images and diagnostics remain under
`~/Library/Application Support/Zink Probe` by default. Use a fresh `--root`
for a reinstall if you want to keep the old data where it is. On setup failure,
the installer attempts rollback and prints the diagnostic path.

The background agent runs in your logged-in session, without a Terminal window.
After logout the system queue may still be listed. Other users of the same Mac
can reach a loopback service while it is running, so keep this development
queue to a single-user Mac.
