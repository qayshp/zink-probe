# Zink Probe

Prepare and print photos on an **HP Sprocket Select** from a computer or iPhone.
This independent driver is experimental. Start with a preview or a capture
that uses no paper. The Select is the only supported model.

**[Install and make a first print](FIRST_PRINT.md)** ·
[Desktop downloads](DOWNLOADS.md) · [What has actually printed](STATUS.md)

| Where you start | What to use |
| --- | --- |
| Windows File → Print | [Install in capture mode first](WINDOWS_PRINT_QUEUE.md). A live Borderless queue has produced a photo. |
| macOS or Linux | [Desktop CLI](UNIFIED_CLI.md) for preparation, status and explicit submission. [Mac](MACOS_PRINT_QUEUE.md) and [Linux](LINUX_PRINT_QUEUE.md) Print-dialog setup is capture-only. |
| iPhone Photos | [Select Probe in the Share sheet](ios/README.md#print-one-photo-from-photos) requires a development-signed app. The [BLE Pilot](ios/BLEOnlyProbe/README.md) is a separate experiment. |
| Android | [Official app Share test and alternatives](ANDROID_SHARING.md). This project has no Android client. |
| No printer | [Run a simulated job](CONTRIBUTING.md#paperless-baseline) with the included sample. |

[Desktop RC2](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc2) includes the Windows tray and optional on-demand macOS/Linux
capture services. Use matching assets from [GitHub Releases](https://github.com/qayshp/zink-probe/releases).
Check the [version and platform evidence](STATUS.md) before choosing a build.

The older `zink-probe` command is for Mac diagnostics. The cross-platform
`zink` command **can print** when you submit a real plan.
If a real job may have been accepted, keep its saved plan and journal and
[check the outcome](UNIFIED_CLI.md) before considering another print.

**Updates on main.** The [post-RC2 scheduler](UNIFIED_CLI.md#next-launch-capture-upgrades)
can prepare a new bridge and worker for selected capture queues. The running
bridge stays in place. Live queues remain download-only. Maintainers can
[stage, draft and publish](DOWNLOADS.md#stage-a-version-as-a-maintainer) from GitHub Actions.

## Continue development

1. Read the [current checkpoint](STATUS.md#resume-here) and [installed state](STATUS.md#installed-and-scheduled-state) before relying on a release or queue.
2. Use [Contributing](CONTRIBUTING.md) to check your checkout, run tests and
   find the code for one task. [AGENTS.md](AGENTS.md) summarizes the project rules.
3. Choose a [roadmap item](DRIVER_ROADMAP.md) and check the linked issue for updates.
   Use the [research guide](RESEARCH.md) for protocol, calibration and firmware evidence,
   including [offline checks and missing inputs](RESEARCH.md#offline-evidence-checks).

## Reference

- [Photo preparation](IMAGE_PREPARATION.md) · [Example previews](examples/image-preparation/README.md) · [Preserve edges and crop limits](PRESERVE_EDGES.md)
- [Portable job engine](PORTABLE_JOB_ENGINE.md) · [macOS diagnostics and wire commands](MACOS_PROBE.md) · [Linux](LINUX_ADAPTER.md) · [Windows](WINDOWS_ADAPTER.md)
- [Shared macOS/Linux queue](POSIX_PRINT_QUEUE.md) · [Desktop updates](UNIFIED_CLI.md#desktop-updates) · [iPhone updates](ios/README.md#update-the-iphone-app)
- [Source license](LICENSE) · [Native dependency notices](native/licenses/)
