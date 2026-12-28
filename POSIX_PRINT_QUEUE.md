# macOS and Linux native queue foundation

## Choose a path

| What you want to do | Where to start |
| --- | --- |
| Prepare a preview or try a simulated print | [Unified CLI](UNIFIED_CLI.md) |
| Send one photo directly to the Select over Bluetooth | [Unified CLI real job workflow](UNIFIED_CLI.md#real-job-workflow). Both adapters have live read-only evidence. Physical printing through the unified CLI on macOS or Linux remains unverified. |
| Exercise the Linux print system and save a preview on disk | [Linux CUPS capture queue](LINUX_PRINT_QUEUE.md) |
| Exercise the macOS print system and save a preview on disk | [macOS Print-dialog capture queue](MACOS_PRINT_QUEUE.md) |

The PAPPL bridge builds on both operating systems and the tests use local IPP
captures. The native binary alone does not register a queue or install a
service. Both POSIX installers configure capture only.

<a id="use-a-ci-build"></a>

## Use a published bridge build

Download the `zink-ipp-…tar.gz` archive for your OS and CPU from the
[release page](https://github.com/qayshp/zink-probe/releases). To install a
capture queue, also get the portable wheel and desktop setup ZIP from that
same release. Check the archive against the release's `SHA256SUMS` and check
your machine with `uname -m`. Keep the extracted bridge in a directory that
will still exist when the service restarts. [Download and setup checks](DOWNLOADS.md)

For an unreleased commit, the successful
[Native IPP queue build](https://github.com/qayshp/zink-probe/actions/workflows/native-queue.yml)
provides the same bridge archive inside its signed-in Actions download.

| Build host | Architecture | Bridge archive |
| --- | --- | --- |
| macOS 26 | Apple Silicon (`arm64`) | `zink-ipp-macos-arm64.tar.gz` |
| macOS 26 | Intel (`x86_64`) | `zink-ipp-macos-x64.tar.gz` |
| Debian 12 | `aarch64` | `zink-ipp-debian12-arm64.tar.gz` |
| Ubuntu 24.04 | `aarch64` | `zink-ipp-linux-arm64.tar.gz` |
| Ubuntu 24.04 | `x86_64` | `zink-ipp-linux-x64.tar.gz` |

On macOS, the executables use Homebrew's standard architecture-specific
paths for `jpeg-turbo`, `libpng`, and `openssl@3`. On Linux, check the extracted
binary with `ldd` if it reports missing shared libraries. Both Ubuntu builds
in the [verified four-architecture run](https://github.com/qayshp/zink-probe/actions/runs/46135634286)
require a `GLIBC_2.38` symbol. Use the Debian archive on Debian 12 ARM64,
which uses glibc 2.36. For another host where the system libraries do not match
an archive, build on the target system using the next section. [Debian 12 glibc package](https://packages.debian.org/bookworm/libc6)

From the setup folder or the project checkout, replace the archive path and
confirm the helper starts. This version check opens no listener.

```sh
mkdir -p logs
mkdir logs/native-download
tar -xzf "/absolute/path/to/zink-ipp-PLATFORM.tar.gz" -C logs/native-download
logs/native-download/zink-ipp --version
```

The bridge archive includes the executable, build metadata and license notices.
The [offline checks](#offline-validation) also require the scripts from the
desktop setup ZIP or checkout and the Python image worker.

## Run a capture queue on demand

RC2 and matching native builds support `--on-demand` in both
installers. Check the binary with `"$ZINK_BRIDGE" --supports-on-demand`.
A compatible bridge prints `socket-activation-v1`. The published v0.1.0rc1
binary predates this option. Use the RC2 bridge and setup archive together.

The OS holds each registered queue's local listening socket. Opening a Print
dialog that queries the printer, checking its capabilities, or submitting
a job can wake the bridge. After about a minute of inactivity it exits when
client connections and pending jobs have cleared. Repeated polling can keep
it awake. The destinations remain in the print menu while the bridge sleeps.
This works in a logged-in user session, with no project-specific tray app or
watcher. Both installers still create capture destinations that save files
locally. Existing installations keep their startup mode.

## Stage native bridge updates automatically

Queue-package downloads are opt-in. The default schedule only downloads.
From the source checkout or extracted desktop setup ZIP, use a separate,
permanent virtual environment containing the current zink-probe wheel. On macOS
the schedule runs as a per-user LaunchAgent while you are logged in. On Linux
it uses a systemd user timer.

```sh
.venv/bin/python native/schedule_queue_updates.py enable --target queue --channel candidate
.venv/bin/python native/schedule_queue_updates.py status
.venv/bin/python native/schedule_queue_updates.py run
```

Use the candidate channel to find `v0.1.0rc2`. If you omit
`--channel candidate`, the scheduler uses the stable channel. Pass
`--installed-version` if you know the version of the installed bridge.
The schedule checks daily. The optional `run` checks once immediately.

The script verifies the published digest and saves the compressed archive
under `staged/<version>` in the reported data directory. The `status` output
shows the saved `channel` and `installed_version`, the last queue check and
any staged download. For a one-off manual check without staging, use
`zink update check --target queue --channel candidate --installed-version X.Y.Z`
from the installed environment. Extract and apply the new runtime separately
when the queue is idle. Use `disable` to remove the schedule and keep the
staged archives.

To install standalone CLI updates automatically, follow the
[CLI update instructions](UNIFIED_CLI.md#automatic-updates-for-a-standalone-cli)
from a separate virtual environment. The queue installer reserves its own
worker environment so the standalone updater cannot replace it.

### Apply a capture upgrade at the next service load

The RC3 scheduler adds an optional upgrade for installer-managed, **capture-only**
queues in the default data and service directories. Existing schedules keep
their behavior. To replace a download-only schedule, use its original helper
to `disable` it first. Use the RC3 or newer setup scripts together. This example
assumes matched RC2 bridge and worker versions in the Preserve edges queue.

```sh
.venv/bin/python native/schedule_queue_updates.py enable --target queue \
  --installed-version 0.1.0rc2 --channel candidate --apply-capture preserve-edges
.venv/bin/python native/schedule_queue_updates.py status
```

Substitute the actual installed worker version (use the queue interpreter's
`-m pip show zink-probe`). Use `--apply-capture fill` for Borderless or
specify both flags if both layouts start on the same release. The scheduler
uses separate records for the two layouts. Keep the scheduler environment,
original bridge and worker available.

- The [service helper](native/upgrade_posix_capture.py) checks the exact
  service template, socket settings, local CUPS endpoint, idle queue, empty
  incoming directory, spool and completed capture receipts before switching.
  It requires a reserved worker wheel installation in an account-owned
  virtual environment without group or public write access. Custom
  service paths, overrides, unresolved jobs or a changed configuration can
  defer an upgrade. Inspect the `last_queue_check` report. Never clear a job
  or receipt to force an update.
- A verified bridge and matching wheel become a separate runtime under
  `runtime/<version>-…` in the layout's capture data directory. Preparation
  uses the existing worker's Python and copies its installed Pillow dependency
  offline. The new interpreter, encoder and bridge must pass checks first.
  The installer replaces only the service file, preserving port, activation
  mode, queue registration, saved data and the previous runtime.
- `next_launch` means the file is configured. A loaded supervisor may cache
  the old definition across individual launches. The updater never stops a
  process or reloads the supervisor. Let it take effect at the next full login
  session (or reboot for a persistent user manager). Confirm the loaded paths
  and make a paperless capture before relying on it. Activation and rollback
  after a startup failure still need operator verification.

**Inspect, roll back or remove.** Disable the upgrade schedule before manual
maintenance. Wait for jobs to finish. Use the file matching your layout
by substituting `fill` or `preserve-edges` for `LAYOUT`.

| System | Service file | Inspect the running or loaded definition |
| --- | --- | --- |
| macOS | `~/Library/LaunchAgents/org.zink-probe.select.LAYOUT-capture.plist` | `launchctl print "gui/$(id -u)/org.zink-probe.select.LAYOUT-capture"` |
| Linux | `~/.config/systemd/user/zink-select-LAYOUT-capture.service` | `systemctl --user show zink-select-LAYOUT-capture.service -p ExecStart` |

The first two command paths in the file identify the bridge and worker.
For [Mac removal](MACOS_PRINT_QUEUE.md#remove-the-queue-or-inspect-a-setup-problem),
pass those paths as `--binary` and `--python` with the original layout, port
and activation options. For rollback, verify the matching `previous-service`
beside that bridge still points at your intact older installation with the
same queue settings. Preserve a copy of the current service file, then replace
it with that backup under your own account and start a fresh session. Leave
socket units, job files and queue settings untouched. Verify the old paths
and a capture before re-enabling a schedule with the restored version.

## Build in a private directory

Run these commands from the project checkout. Use Python 3.11+, a C compiler,
make, Git, tar and pkg-config. On macOS, install
Homebrew `pkgconf jpeg-turbo libpng openssl@3`. On Debian/Ubuntu, install
`build-essential pkg-config libavahi-client-dev libjpeg-dev libpng-dev libssl-dev
zlib1g-dev`. The Linux development host was unavailable for the initial build
milestone. It subsequently became available: native ARM64 builds and actual
CUPS capture/service checks now have [ColorBerry evidence](examples/linux-print-queue/README.md),
alongside the Ubuntu CI build.

Obtain the upstream source repositories and build an isolated snapshot:

```sh
git clone https://github.com/michaelrsweet/pappl.git build-pappl
git clone https://github.com/OpenPrinting/libcups.git build-libcups
python3 native/build_posix.py --pappl-source build-pappl \
  --cups-source build-libcups --output logs/native-build
```

The output directory must be new and have no spaces or shell metacharacters.
The builder reads these exact commits using `git archive`, regardless of the
repositories' checked-out branches:

- PAPPL: `02050bdbd4b3e610180c0433f47b7bf2c4569e44`.
- libcups v3.0.3: `f7888eacb576dc13d954c11d0af57af71af3d4a9`.

The [builder](native/build_posix.py) applies [exact-source patches](native/patch_pappl.py)
to the private PAPPL snapshot. All platforms enforce the one-copy limit.
The POSIX build also returns synchronous errors for unsupported raster jobs and
keeps the bridge alive while clients are connected. The builder links
`zink-ipp` with static PAPPL/libcups and leaves system CUPS and the reference
repositories untouched. A private libcups is needed because this PAPPL
revision requires a newer API than macOS's
system CUPS. On macOS, the build explicitly targets the host architecture rather
than upstream's default universal binary, matching the Homebrew libraries.

`build.log`, `build-info.json`, dependency license notices and the executable
remain in the output directory. The executable still depends on the host's TLS,
image and OS libraries: this is a development build, **not a self-contained,
signed or notarized redistributable installer**. Build it on its destination
machine or through the matching CI runner. Windows keeps its existing pinned
NuGet dependency route.

## Offline validation

Run from the extracted desktop setup ZIP or the project checkout. Create a
virtual environment with Python 3.11 or newer and install the image worker
from the matching wheel. Use `pip install '.[images]'` from a source checkout.
Choose the newer interpreter explicitly if your system `python3` is older.
[Downloads and setup checks](DOWNLOADS.md#check-before-installing)

```sh
ZINK_BRIDGE="/absolute/path/to/extracted/zink-ipp"
.venv/bin/python native/smoke.py "$ZINK_BRIDGE" logs/native-smoke
.venv/bin/python native/cancel_smoke.py "$ZINK_BRIDGE" logs/native-cancel
```

The two test commands require new output directories. They start temporary loopback-only
IPP listeners and stop them afterward. No system queue registration or Bluetooth
permission is required. Capture configurations contain no printer identity.

The first check runs four real PAPPL raster jobs: borderless fill and Preserve
edges, each at Normal (90 / 4:2:0) and High (100 / 4:4:4). It verifies 58 × 87 mm
media, one-copy advertising/rejection, capture receipts, both encoding modes,
white margins and separate safe-area previews. Native PDF is not advertised.
This tests direct IPP input, not yet a macOS or Linux application's print dialog.

The second check substitutes a fake worker that only records its PID and sleeps.
It cancels one job whose worker accepts SIGTERM and another whose worker ignores
SIGTERM. Both must become canceled, reap their worker within six seconds and
retain their diagnostic raster. No result or replay is fabricated. The POSIX
frontend now uses `posix_spawn` without a shell, checks cancellation and a
six-minute deadline, allows two seconds for termination, then forces and reaps
a stalled worker. The deadline path shares that termination logic; this test
does not wait six minutes to exercise the deadline itself. As on Windows, a
canceled future live job must retain its durable claims because cancellation
cannot promise to retract a job already accepted by hardware.

### Recorded validation

The [2026-12-02 native run for `390adf5`](https://github.com/qayshp/zink-probe/actions/runs/46995843564)
passed on both Mac architectures, Ubuntu x64 and ARM64, Debian 12 ARM64
and Windows. The [workflow](.github/workflows/native-queue.yml) separates
direct IPP checks from Linux socket activation and Debian CUPS checks.
For local activation evidence and reproduction, see
[macOS launchd](MACOS_PRINT_QUEUE.md#on-demand-capture-verification)
and [Linux systemd](LINUX_PRINT_QUEUE.md#service-management-and-remaining-work).

At the original milestone, local macOS ARM64 validation passed all four captures and both cancellation
cases (0.263 s and 2.326 s). The portable suite also passed 658 tests with two
optional-binding skips.

The [native CI run for ac96185](https://github.com/qayshp/zink-probe/actions/runs/40285698094)
passed all three platforms. macOS and Ubuntu each completed four captures and
both cancellation cases; Windows retained its successful four-capture and
installer-layout checks. The downloaded macOS/Linux result artifacts and JPEG
hashes were independently verified. A [sanitized result summary](examples/preserve-edges/posix-native-validation.json)
records the builds, captures and cancellation timings. The slowest cancellation
was the deliberately SIGTERM-ignoring macOS CI worker at 3.770 seconds; Ubuntu's
equivalent was 2.262 seconds. These are test-worker timings, not measurements of
Bluetooth cancellation or paper stopping.

The [portable CI run for the same implementation](https://github.com/qayshp/zink-probe/actions/runs/40285697336)
also passed all six macOS/Linux/Windows × Python 3.11/3.14 jobs, including image
preparation, simulated job lifecycles, regression fixtures and wheel builds.

### Clean-install checks with v0.1.0rc1

The published wheel, setup ZIP and matching bridge were verified against the
release checksums on Apple Silicon macOS and Debian 12 ARM64 ColorBerry.
The wheel ran in a fresh virtual environment on each machine. Temporary
capture queues exercised the native spooler
paths, using the macOS system CUPS on the Mac and a separate unprivileged CUPS
instance on ColorBerry. Temporary per-user schedules also exercised update
checks and digest-verified native staging. See the
[Mac results](MACOS_PRINT_QUEUE.md#clean-install-check-with-v010rc1) and
[ColorBerry results](LINUX_PRINT_QUEUE.md#clean-install-check-with-v010rc1).

## Next integration work

The [macOS integration proposal](MACOS_INTEGRATION_PLAN.md) now breaks the Mac
work into capture-only queue/service validation, stable app/helper permissions,
packaging and separately authorized live acceptance. It includes explicit checks
for the Linux failure-state mismatch at the macOS system-spooler boundary.

1. Check the graphical Print-dialog workflow on both platforms and the Linux
   status path for failures after a worker starts.
2. Verify cancellation, restart during work and job retention through the
   system queues. Preserve separate layout profiles and share one durable
   journal when both eventually become live.
3. Package native dependencies and platform permissions. Keep queue availability
   separate from physical printer readiness, and never replay uncertain work.
4. Only after those steps, perform a separately authorized physical acceptance
   print through each new OS queue. No paper was consumed by this milestone.
