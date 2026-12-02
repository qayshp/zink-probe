# macOS Print-dialog capture queue

The development installer adds a local **HP Sprocket Select (Preserve Edges)
(capture)** or **HP Sprocket Select (Borderless) (capture)** destination to
the macOS Print dialog. Choose one photo or a one-page document. The bridge
saves a JPEG and previews on the Mac. The capture queue works with the printer
powered off. For a direct Bluetooth job, use the [desktop CLI](FIRST_PRINT.md).

## Plan and install

Use the logged-in Mac account from Terminal. Install Python 3.11 or newer
and follow the [native build guide](POSIX_PRINT_QUEUE.md#use-a-published-bridge-build)
to download or build the bridge for your CPU. Keep the executable and the
virtual environment in directories that will remain available after login.

For the published candidate, extract the desktop setup ZIP and put the matching
wheel beside its `native` directory. From that folder, install the wheel with
the image extra. Use your actual wheel filename and bridge path.
From a source checkout, use `pip install '.[images]'` in the same virtual
environment. [Downloads and setup checks](DOWNLOADS.md#check-before-installing)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install './zink_probe-0.1.0rc1-py3-none-any.whl[images]'
ZINK_BRIDGE="/absolute/path/to/extracted/zink-ipp"
.venv/bin/python native/desktop_preflight.py --installed --bridge "$ZINK_BRIDGE"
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

Use the job receipt to check the result. For a paperless first check without
opening Preview, submit a one-page synthetic document with `lp -d QUEUE FILE`.
Use the capture queue identifier shown in the installer's plan. Desktop
application dialogs can set the page layout before the bridge sees it.

## Clean-install check with v0.1.0rc1

The published files passed SHA-256 verification on Apple Silicon macOS 27.2.1
with Python 3.14.8. Both temporary queues completed exactly one synthetic
one-page capture through the macOS system spooler and `lp`. High quality
produced a 768 × 1152 JPEG at 4:4:4 with a separate safe-area preview. Both
receipts recorded `bluetooth_opened: false`.

An idle restart changed the Preserve Edges LaunchAgent's PID, reopened its
listener and left the receipt and preview byte-for-byte identical. There was
no replay and the queue was empty afterward. Both temporary queues and agents
were removed. Existing queues and the default-printer setting matched their
pretest state.

The graphical Preview dialog, login startup and system-spooler status for
rejected or interrupted jobs still need validation. See the
[Linux status notes](LINUX_PRINT_QUEUE.md#important-status-limitation-before-live-linux-printing).

## Keep the bridge current

Use the optional per-user [automatic download schedule](POSIX_PRINT_QUEUE.md#stage-native-bridge-updates-automatically)
to stage verified bridge archives. Apply the archive separately with the queue
idle. To install standalone CLI updates automatically, use a separate virtual
environment. [Standalone CLI updates](UNIFIED_CLI.md#automatic-updates-for-a-standalone-cli)

In rc1 testing, two temporary LaunchAgents ran the shipped update commands.
The standalone candidate check reported that rc1 was current and throttled an
immediate repeat. The queue updater downloaded the published Apple Silicon
archive and reported it as already staged after re-verifying it. The two update
agents were removed after validation.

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
