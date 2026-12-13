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
  Follow the [task checks](CONTRIBUTING.md#choose-one-path) for lint, simulation,
  native and iOS work. Report skipped checks and evidence limits.

## Definition of done

In the same change or pull request, update the affected guide, decision or
experiment alongside the work. Put significant verification and remaining
gaps in [status](STATUS.md) with date, source revision, method and evidence.
Link the issue for the next acceptance check. Change the roadmap when direction
or dependencies change. Preserve older findings with corrections and point
to the newer result. Keep operational instructions reproducible without chat,
local paths or a particular assistant. Routine changes need only the relevant
updates. For a milestone, use the [review procedure](CONTRIBUTING.md#milestone-review).
