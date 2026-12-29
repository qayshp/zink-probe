# Select research guide

Use the [driver roadmap](DRIVER_ROADMAP.md) for ongoing work and the
[portable job engine](PORTABLE_JOB_ENGINE.md) for current submission rules.
The reports below preserve what was known **at the time of each experiment**.
Their permissions, next steps and local log paths belong to those runs.
An earlier one-sheet authorization never carries forward to another run.

For a historical comparison, `git show <revision>:<relative-path>` reads the
original evidence without switching branches. The 2026 records entered Git
on Oct 20 (capabilities `d08a534`, APK `5cee79b`), Oct 22 (CAL-02 `d25ca2b`),
Oct 23 (thermal trace `6b5c420`), Oct 24 (CAL-03 `5d8e96b`), Nov 1
(BLE dispatch `9bfcc97`) and Nov 18 (iPhone reads `9400d31`). These identify
report revisions. Use each report for the hardware, software and test date.

## Find the evidence by question

| Question | Start here | What the evidence supports |
| --- | --- | --- |
| What does this field mean? | [First Select investigation](INVESTIGATION.md) → [newer APK comparison](NEWER_APK.md) | Physical BLE and RFCOMM responses plus two generations of Android definitions. See corrections below. |
| Why did readiness or power status change? | [Sleep and reconnect](VALIDATION.md), [USB power transitions](POWER_STATE_VALIDATION.md), [reversible settings tests](SETTINGS_RESEARCH.md), [iOS clock check](ios/README.md) | A quiet interval alone cannot prove sleep. The firmware can report charging at 100%. Clock sync is a separate write that cleared the time-invalid flag. |
| Does a device name imply support? | [Family names, acronyms and profiles](NAMING_AND_DEVICE_FAMILIES.md) | The app maps Grand Bahama to Select. Profiles for other models are research leads. |
| Which operations make a print? | [Android transaction trace](PRINT_TRANSACTION.md) → [CAL-02](experiments/calibration/FIRST_PRINT.md) → [CAL-03](experiments/calibration/CAL03_PRINT.md) | Static branches and synthetic serialization are distinct from two successful physical RFCOMM examples. Upload completion alone cannot confirm paper output. |
| Can iOS use BLE? | [BLE feasibility](experiments/ble-printing/README.md) → [iPhone reads](ios/ble-tests/PHYSICAL_VALIDATION.md) → [BLE pilot](ios/BLEOnlyProbe/README.md#one-sheet-ble-pilot) | Physical preflight and simulated transfer. The [reported iPhone print](ios/README.md) used External Accessory. Physical BLE submission remains unverified. |
| Why defer an Android product? | [Official app Share test](ANDROID_SHARING.md) | The existing app accepted an image in the tested emulator after terms acceptance. Hardware printing and other app versions were outside that test. |

### Corrections worth carrying forward

- `0x3A` reads metrics. `0x2A` discovers features. Decode status against
  the printer's capability table and retain unknown raw values. The pairing
  characteristic stalled an early session and stays out of routine reads.
- Identity tag 13 is the app's setup-version marker. Tag 14 (`0x0E`) is
  `BornOnDate`, exposed as `born_on_timestamp`. The app says “First Print”,
  but that label alone cannot establish when the device initialized the field.
- The macOS `zink-probe probe --extended` and `zink-probe probe --investigate` paths contact
  hardware. They read configuration or capabilities and metrics without
  printing or writing persistent settings. `settings-test` changes settings.

## Images, calibration and firmware

1. Follow the [editor stage](EDITOR_PIPELINE.md), [Android renderer](ANDROID_RUNTIME.md)
   and [Python comparison](PYTHON_IMAGE_PREPARATION.md) for parity on prepared
   inputs. The [production image API](IMAGE_PREPARATION.md) also handles file
   orientation and color management. Its 768 × 1152 input raster does not
   establish physical DPI, heater count or acceptance of other dimensions.
2. [CAL-01](experiments/calibration/README.md) stayed offline.
   [CAL-02 photographs](experiments/calibration/PHOTO_ANALYSIS.md) and
   [scale checks](experiments/calibration/SCALE_PEN_ANALYSIS.md) inform the
   [Preserve edges policy](PRESERVE_EDGES.md). Its 48-pixel inset is a
   conservative choice, with no guarantee of identical margins on every sheet.
3. [JPEG comparisons](JPEG_QUALITY_AND_FORMATS.md) explain why the
   [CAL-03 chart](experiments/calibration/REVISION_3.md) was printed at quality
   100 with 4:4:4 sampling. Use the [actual JPEG](experiments/jpeg-quality/q100-444-optimized.jpg)
   for comparison. B / TWO emerged first. The [two photographs](experiments/calibration/CAL03_PHOTO_ANALYSIS.md)
   capture both printer and camera response. The two sheets used different
   artwork, so they cannot establish a quality gain from encoding alone.
4. Follow [color diagnostics](FIRMWARE_COLOR_DIAGNOSTICS.md) →
   [lookup tables and factory paths](FIRMWARE_LUT_TRACE.md) →
   [thermal schedules](FIRMWARE_THERMAL_TRACE.md). Isolated execution used
   **G1L1FS2105AR**. The tested printer reported **G1L1FA2105AR**. Exact
   equivalence and single-dye activation remain unknown. Reapplying firmware
   corrections on the host risks correcting twice. Avoid factory routes,
   including the path that clears counters.

## Reproduce without hardware or vendor files

From the repository root in an activated Python 3.11+ environment with
`python -m pip install -e ".[images,dev]"`, run the relevant checks.

```sh
python -m unittest discover -s experiments/firmware
python -m unittest discover -s experiments/python-render
python -m unittest discover -s experiments/calibration
python -m unittest discover -s ios/photo-tests/evidence/iphone-calibration
python -m pytest -q tests/test_session_audit.py tests/test_windows_receipt.py
```

These check synthetic firmware math and parsers, independent rendering and
bounded print plans against local fixtures. They do not run vendor code or
replay live traffic. Use [the Python harness](experiments/python-render/README.md)
for pinned comparison dependencies. Avoid running historical senders or
deleting attempt records to recreate a test.

## Offline evidence checks

Use the synthetic tests above first. The following tools were recovered from
local experiments. They accept explicit local inputs and print summaries.
Use private archive copies only. A passed check describes the supplied
records. It cannot prove trace completeness, authorize a retry or establish
that a sheet emerged.

| Evidence | Reproduction and boundary |
| --- | --- |
| [Diagnostics](VALIDATION.md) and [USB power](POWER_STATE_VALIDATION.md) | `python -B experiments/audit_session.py TRACE.jsonl` reassembles outbound messages and applies the current allowlist, using recorded RX messages for read handles. It counts requests and compares available observations. A failed probe can still have allowed requests. A missing comparison is unknown. |
| [Settings round trip](SETTINGS_RESEARCH.md) | Add `--settings-test` only for that historical log. The [same checker](experiments/audit_session.py) permits only explicitly logged sleep or LED values during their grant, and requires revocation. Check the original report separately for readback and restoration. No writes are sent. |
| [First CAL-02 upload](experiments/calibration/FIRST_PRINT.md) | `python -B experiments/calibration/audit_cal02.py TRACE.jsonl` checks the historical RFCOMM exchange, both RX layers, exact JPEG, single copy and every acknowledgement. Compare with [public counts](experiments/calibration/package-v2/first-print-evidence.json). The pinned job and handle are specific to this session. |
| [Windows receipt](examples/windows-print-queue/FIRST_PRINT.md#check-an-archived-receipt-offline) | Check one archived completed job against its standalone SQLite backup, manifest and frames. The public receipt alone lacks the private inputs. |
| [iPhone export comparison](ios/photo-tests/evidence/iphone-calibration/README.md#repeat-the-comparison-offline) | Compare explicitly labelled JPEGs against the two public source PNGs. The quality setting comes from the operator. Sampling comes from the file. |

**What was consolidated on 2026-12-29.** The tracked [charts](experiments/calibration/README.md),
[image examples](examples/image-preparation/README.md), [firmware analyzers](experiments/firmware/)
and platform reports already covered the main results. The two original
[Windows synthetic JPEGs](examples/windows-print-queue/README.md) now accompany
their PNG previews. Other intermediate exports can be recreated from the
[quality experiment](experiments/jpeg-quality/README.md) and
[Apple test fixtures](ios/PHOTO_PREPARATION.md). Earlier geometry and
emulation drafts were superseded by those analyzers. Machine-specific pairing,
sleep, queue restart and capture scripts can change real systems. Keep the
[Windows](experiments/windows-adapter/README.md), [Mac activation](MACOS_PRINT_QUEUE.md#on-demand-capture-verification)
and [Linux restart](examples/linux-print-queue/README.md) procedures and limits
instead of copying those scripts. The [comparison repositories](NAMING_AND_DEVICE_FAMILIES.md)
are independent sources. Native builds pin PAPPL and libcups in
[CI](.github/workflows/native-queue.yml). No adjacent checkout or ignored
directory is required for the synthetic tests.

## If a deeper reproduction needs an external artifact

Keep private inputs and tool output outside version control, for example
under ignored `logs/`. A fresh clone will not contain the original captures.

- **Android.** Use an authorized copy of the package identified in
  [the APK record](NEWER_APK.md). Check the base APK hash, package, version
  code and signing certificate before comparing. Download endpoints can change.
  The [renderer harness](experiments/android-render/README.md) also needs
  matching splits on a dedicated emulator. The older APK in
  [the first investigation](INVESTIGATION.md) was only inspected statically.
- **Firmware.** The [Select catalog snapshot](experiments/firmware/provenance.json)
  and [other-family comparison](experiments/firmware/variant-comparison.json)
  record original URLs, filenames and SHA-256 values. If authorized copies
  are available, match hashes before following the relevant offline trace.
  Matching a hash identifies the input. Vendor signatures were not verified.
  Never install these research inputs on a printer.
- **iOS.** The [IPA study](IOS_EXPLORATION.md) describes official acquisition
  with the developer's own Apple account and the encrypted-code limit.
  The [independent transport work](ios/TRANSPORT_TRACE.md) records what
  could be checked without access to the vendor app's protected code.
- **Private observations.** If an input is missing, ask the maintainer for
  a sanitized summary or a synthetic fixture, giving the report, date and
  field or comparison needed. Leave the result marked unreproduced if
  unavailable. Keep photos, identifiers, raw frames, signing material,
  account data, vendor binaries and extracted code out of issues and Git.
