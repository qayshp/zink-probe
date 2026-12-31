# Desktop RC3 package rehearsal

The [hosted test](../../.github/workflows/packaged-upgrade.yml) runs on pushes
affecting this test or its workflow on `validation/desktop-rc3`. It does not
build the driver or create a release. The [input pins](download.py) select
the [published RC2](https://github.com/qayshp/zink-probe/releases/tag/v0.1.0rc2)
and [verified RC3 draft assembly](https://github.com/qayshp/zink-probe/actions/runs/52930566426)
at `efef7c2`. The archived artifact expires 2027-01-30 UTC. A different
candidate requires independent review of the source, input run, artifact
digest and manifest hashes before changing the pins.

Use empty GitHub-hosted runners only. These tests create and remove real
capture queues. They require fresh system services, an unused account and
no printer hardware. Never point them at a personal installation.

- [Windows](windows.ps1) uses the bundled installers, native runtime,
  Task Scheduler, spooler, capture validator and saved previous action.
- [Ubuntu x64 and ARM64](linux.py) use the packaged wheel and bridge, user
  systemd, CUPS and saved previous service definition. Borderless is
  resident. Preserve edges uses socket activation. The worker uses Ubuntu's
  system Python in a private environment. An interpreter with mode 0777
  from the hosted tool cache correctly failed the upgrade check. For PDF
  jobs request the declared main tray with `-o InputSlot=Main -o media-source=main`.
  Ubuntu CUPS 2.4.7 otherwise sent `media-source=auto` on both architectures
  and RC2 rejected the job before creating a receipt. Compare the main
  and auto responses to IPP Validate-Job separately at all three stages.
  [Issue #12](https://github.com/qayshp/zink-probe/issues/12) tracks this
  limitation in the default CUPS path.

Each layout must capture the same control on RC2, on RC3 after reload and
on RC2 after restoring the backup. Check the installed version, active
listener, retained port, configuration and older job files. Repeating the
upgrade must recognize the staged runtime. Compare output JPEGs byte for byte
with the same direct IPP input at all three stages. Linux also compares three
PDF captures through CUPS. Windows redraws a PrintDocument on each call.
Check its swatches, geometry, preview and receipt, and reject a mean absolute
difference above three levels in any RGB channel versus the RC2 baseline.
Bluetooth must stay closed and temporary registrations must be removed.
The tests call the upgrade helpers explicitly. Daily
scheduling, release discovery, a fresh login and physical printing are
separate checks.
