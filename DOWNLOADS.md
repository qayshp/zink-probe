# Desktop downloads and setup checks

Use the [first-print guide](FIRST_PRINT.md) to choose a platform and start
with a preview or capture. Published release candidates and stable releases
appear on the [Releases page](https://github.com/qayshp/zink-probe/releases).
The examples use **v0.1.0rc2**. Choose assets from a single release.
See [validation records](https://github.com/qayshp/zink-probe/blob/main/DESKTOP_RELEASE_VALIDATION.md)
for each version’s test scope. GitHub Actions also carries temporary
development builds. The desktop setup ZIP includes only selected guides
and helpers. For references to source, examples or reports outside that ZIP,
open the source tree at the commit in `desktop-release.json`. A packaged guide can predate the results of
testing that package. Check [source and release differences](https://github.com/qayshp/zink-probe/blob/main/STATUS.md).

## Choose your files

| Goal | Files |
| --- | --- |
| Desktop CLI for previews, status and printing | Install the portable `zink_probe-X.Y.Z-py3-none-any.whl` for Python 3.11 or later. |
| Windows File → Print setup | Extract `zink-windows-setup-x64.zip`. It includes the installer, bridge, DLLs, validator and wheel. Start in capture mode. |
| macOS or Linux capture queue | Get the wheel, the matching `zink-ipp-*.tar.gz` and `zink-desktop-setup-vX.Y.Z.zip` from the same release. Match the OS and CPU in the [native build guide](POSIX_PRINT_QUEUE.md#use-a-published-bridge-build). Debian 12 ARM64 has a separate archive. |

For development builds, use [Portable core](https://github.com/qayshp/zink-probe/actions/workflows/ci.yml)
and [Native IPP queue](https://github.com/qayshp/zink-probe/actions/workflows/native-queue.yml)
runs from the same commit. Downloading Actions artifacts requires a GitHub
login and individual build artifacts expire after 14 days. Use the source
checkout for setup scripts if there is no staged setup archive.

| Target | Portable core artifact | Native IPP queue artifact |
| --- | --- | --- |
| macOS | `zink-probe-wheel-macos-latest` | `zink-ipp-macos-arm64`, `zink-ipp-macos-x64` |
| Linux | `zink-probe-wheel-ubuntu-latest` | `zink-ipp-linux-x64`, `zink-ipp-linux-arm64`, `zink-ipp-debian12-arm64` |
| Windows | `zink-probe-wheel-windows-latest` | `zink-windows-setup-x64` bundle, `zink-ipp-windows-x64` runtime |

Extract the outer ZIP. On macOS and Linux extract the inner tar archive
to retain executable permissions. The [iOS build](https://github.com/qayshp/zink-probe/actions/workflows/ios-probe.yml)
is separate. Its simulator downloads and unsigned device builds are development
artifacts. A physical phone requires local signing.

For the Windows tray and windowless bridge, choose a Windows setup bundle
that contains `Install-SelectTray.ps1` and `Update-SelectBridgeWindow.ps1`.
For on-demand Mac or Linux capture queues, use setup scripts from the same
commit as a bridge that reports `socket-activation-v1` for `--supports-on-demand`.
Both features are included in RC2.

## Check before installing

Run the setup check from the checkout or extracted desktop setup archive. It
uses the interpreter you invoke and catches the older macOS system Python.
Use the same interpreter to make your virtual environment.

```sh
python3 native/desktop_preflight.py
python3 native/desktop_preflight.py --bridge /path/to/extracted/zink-ipp
```

Use a versioned command like `python3.14` if `python3` is too old. On
Windows the equivalent is `py -3 native/desktop_preflight.py`. For the
Windows Print-dialog setup run `Install-SelectQueue.ps1 -Preflight` from
the extracted Windows bundle in Windows PowerShell. See
[Windows capture setup](WINDOWS_PRINT_QUEUE.md#installation-and-capture-first-validation).

For a staged macOS or Linux setup bundle, place the wheel beside this guide
and install it with the image extra. Use the full filename for the version
you downloaded.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install './zink_probe-0.1.0rc2-py3-none-any.whl[images]'
.venv/bin/python native/desktop_preflight.py --installed
```

Then use the appropriate capture instructions for [macOS](MACOS_PRINT_QUEUE.md)
or [Linux](LINUX_PRINT_QUEUE.md). The executable check opens no listener and
contacts no printer. The Mac bridge uses Homebrew `jpeg-turbo`, `libpng` and
`openssl@3`. The Linux bridge uses the distribution's shared libraries. Its
CUPS path also needs the distribution's CUPS and raster filters. The Windows
setup includes dependency DLLs and needs the Microsoft IPP Class Driver.

## Receive desktop updates

Use the [desktop update guide](UNIFIED_CLI.md#desktop-updates) to opt in to daily
checks. The CLI can install updates within a standalone environment. Queue schedules download
verified packages by default. The post-RC2 helper can also
[prepare updates for selected capture queues](UNIFIED_CLI.md#next-launch-capture-upgrades).
Keep live queue installation manual. On Windows, the tray menu shows the installed version,
automatic-update state and a **Check for updates...** action. A candidate such
as `v0.1.0rc2` requires the candidate channel. The [iPhone update procedure](ios/README.md#update-the-iphone-app) uses
Xcode. For Android, see the [official-app workflow and project scope](ANDROID_SHARING.md).

## Stage a version as a maintainer

Use [Stage desktop release](https://github.com/qayshp/zink-probe/actions/workflows/desktop-release.yml)
on `main`. Ordinary pushes build and test. Only a maintainer dispatch can
create a draft or publish. Select a mode in Actions or use the GitHub CLI
from this checkout.

| Mode | Inputs and outcome |
| --- | --- |
| `stage` (default) | No tag needed. The workflow produces an Actions review artifact and makes no release or tag. |
| `draft` | Enter the exact tag for the version in `pyproject.toml`. One run builds, stages, generates notes and uploads all eleven files to a GitHub **draft**. |
| `publish` | Enter that tag and the numeric `draft_run` ID from the reviewed run URL. The job rechecks the draft against the saved artifact and promotes those same bytes without rebuilding. |

For a paperless rehearsal run

```sh
gh workflow run desktop-release.yml --ref main -f mode=stage
```

Both `stage` and `draft` reuse successful **Portable core** and **Native IPP
queue** push runs from this repository's exact main commit when the required
artifacts are still available. Missing builds run in parallel as needed.
The [staging script](native/stage_desktop.py) checks both wheels against the
source, the Windows setup against the runtime and scripts, and the five POSIX
bridges against their architecture, executable permissions and build hashes.
The `desktop-release-candidate` artifact retains the packages, `SHA256SUMS`
and `desktop-release.json` for 30 days. The manifest includes the source SHA,
build run IDs, dependencies, sizes and digests.

For an authorized release, use an unused tag `vX.Y.ZrcN` for the opt-in
candidate channel or `vX.Y.Z` for stable. Keep `main` at the reviewed commit
between dispatches. Review the draft notes, test results, manifest and
downloads before publishing. Keep the hidden `zink-desktop` comment in the
notes. The [release helper](native/release_desktop.py) matches the draft to
the run, checks all eleven asset sizes and GitHub SHA-256 digests, and verifies
the final Git tag and published release. Existing assets are never replaced.
If a file is missing after an interrupted upload, rerun the failed job in
the **same** draft run. A partially uploaded asset (including a GitHub
`starter` placeholder), mismatched file, different commit, moved tag or expired
review artifact requires maintainer review. The bridge packages require the documented host
runtimes and have no platform signing or notarization.

Use `python -m pytest -q tests/test_release_desktop.py` to exercise the
release gates with synthetic artifacts and simulated GitHub responses.
