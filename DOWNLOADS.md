# Desktop downloads and setup checks

Use the [first-print guide](FIRST_PRINT.md) to choose a platform and start
with a preview or capture. Published release candidates and stable releases
appear on the [Releases page](https://github.com/qayshp/zink-probe/releases).
The first published candidate is [v0.1.0rc1](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc1).
Its [clean-install validation](DESKTOP_RELEASE_VALIDATION.md) records what was
exercised on macOS, Surface and ColorBerry. GitHub Actions also carries temporary
development builds. The desktop setup ZIP includes only selected guides
and helpers. For references to source, examples or reports outside that ZIP,
open the [RC1 source tree](https://github.com/qayshp/zink-probe/tree/v0.1.0rc1)
or the matching manifest commit. A packaged guide can predate the results of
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
These features were added after `v0.1.0rc1`.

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
.venv/bin/python -m pip install './zink_probe-0.1.0rc1-py3-none-any.whl[images]'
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
checks. The CLI can install updates within a standalone environment. Queue
updates stage the matching native archive or Windows setup ZIP for manual
installation while idle. On Windows, the tray menu shows the installed version,
automatic-update state and a **Check for updates...** action. A candidate such
as `v0.1.0rc1` requires the candidate channel. The [iPhone update procedure](ios/README.md#update-the-iphone-app) uses
Xcode. For Android, see the [official-app workflow and project scope](ANDROID_SHARING.md).

## Stage a version as a maintainer

1. Confirm that **Portable core** and **Native IPP queue** succeeded on the
   exact commit you want. Run either workflow manually on that ref if needed.
2. Run [Stage desktop release](https://github.com/qayshp/zink-probe/actions/workflows/desktop-release.yml)
   on the same ref. Download its `desktop-release-candidate` artifact.
3. Check `desktop-release.json` and `SHA256SUMS`. The manifest identifies
   the package version, commit, tested workflow runs, wheel dependencies,
   platforms, file sizes and digests. Keep the raw asset filenames from
   the artifact to satisfy the [updater contract](UNIFIED_CLI.md#desktop-updates).

Staging produces release-ready files for review and expires after 30 days.
Use tag `vX.Y.ZrcN` for a prerelease and `vX.Y.Z` for a stable release, at
the commit in the manifest. Attach the raw wheel, platform packages, setup
archive and manifest files. Mark a candidate as a prerelease so it appears
only on the opt-in candidate update channel. Publication is an explicit
maintainer action. The development bridge packages require the documented
host runtimes and have no platform signing or notarization.
