# Working on Zink Probe

Zink Probe is an independent HP Sprocket Select driver pilot. Start with
[README](README.md), check the dated [status](STATUS.md) against the checkout,
then use [Contributing](CONTRIBUTING.md) for a clean baseline and task map.
Read only the relevant [roadmap](DRIVER_ROADMAP.md) issue or
[research record](RESEARCH.md) before changing a path.

- Desktop preparation is offline. The CLI and local IPP worker use the same
  Python job engine over Classic Bluetooth. iOS uses a separate Swift
  coordinator. A successful test of one transport does not validate another.
- Preserve the Select model and identity checks, read-only allowlists, explicit
  live gates and durable claims before sending. Never turn an uncertain result
  into an automatic retry or clear a journal to get past it.
- Default to simulation. No hardware, installed queue changes, clock or settings
  writes, real jobs or releases as a side effect of development. Get specific
  permission for the affected operation. An earlier print approval covers only that attempt.
  Keep private identity, captures, photos, credentials and vendor binaries out of Git.
- From the root in a fresh Python 3.11+ environment, install
  `python -m pip install ".[images,dev]"`, then run `python -m pytest -q`.
  See the [paperless baseline](CONTRIBUTING.md#paperless-baseline) for a simulated job.
  Follow the [task checks](CONTRIBUTING.md#choose-one-path) for lint, simulation,
  native and iOS work. Report skipped checks and evidence limits.

## Definition of done

Update the affected guide, rationale or experiment in the same change or PR.
For significant work, leave [status](STATUS.md) with date, revision, method,
evidence, limits and the next acceptance check. Distinguish source, release
and [actual installations](STATUS.md#installed-and-scheduled-state), including
triggers and unknowns. Update the roadmap for agreed direction or dependencies.
Preserve superseded findings with links to corrections. Keep reusable analysis
and synthetic tests in Git, [private inputs](RESEARCH.md#offline-evidence-checks)
outside it. Review public metadata, logs and artifacts before sharing.
Use relative links and portable commands that need no chat history or specific
assistant. Routine changes need only relevant updates. At milestones use the
[review procedure](CONTRIBUTING.md#milestone-review).
