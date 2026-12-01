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

## Use a CI build

Download the matching `zink-ipp-…` artifact from a successful
[Native IPP queue build](https://github.com/qayshp/zink-probe/actions/workflows/native-queue.yml).
Sign in to GitHub to download it. Unzip the workflow artifact, then extract the
`.tar.gz` it contains into a directory you intend to keep if you will register a
capture service. Check your machine with `uname -m`.

| Build host | Architecture | Archive inside the artifact |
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

From the project checkout, replace the archive path and confirm the helper
starts. This version check opens no listener.

```sh
mkdir -p logs
mkdir logs/native-download
tar -xzf "/absolute/path/to/zink-ipp-PLATFORM.tar.gz" -C logs/native-download
logs/native-download/zink-ipp --version
```

The archive is a development build with the executable, build metadata and
license notices. The [offline checks](#offline-validation) also require the
repository scripts and Python image worker.

## Stage native bridge updates automatically

Automatic downloads are opt-in. From the source or extracted desktop setup
archive, use a virtual environment containing the current zink-probe wheel.
On macOS the schedule is a per-user LaunchAgent and runs while you are logged
in. On Linux it uses a systemd user timer.

```sh
.venv/bin/python native/schedule_queue_updates.py enable --channel candidate
.venv/bin/python native/schedule_queue_updates.py status
.venv/bin/python native/schedule_queue_updates.py run
```

The candidate channel includes prereleases. Omit `--channel candidate` to
use the stable channel. Pass `--installed-version` if you know the version
of your installed bridge. The schedule checks daily. The optional `run`
checks once immediately.

The script verifies the published digest and saves the compressed archive under
the reported data directory’s `staged/<version>` folder. The `status` output
shows the last queue check and any staged download. Apply the runtime change
with the queue idle. Use `disable` to remove the update schedule while
preserving the staged archives.

For automatic installation of the standalone CLI itself, use a separate
virtual environment and the [desktop CLI update instructions](DOWNLOADS.md).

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

It applies the existing bounded-copy patch to the private PAPPL snapshot, builds
static PAPPL/libcups libraries, and links `zink-ipp`. System CUPS is neither
replaced nor reconfigured. The reference repositories remain untouched. A private
libcups is needed because this PAPPL revision requires a newer API than macOS's
system CUPS. On macOS, the build explicitly targets the host architecture rather
than upstream's default universal binary, matching the Homebrew libraries.

`build.log`, `build-info.json`, dependency license notices and the executable
remain in the output directory. The executable still depends on the host's TLS,
image and OS libraries: this is a development build, **not a self-contained,
signed or notarized redistributable installer**. Build it on its destination
machine or through the matching CI runner. Windows keeps its existing pinned
NuGet dependency route.

## Offline validation

Replace the binary path with `logs/native-download/zink-ipp` for a downloaded
artifact. Run from the project checkout. If `python3 --version` reports a
version below 3.11, use your installed newer Python to create the virtual
environment. The local macOS system Python reported 3.9 during validation.

```sh
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install '.[images]'
.venv/bin/python native/smoke.py logs/native-build/zink-ipp logs/native-smoke
.venv/bin/python native/cancel_smoke.py logs/native-build/zink-ipp logs/native-cancel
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

Local macOS ARM64 validation passed all four captures and both cancellation
cases (0.263 s and 2.326 s). The portable suite also passed 658 tests with two
optional-binding skips. The native workflow now builds and runs these checks
on both macOS and Ubuntu alongside the existing Windows native job; CI results
are linked below.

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

## Next integration work

The [macOS integration proposal](MACOS_INTEGRATION_PLAN.md) now breaks the Mac
work into capture-only queue/service validation, stable app/helper permissions,
packaging and separately authorized live acceptance. It includes explicit checks
for the Linux failure-state mismatch at the macOS system-spooler boundary.

1. Complete the Linux capture integration by resolving its documented CUPS
   failure-reporting mismatch. Add a capture-first macOS launchd/print-system
   installer. Preserve separate layout profiles and share one durable journal
   when both eventually become live.
2. Validate actual OS-rendered pages, orientation, media/quality selection,
   cancellation, restart recovery and job retention through those queues.
3. Package native dependencies and platform permissions. Keep queue availability
   separate from physical printer readiness, and never replay uncertain work.
4. Only after those steps, perform a separately authorized physical acceptance
   print through each new OS queue. No paper was consumed by this milestone.
