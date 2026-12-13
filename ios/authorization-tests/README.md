# One-job iOS submission and saved-printer verification

Build 13 verified full native Share preflight and bound-draft save/integrity
on a physical iPhone. Build 14 added explicit submission. The user subsequently
reported one successful Share print. No corresponding transfer trace or exact
source revision for that print is established. The later [saved-printer check
in #8](https://github.com/qayshp/zink-probe/issues/8) was tested offline.

Use the [Select Probe instructions](../README.md#print-one-photo-from-photos)
for an authorized physical trial. For development, start with the
[offline regression tests](#offline-tests-and-simulator-ui).

Read-only diagnostics never grant a print permit. No print starts on sharing,
preparation, saving, review, reconnection, view appearance or app launch. An absent
accessory must be connected through the main app/Settings before confirming.
Clock-invalid preflight still stops; clock sync remains a separate main-app action.
Missing connections, low battery, and busy/paused or queued jobs get follow-up
instructions. The precheck uses a single 60-second budget for the connected
candidates and proceeds past a confirmed identity mismatch. Only the matched
connection can enable confirmation, for up to 60 seconds after checking. A
disconnect or dismissal invalidates it without claiming the draft.

If interrupted or uncertain, **do not create another copy to retry**. The same job
cannot be authorized again. Saved printer drafts offers read-only reconciliation
where the recorded remote job ID permits it. A printer may finish after the phone
loses its connection. Stop connection closes the streams; it is not a verified
physical printer-cancel command. Protocol completion is not proof of physical ejection.

## Durable authorization and restricted output

`JobJournal.authorizePrintOnce` checks the exact immutable metadata shown in review,
validates the saved JPEG, and commits one `print_attempts` row in a FULL-synchronous
transaction. A competing confirmation or reopening cannot issue another permit.
The returned `PrintPermit` cannot be decoded/recreated from that row; it has a
locked one-use in-memory state and a guarded SQLite reserved → started transition.
There is no reusable/global print permission.

`NativeAccessoryAdapter.submitOnce` is called only by the confirmation button.
The normal coordinator loads the saved bytes/identity and rechecks readiness and
firmware. `SingleJobFrameGate` then permits only:

- The existing read-only preflight/observation payloads.
- One journaled PrintStart for the saved JPEG's exact size and JPEG MIME.
- Journaled properties for that remote job, exactly one copy and the fixed name.
- Journaled FileWrite payloads matching the saved JPEG slice, acknowledged offset
  and handle, with an optional single empty final at end-of-file.

The pending request's digest/opcode, job/image/device identity and firmware must
match before any mutating frame byte reaches OutputStream. Only exact remaining
suffixes are allowed after partial writes. Already used mutation positions cannot
be replayed. Clock/configuration/factory/firmware commands remain blocked. Native
diagnostics/recovery use the unchanged `ReadOnlyFrameGate`, not the print gate.

The owner serializes stream events, supports backpressure and fragmented replies,
and closes once on completion/error/cancellation. UI progress publishes changed
values only. The result sheet owns its state independently of the list row, so
archiving a completed draft does not remove its active result screen.

Each exchange is bounded to ten seconds and the entire attempt to 300 seconds,
including opening both streams within ten seconds. Cumulative print-session RX is
bounded to 32 MiB; individual frames retain the 4096-byte payload bound. No retry,
reconnect, resume, background transfer or automatic clock sync is added.

An orderly failure with **no job claim** records `notSubmitted`; this proves this
core generated no mutation. That spent job ID cannot be reauthorized, but the user
can explicitly discard the unsubmitted draft. Any claim/pending mutation remains
uncertain and cannot be discarded. An abrupt exit with reserved/started permission
also stays blocked; absence of an acknowledgement is never treated as permission
to resend. Verified completion releases the printer reservation but permanently
retains that job ID and authorization history. Another explicitly prepared UUID
is another job/copy, not a retry of the previous one.

This protection uses the extension's existing fixed, protected, backup-excluded
store. No physical store or user draft was cleared during testing. Deleting app
data, another database/host or changing this implementation bypasses local safeguards;
the printer does not provide an exactly-once contract.

## Offline tests and simulator UI

```sh
mkdir -p build
swiftc ios/PrintCore/*.swift ios/authorization-tests/main.swift -o build/ios-authorization-tests
build/ios-authorization-tests
```

Tests use an actual generated sRGB JPEG, temporary SQLite journals and an in-memory
duplex through the same stream driver/print gate used by native submission. They
cover successful one-copy/exact-byte transfer, one-byte fragments, optional empty
final, lost start/properties/final replies, wrong printer, paused preflight,
cancellation after PrintStart, every first-mutation frame prefix, read-only recovery,
reuse refusal, review mismatch, failed authorization storage, five abrupt process
exits (reserved, started, pending, uploaded and completed), and competing
process confirmations.
The saved-review regression checks two simulated Selects with identical names and
different wire identities. It rejects the other Select and a disconnect/reconnect
before confirmation without consuming a permit or sending the photo. It also
checks a changed firmware, an expired confirmation, and a clock-invalid response
on the new post-confirmation session. The new check was tested offline. Two
physical same-name Selects and a physical disconnect at confirmation remain
unverified.
Existing coordinator/journal/accessory/Share-flow tests remain in CI.

The simulator-only **Saved print test** opens the actual saved-draft/review views.
Its confirmation uses a fixed in-memory duplex, never EASession. A synthetic draft
can be seeded with the test executable's `prepare <simulator-only-jobs.sqlite>`
mode. Production builds contain neither that entry nor the memory-print button.
UI simulation reached completed with the same saved UUID, full acknowledged JPEG,
one consumed confirmation, and a result sheet that remained visible after archival.
Synthetic simulator fixtures were isolated/reset for UI runs; those are not live
printer journals. No uninstall or physical-store reset is performed for the update.

![Completed one-job simulator attempt](completed-simulator.jpg)

The simulator UI is not a physical Share-host lifecycle test. Locked-phone behavior,
actual disconnection during upload, extension termination and physical completion
remain separate evidence to collect. Keep authorized attempts in the foreground.

Local suites and iOS core typechecking passed, as did the simulator build/run and
signed physical iPhone app/extension build. `devicectl` confirmed installation of
Build 14 at that milestone. Installation did not launch a session or submit a print.
