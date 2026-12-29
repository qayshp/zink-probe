# Direction and open work

The goal is a dependable **HP Sprocket Select** destination in File → Print
on Windows, macOS and Linux, and a simple one-photo handoff on iPhone.
Start with [tested configurations](STATUS.md). [Open issues](https://github.com/qayshp/zink-probe/issues)
own task progress and full acceptance criteria. Read the latest comments
as well as the original problem. Several tickets now need validation of code
already present. Check [pull requests](https://github.com/qayshp/zink-probe/pulls)
before starting a parallel implementation.

For the current [desktop handoff](STATUS.md#resume-here), the next paperless
milestone is a hosted staging rehearsal. The [archive checks](RESEARCH.md#offline-evidence-checks)
can be maintained independently. Leave the live queues on manual upgrades
until a separate decision covers keeping active and uncertain jobs intact
across interruption, service reload and rollback. There is no agreed date for
a stable release, signing or notarization. [RC2 evidence](DESKTOP_RELEASE_VALIDATION.md#rc2-validation)
applies to the unsigned prerelease.

## Before broader use

The immediate goals are reliable first use and accurate job status. The
tracks below can progress independently. Their order does not imply priority.

| Track | Next evidence and where to start |
| --- | --- |
| Desktop releases and updates | [Rehearse staging](DOWNLOADS.md#stage-a-version-as-a-maintainer) at the intended SHA. Draft and promote only with release approval. Verify [capture upgrades](UNIFIED_CLI.md#next-launch-capture-upgrades) on disposable installs through login, capture, rollback and another capture. Preserve previous jobs and confirm layout, port and startup mode. Live updates stay manual. |
| Desktop identity [#1](https://github.com/qayshp/zink-probe/issues/1) | [Enrollment](UNIFIED_CLI.md#enroll-a-select-on-windows-or-linux) and profile safeguards exist. On clean Windows and Linux setups, pair and enroll without credentials or IDs from a Mac. Verify private permissions, one matching read-only status and refusal of the wrong identity. Use [synthetic coverage](tests/test_enrollment.py) first. |
| Windows startup and updates | [Existing queue migration](WINDOWS_PRINT_QUEUE.md#upgrade-existing-console-window-queues) needs a normal sign-in check for one tray, no consoles, correct modes and both listeners. [Updater removal](WINDOWS_PRINT_QUEUE.md#stage-windows-setup-updates-automatically) passed on Surface. The [Surface check](STATUS.md) covered shortcut launch and the release query. Verify a real menu click, scheduled execution, saved update record and clean removal in a disposable interactive account. |
| Mac queue [#4](https://github.com/qayshp/zink-probe/issues/4) | Use the [capture installer](MACOS_PRINT_QUEUE.md) with Preview or another ordinary app. Verify both layouts, media and quality choices, one private receipt each and behavior after login. A successful `lp` submission leaves the app dialog untested. Follow the [Mac plan](MACOS_INTEGRATION_PLAN.md) for packaging and permission gates. |
| Linux outcome [#5](https://github.com/qayshp/zink-probe/issues/5) | Compare [system CUPS and PAPPL outcomes](LINUX_PRINT_QUEUE.md#important-status-limitation-before-live-linux-printing) for a one-page control, two-page rejection and asynchronous failure. Check what the user sees in the print dialog, including cancellation. Require no replay or extra worker for rejection. A private spooler passing synchronous rejection leaves this open. |
| iPhone first use [#9](https://github.com/qayshp/zink-probe/issues/9) | Use the [named Pilot on a fresh phone](ios/BLEOnlyProbe/README.md#first-device-check-without-paper). Verify signing, permissions, first discovery and read-only preflight with no existing bond. Keep [Share identity checks](https://github.com/qayshp/zink-probe/issues/8) intact. A physical BLE submission is a separate decision. |

## Dependencies for live acceptance

1. Prove the complete path with [simulation](CONTRIBUTING.md#paperless-baseline)
   and, for queues, isolated capture. Keep Mac/Linux installers capture-only
   while spooler behavior, lifecycle, permissions and recovery are unresolved.
2. With operator agreement, verify the intended identity and readiness on
   the target host. A clock update is a separate write. For timeouts, record
   where the connection failed before changing pairing. The [Linux attempts](experiments/linux-adapter/README.md)
   did not isolate the cause. Retain the working Classic path on desktop.
3. Only with specific approval for an image, printer and sheet, check one
   complete job through the intended path. Correlate acceptance, acknowledged
   JPEG, printer state and page counter with the operator's sheet count and
   crop check. Stop on uncertainty and retain the claim. No automatic resends.
   A release or wider rollout needs a separate maintainer decision.

## Experiments and decisions still open

- **On-demand Windows [#10](https://github.com/qayshp/zink-probe/issues/10).**
  Windows 11 24H2+ packaged virtual printers are an alternative to the two
  sign-in listeners. A Surface API check only established API presence.
  First prove dormant activation, capture, cancellation, restart and removal
  in a disposable signed package. Retain IPP until package permissions and
  shared duplicate protection are demonstrated.
- **iPhone distribution.** The initiating operator saw the official iOS
  Share action repeatedly request terms acceptance even after accepting.
  That is a historical report about one setup. Keep the working [app-row
  route](ios/README.md#apps-and-actions-in-the-share-sheet) distinct from the
  vendor's action. Development-signed accessory access leaves manufacturer
  cooperation and App Store distribution unresolved. BLE remains an experiment.
- **Image policy.** The [calibration observations](RESEARCH.md#images-calibration-and-firmware)
  support an optional conservative inset. They cannot establish universal crop
  offsets, native heater resolution or a need for thermal correction.
  A matched print comparison would cost paper and remains optional research.
- **Other targets.** [Android stays a reference](ANDROID_SHARING.md) while an
  existing Share target meets the observed need. Revisit with a reproducible
  gap. [Other device profiles](NAMING_AND_DEVICE_FAMILIES.md) need independent
  protocol and hardware evidence before expanding model checks.
