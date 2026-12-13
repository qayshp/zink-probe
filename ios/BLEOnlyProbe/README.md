# iOS Bluetooth LE check and one-sheet pilot

**Select BLE Check** is the default build for read-only Bluetooth LE diagnostics.
**Select BLE Pilot** is an opt-in, experimental one-sheet print app. For the
first iPhone print route with physical evidence, start with the
[Select Probe Share instructions](../README.md#print-one-photo-from-photos).

| Xcode scheme | Home Screen and Photos Share label | App and extension IDs | Capability |
| --- | --- | --- | --- |
| **BLEOnlyProbe** (default) | **Select BLE Check** | `org.qayshp.zink.BLEOnlyProbe` and `.Share` | Read-only BLE checks in both places |
| **Select BLE Pilot** (optional) | **Select BLE Pilot** | `org.qayshp.zink.BLEOnlyProbe.Pilot` and `.Pilot.Share` | One-sheet trial in the app, read-only BLE checks in Share |

The two schemes install separate apps side by side. Each has its own Bluetooth
permission and private storage. **Select Probe**, the External Accessory Share
app, uses a third app identity with its own drafts and journal.

## Install and use Select BLE Check

Follow the [iPhone and Xcode signing steps](../README.md#install-select-probe-on-an-iphone)
with `ios/BLEOnlyProbe/BLEOnlyProbe.xcodeproj`. Assign the same development team
to **BLEOnlyProbe** and **BLEOnlyShare**, use the **BLEOnlyProbe** scheme and
your physical iPhone, and choose **Product → Run**. The deployment target is
iOS 16. The unsigned CI archive is a build artifact for inspection.
[iOS workflow artifacts](https://github.com/qayshp/zink-probe/actions/workflows/ios-probe.yml)

1. Keep the Select awake and nearby. Open **Select BLE Check**, choose
   **Scan for Select over BLE**, and grant Bluetooth access if asked.
2. Select your printer and choose **Run read-only BLE check**. The result
   covers identity and status and uses no paper.
3. To test the extension, share one photo from Photos, choose
   **Select BLE Check** in the app row or **More**, and repeat the scan and
   check. The extension uses the presence of a single image to appear in
   Share and leaves the image unread.

Both targets offer the shared CoreBluetooth diagnostic
[`BLEProbe.swift`](../SelectAccessoryProbe/BLEProbe.swift) and its
[`BLEReadOnlyCheck`](../BLECore/BLEReadOnlyCheck.swift) sequence. The checks
start only when you tap the corresponding action.

The control is useful because a BLE connection in the existing Select Probe
product could coexist with an already-declared External Accessory route.
The [physical main-app and Share results](../ble-tests/PHYSICAL_VALIDATION.md)
show that the fixed BLE check works without linking or declaring External
Accessory in those processes and the tested phone's existing pairing environment.
It does not establish fresh-pairing behavior, BLE job acceptance/upload/printing,
or App Store approval.
The same native owner is reused so differences in framing do not confound the
comparison. The products retain separate system Bluetooth permissions.

Build without signing from the repository root:

```sh
xcodebuild -project ios/BLEOnlyProbe/BLEOnlyProbe.xcodeproj \
  -scheme BLEOnlyProbe -destination 'generic/platform=iOS' \
  -derivedDataPath build/ios-ble-only CODE_SIGNING_ALLOWED=NO build
```

Validation during development: an unsigned generic physical-iOS build passed
for both targets. Built Info.plists contain Bluetooth usage descriptions but
neither `UISupportedExternalAccessoryProtocols` nor `UIBackgroundModes`.
`otool -L` confirms both binaries link CoreBluetooth and do not link
ExternalAccessory. Both targets subsequently built with development signing,
and `devicectl` confirmed installation of Select BLE Check Build 1 on the paired
iPhone beside Select Probe. No app data or pairing was reset. Those build,
installation and package checks alone do not establish a physical connection.

On 2026-11-18 the separate main app and its Share extension each physically
completed the fixed read-only sequence. The main app received its own Bluetooth
permission prompt; the extension was subsequently authorized without another
prompt. Both reported firmware `G1L1FA2105AR`, model `0x48d3`, 227 capability
bytes and unchanged before/after
status (99% battery in the main app, 98% in Share, idle/empty, clock-invalid flag
left set). Each run used 40 TX bytes acknowledged in eight write callbacks and
314 RX bytes. See the [sanitized physical evidence and
limitations](../ble-tests/PHYSICAL_VALIDATION.md). No job, image, print or
persistent printer-setting write was attempted. Existing phone pairing history
was retained; this result does not establish first-time onboarding or App Store
eligibility.

## One-sheet BLE pilot

The distinct, opt-in main app build uses CoreBluetooth for discovery, strict
printer preflight, the complete journaled one-job submission, and read-only
recovery. It uses the same packet bridge and durable coordinator exercised by
the [simulated transfer and interruption suite](../BLE_SUBMISSION.md).
The package uses the ordinary Bluetooth permission. Apple's
[MFi FAQ](https://mfi.apple.com/en/faqs.html) and
[Bluetooth accessory guidance](https://developer.apple.com/library/archive/qa/qa1657/_index.html)
describe standard BLE through CoreBluetooth as outside the MFi program.
App Store distribution remains a separate review question.

1. Open `BLEOnlyProbe.xcodeproj` and choose the **Select BLE Pilot** scheme.
   Xcode selects the `Pilot` configuration. Set up your Apple Account and unlock
   the iPhone as described in the [device setup steps](../README.md#install-select-probe-on-an-iphone).
2. Under **Signing & Capabilities**, enable **Automatically manage signing**
   and assign the same development team to `BLEOnlyProbe` and `BLEOnlyShare`
   for `Pilot`. If the project identifiers are unavailable to your team, set a
   unique `PRODUCT_BUNDLE_IDENTIFIER` for the app's `Pilot` configuration and
   that same identifier with `.Share` appended for the extension's `Pilot`
   configuration. Keep those values for later builds so the phone retains the
   new Pilot's draft and print history.
3. Choose your physical iPhone, run the scheme, and open **Select BLE Pilot**
   on the Home Screen. **Prepare one BLE print** is the trial entry point.
   **Select BLE Pilot** in Photos Share opens its read-only BLE check. If you see
   **Select BLE Check**, that is the default diagnostics app.

Earlier experimental builds enabled the Pilot with build-setting overrides
on the default `BLEOnlyProbe` scheme and used the Check app's ID. Their local
jobs stay in that old installation. Installing Check replaces that earlier
Pilot build and hides its print history from the read-only UI. Keep the earlier
installation available until you have reviewed any unresolved print. The new
Pilot's history starts empty.

### First-device check without paper

[Issue #9](https://github.com/qayshp/zink-probe/issues/9#issuecomment-7325134332)
records the named scheme and separate bundle IDs at `1bfa5b1` (2026-12-01).
Unsigned packaging and side-by-side simulator launch passed. The remaining
check requires permission to install on an iPhone that has never paired to
this Select. Keep existing pairings and journals intact.

1. Record the source revision, build, iOS version, app and Share labels.
   Check that the Pilot app offers **Prepare one BLE print** and its Share
   extension only offers diagnostics.
2. In the app open **Prepare one BLE print**. No photo is needed. Use **Find a
   Select** with the printer awake. Record permission and any pairing prompts,
   discovery and the result of **Check [printer name]** separately. Redact
   personal names and device IDs.
3. Stop after the read-only check. A clock-invalid response establishes a
   connection but blocks readiness. Clock sync writes to the printer and needs
   separate authorization. Keep the one-sheet trial separate too.

For an unsigned build to inspect, use the named scheme on the command line:

```sh
xcodebuild -project ios/BLEOnlyProbe/BLEOnlyProbe.xcodeproj \
  -scheme 'Select BLE Pilot' -destination 'generic/platform=iOS' \
  -derivedDataPath build/ios-ble-pilot CODE_SIGNING_ALLOWED=NO build
```

### First physical trial

Only proceed with explicit approval for one sheet. Check any unresolved
attempt in the previous installation or another app before starting.

1. Use a small, known image and one awake Select with paper loaded.
2. Open **Prepare one BLE print** and tap **Choose photo**. Select an image,
   inspect the preview and use **Rotate left** or **Rotate right** if needed.
   Keep **Preserve edges** if you want room for printer trim. Tap **Save photo
   for printing**. Additional compression controls and file export are under
   **JPEG settings**. The saved photo reopens after app relaunch.
3. Tap **Find a Select**, wait for discovery, then tap **Check [printer name]**
   for your Select. If none is found, wake the printer and tap **Scan again**.
   The pilot runs the identity and readiness checks in sequence and binds the
   draft only after they pass. If the clock is the only blocker, choose **Sync
   printer clock**, confirm **Sync clock only**, then tap **Check printer again**.
   If an earlier unsubmitted draft is already saved for that Select, use
   **Discard earlier draft…** and confirm to remove the older draft. The new
   photo stays saved. Tap **Check printer again** to review it. An uncertain
   earlier print stays blocked and may offer a read-only outcome check.
4. Choose **Review one-sheet print** and inspect the saved preview. **Print
   one sheet…** opens a separate confirmation with **Cancel**. The final
   **Print one sheet** tap authorizes one attempt. The app checks the selected
   printer again before it sends the job. Keep the phone unlocked and the review
   open until the result appears.
5. Check the final protocol outcome and whether the expected photo physically
   emerges. In Build 6, **Share last print report** is available from the
   review for that attempt. It also stays under **Last print attempt** after
   reopening the pilot.
   An uncertain attempt stays blocked. Where a printer job ID and baseline were
   saved, **Check outcome without printing** can observe it after relaunch.
   **Prepare another attempt** is available only after a proved pre-submission
   stop. It creates a new reviewable draft with the same verified JPEG and
   keeps the earlier attempt's outcome. A new one-sheet confirmation is required.

The normal and opt-in Build 2 packages compiled for generic iPhone. Inspection
confirmed that the print UI is only in the opt-in main app. The signed pilot
app and embedded extension also passed signature and entitlement inspection.
Both link CoreBluetooth and omit ExternalAccessory and accessory protocol
declarations. Simulations completed exact 30,374-byte and 554,670-byte
transfers and exercised interruption, process death and duplicate prevention.
Build 3 adds the standalone clock action and durable report. Clock sync opens
a fresh BLE connection, matches firmware, model and the canonical printer ID,
and checks that the Select is idle and its queue is empty. If the clock is
already valid or another condition blocks sync, the action ends before a write.
Success requires both the printer acknowledgement and a status reply with the
invalid-clock flag clear. If the connection ends during the update, the pilot
reports whether the write may have reached the printer or was acknowledged,
and leaves any next action to the user.

The protected journal keeps the outcome separately from the optional BLE
diagnostics. An interrupted session can reopen with a conservative outcome
even if the app closed before diagnostics were saved. Reports use byte counts
and printer counters and omit the JPEG, raw frames and printer identifiers.
Read-only recovery records its own diagnostics alongside the original transfer.

The [clock simulator tests](../ble-clock-tests/main.swift) exercise the exact
session setup and update, mismatched printers, and interruptions on either
side of the acknowledgement. The [authorization and history tests](../authorization-tests/main.swift)
verify the journal after abrupt exits, including completion before the report
can be saved. The opt-in Build 4 main app adds the guided photo and printer
flow, resumable preparation before connecting, and plain-language progress.

### Physical validation without paper

On 2026-11-20, signed pilot Build 4 on an iPhone was tested against an HP
Sprocket Select running firmware `G1L1FA2105AR`. With the Select off, discovery
ended with “No Select found during this scan” and made the scan button available
again. After power-on, the pilot found a service candidate and identified the
invalid clock as the only readiness blocker. The separately confirmed native
BLE clock write was acknowledged and the subsequent status reply cleared the
flag. A fresh read-only check reported the printer ready.

The iPhone prepared a 768 × 1152 JPEG with **Preserve edges** and quality 100,
saved it in the pilot, and reopened the same preview and settings after the
app process was terminated and relaunched. One subsequent scan found no
printer. Its power state during that scan was unconfirmed, and the photo
remained available in the pilot. After the Select was woken, a new scan
identified it as the last verified printer. Fresh read-only checks passed,
and the app bound the saved JPEG to the verified unit. The review displayed
one sheet, the saved layout, and 4:4:4 chroma sampling for that JPEG.
Canceling the final confirmation returned to the review with the draft still
available and the displayed BLE counters unchanged.

The phone had previously discovered this Select. First-time onboarding, image
upload, and one-sheet BLE printing still need a physical trial. This session
sent no print command or JPEG to the printer.

The [Build 4 record](https://github.com/qayshp/zink-probe/commit/35343a65c47227d5ad90cfcfcc9c907a40b95a9c)
predates manual rotation (`6ba70bf`), the revised draft UI (`1409551`) and
the named Pilot scheme. It does not identify what is installed today.

The current main-app workflow is ready for a controlled trial. A small
outside-user pilot still depends on seeing one photo transfer over BLE, exactly
one sheet emerge, and the app report an outcome consistent with that result.
Discovery on a previously unused phone is a separate validation step.

### Simulator validation

The [screen tests](Tests/BLEPilotUITests.swift) exercise the regular pilot
view and journal with a synthetic photo and an in-memory printer. The fixture
supplies Bluetooth discovery and packet I/O so the clock and print coordinator
still process the real protocol. It is compiled only into the opt-in debug
simulator app. From the repository root on a Mac with Xcode and an iOS
simulator runtime, set `SIMULATOR_ID` to the UDID of a dedicated, booted
test simulator from `xcrun simctl list devices booted`. The tests use local
fixture storage. Run only against that simulator.

```sh
xcodebuild -project ios/BLEOnlyProbe/BLEOnlyProbe.xcodeproj \
  -scheme 'Select BLE Pilot' -destination "platform=iOS Simulator,id=$SIMULATOR_ID" \
  -derivedDataPath build/ios-pilot-ui -parallel-testing-enabled NO \
  CODE_SIGNING_ALLOWED=NO test
```

The screen tests cover a saved draft reopening after a failed connection,
clock sync, a canceled confirmation, a fresh review after a proved stop,
an uncertain job blocking a replacement, a rotated draft reopened for review,
and a new draft that replaces an unsubmitted one after explicit discard.
The Photos picker and native BLE discovery use iOS services outside this fixture.
