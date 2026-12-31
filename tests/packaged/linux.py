"""Exercise genuine release packages on empty, disposable Ubuntu Actions runners."""

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from PIL import Image

CUPS = "/run/cups/cups.sock"
OLD, NEW = "0.1.0rc2", "0.1.0rc3"


def run(*args):
    return subprocess.check_output(args, text=True, timeout=90).strip()


def systemctl(*args):
    return run("systemctl", "--user", *args)


def snapshot(root):
    return {
        p: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (root / "jobs").rglob("*")
        if p.is_file()
    }


def pid(unit):
    return int(systemctl("show", unit.name, "--property=MainPID", "--value"))


def check_sources(smoke, service, version):
    """Isolate the Ubuntu tray discrepancy with Validate-Job, without a page."""
    attr = smoke.attribute
    # Match a borderless 58 by 87 mm media-col, changing only the source.
    media = (
        attr(0x34, "media-col", b"")
        + attr(0x4A, "", "media-size")
        + attr(0x34, "", b"")
        + attr(0x4A, "", "x-dimension")
        + attr(0x21, "", 5800)
        + attr(0x4A, "", "y-dimension")
        + attr(0x21, "", 8700)
        + attr(0x37, "", b"")
    )
    for edge in ("bottom", "left", "right", "top"):
        media += attr(0x4A, "", f"media-{edge}-margin") + attr(0x21, "", 0)
    results = {}
    for tray in ("main", "auto"):
        status, _ = smoke.exchange(
            service.port,
            4,
            attrs=attr(0x49, "document-format", "image/urf")
            + attr(0x22, "ipp-attribute-fidelity", b"\x01"),
            job_attrs=media
            + attr(0x4A, "", "media-source")
            + attr(0x44, "", tray)
            + attr(0x37, "", b""),
        )
        results[tray] = status
    print(service.layout, version, "Validate-Job", results)
    assert results["main"] == 0, results
    return results


def capture(helper, smoke, service, version, source, count):
    """Verify the loaded binary, worker, configuration and destination before IPP."""
    root, unit = service.root, service.unit
    assert helper.inspect(root, unit, service.layout) == service
    assert helper.worker_version(service.python) == version
    # Type=simple returns before a resident bridge necessarily starts listening.
    # Retry the capability query only. A socket unit wakes on this first query.
    deadline = time.monotonic() + 15
    while True:
        try:
            assert smoke.exchange(service.port, 11)[0] == 0
            break
        except ConnectionRefusedError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)
    process = pid(unit)
    assert process > 0
    proc = Path("/proc") / str(process)
    assert (proc / "exe").resolve() == service.binary
    argv = (proc / "cmdline").read_bytes().split(b"\0")
    assert argv[1:3] == [os.fsencode(service.python), os.fsencode(root / "config.json")]
    assert argv[6] == str(service.port).encode()
    assert (b"--on-demand" in argv) == service.on_demand

    # Exercise the packaged worker directly over IPP. CUPS registration and
    # idle state are checked by inspect(). Distribution-specific PDF filters
    # are a separate test, and lpstat "completed" includes aborted jobs.
    jobs = root / "jobs"
    initial = set(jobs.iterdir())
    assert len(initial) == 2 * count
    trays = check_sources(smoke, service, version)
    tag = uuid4().hex
    attrs = smoke.attribute(0x49, "document-format", "image/jpeg")
    attrs += smoke.attribute(0x42, "job-name", "ZinkCapture-" + tag)
    status, values = smoke.exchange(
        service.port,
        2,
        attrs=attrs,
        job_attrs=smoke.attribute(0x23, "print-quality", 5),
        payload=source.read_bytes(),
    )
    assert status < 0x100, (status, values)
    request = int.from_bytes(values["job-id"][0], "big")
    state = smoke.wait_job(service.port, request)
    assert state == 9, (version, request, state)
    added = set(jobs.iterdir()) - initial
    assert len(added) == 1, (version, request, added)
    (job,) = added
    receipt = json.loads((job / "result.json").read_bytes())
    assert receipt["state"] == "captured" and receipt["bluetooth_opened"] is False
    assert receipt["preparation_mode"] == service.layout
    assert receipt["capture_tag"] == tag and receipt["ipp_quality"] == 5
    assert not list(root.rglob("frames.jsonl"))
    assert helper.inspect(root, unit, service.layout) == service
    digest = hashlib.sha256((job / "image.jpg").read_bytes()).hexdigest()
    print(service.layout, version, request, "Bluetooth closed, JPEG SHA-256", digest)
    # Check the distinct system spooler path as well. lpstat completed can
    # include aborted jobs, so require CUPS state 9 plus a new worker receipt.
    _, queue, _ = service.template()
    prior = set(jobs.iterdir())
    request = run(
        "lp",
        "-d",
        queue,
        "-n",
        "1",
        "-t",
        "ZinkTest-" + tag,
        "-o",
        "media=58x87mm.Borderless",
        # Ubuntu 24.04 can pass media-source=auto to the one-tray bridge,
        # whose driver declares only main. PAPPL also advertises auto.
        "-o",
        "InputSlot=Main",
        "-o",
        "media-source=main",
        "-o",
        "print-scaling=fit",
        "-o",
        "print-quality=5",
        "-o",
        "print-color-mode=color",
        "-o",
        "orientation-requested=3",
        source.with_suffix(".pdf"),
    )
    job_id = int(request.split()[3].rsplit("-", 1)[1])
    deadline = time.monotonic() + 65
    while True:
        status, values = smoke.exchange(
            631,
            9,
            resource=f"/printers/{queue}",
            attrs=smoke.attribute(0x21, "job-id", job_id)
            + smoke.attribute(0x44, "requested-attributes", "job-state"),
        )
        assert status < 0x100, (request, status)
        state = int.from_bytes(values["job-state"][0], "big")
        if state >= 7 or time.monotonic() > deadline:
            break
        time.sleep(0.25)
    assert state == 9, (request, state)
    (pdf_job,) = set(jobs.iterdir()) - prior
    report = json.loads((pdf_job / "result.json").read_bytes())
    assert report["state"] == "captured" and report["bluetooth_opened"] is False
    assert report["preparation_mode"] == service.layout
    assert helper.inspect(root, unit, service.layout) == service
    pdf_hash = hashlib.sha256((pdf_job / "image.jpg").read_bytes()).hexdigest()
    assert pdf_hash == report["sha256"]
    print(
        service.layout,
        version,
        request,
        "CUPS completed, Bluetooth closed, JPEG SHA-256",
        pdf_hash,
    )
    return (digest, pdf_hash, trays), process


def rehearse(trial, helper, smoke, layout, source):
    on_demand = layout == "preserve-edges"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    home = Path.home().resolve()
    root, unit = helper.service_paths(home, "linux", layout)
    socket_unit = unit.with_suffix(".socket")
    target = socket_unit if on_demand else unit
    worker = trial / "worker/bin/python"
    older = helper.Service(
        root, unit, layout, trial / "old/bridge/zink-ipp", worker, port, on_demand
    )
    template, queue, uri = older.template()
    for path in (root, unit, socket_unit):
        assert not os.path.lexists(path)
    for path in (unit, socket_unit):
        state = subprocess.run(
            ["systemctl", "--user", "show", path.name, "-p", "LoadState", "--value"],
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert state.stdout.strip() == "not-found", (path.name, state)
    assert queue.lower() not in run("lpstat", "-e").lower().split()
    subprocess.run(
        [
            worker,
            "-I",
            trial / "old/setup/native/install_linux_capture.py",
            "--binary",
            older.binary,
            "--python",
            worker,
            "--layout",
            layout,
            "--port",
            str(port),
            *(["--on-demand"] if on_demand else []),
        ],
        check=True,
        timeout=120,
    )
    assert unit.read_bytes() == template
    config = (root / "config.json").read_bytes()
    register, enable = helper.linux.registration_commands(queue, port, "CI capture")

    def admin(cmd, *args):
        run("sudo", "-n", cmd, "-h", CUPS, *args)

    admin(*register)
    try:
        helper.linux.wait_for_ppd(queue)
        admin(*enable)
        print(run("lpoptions", "-p", queue, "-l"))
        baseline, active = capture(helper, smoke, older, OLD, source, 0)
        previous = snapshot(root)
        binary = trial / "new/bridge/zink-ipp"
        args = (
            home,
            "linux",
            layout,
            OLD,
            NEW,
            binary,
            trial / "new" / f"zink_probe-{NEW}-py3-none-any.whl",
        )
        assert helper.upgrade(*args) == "ZINK_UPDATED"
        assert helper.upgrade(*args) == "ZINK_CURRENT"
        assert pid(unit) == active
        (generation,) = (root / "runtime").iterdir()
        assert (generation / "zink-ipp").read_bytes() == binary.read_bytes()
        backup = (generation / "previous-service").read_bytes()
        assert backup == template
        upgraded = helper.Service(
            root,
            unit,
            layout,
            generation / "zink-ipp",
            generation / "venv/bin/python",
            port,
            on_demand,
        )
        assert unit.read_bytes() == upgraded.template()[0]
        (generation / "tested-service").write_bytes(unit.read_bytes())
        for phase, (service, version) in enumerate(((upgraded, NEW), (older, OLD)), 1):
            if version == OLD:
                restore = unit.with_suffix(".restore")
                with restore.open("xb") as out:
                    out.write(backup)
                restore.replace(unit)
            systemctl("daemon-reload")
            systemctl("restart", unit.name)
            assert (root / "config.json").read_bytes() == config
            assert systemctl("is-active", target.name) == "active"
            digest, current = capture(helper, smoke, service, version, source, phase)
            assert digest == baseline and current != active
            active = current
            assert previous.items() <= snapshot(root).items()
            previous = snapshot(root)
        assert len(list((root / "jobs").iterdir())) == 6
        print(layout, "RC2 to RC3 to RC2 verified, all earlier job files preserved")
    except Exception:
        subprocess.run(["lpstat", "-l", "-p", queue], timeout=10)
        subprocess.run(
            ["sudo", "-n", "tail", "-100", "/var/log/cups/error_log"], timeout=10
        )
        log = root / "bridge.log"
        if log.is_file():
            print(log.read_text(errors="replace")[-4096:])
        subprocess.run(
            ["journalctl", "--user", "-u", unit.name, "-n", "20", "--no-pager"],
            timeout=15,
        )
        raise
    finally:
        assert run("lpstat", "-v", queue) == f"device for {queue}: {uri}"
        admin(register[0], "-x", queue)
        systemctl("disable", "--now", target.name)
        if on_demand:
            systemctl("stop", unit.name)
            socket_unit.unlink()
        unit.unlink()
        systemctl("daemon-reload")


def main():
    if not (
        __debug__
        and sys.platform == "linux"
        and os.getuid() != 0
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    ):
        raise SystemExit("Requires an unoptimized Python on a disposable GitHub runner")
    os.environ.update(LC_ALL="C", CUPS_SERVER=CUPS)
    os.umask(0o077)
    trial = Path(os.environ["ZINK_TRIAL"]).resolve()
    assert Path(sys.prefix).resolve() == trial / "worker"
    sys.path.insert(0, str(trial / "new/setup/native"))
    import smoke
    import upgrade_posix_capture as helper

    before = run("lpstat", "-e")
    default = run("lpstat", "-d")
    source = trial / "control.jpg"
    image = Image.new("RGB", (768, 1152), (20, 90, 180))
    image.paste((220, 80, 20), (38, 52, 460, 400))
    image.save(source, quality=100)
    image.save(source.with_suffix(".pdf"), resolution=768 * 25.4 / 58, quality=100)
    for layout in ("fill", "preserve-edges"):
        rehearse(trial, helper, smoke, layout, source)
    assert run("lpstat", "-e") == before and run("lpstat", "-d") == default
    print("Removed both disposable registrations and services, default unchanged")


if __name__ == "__main__":
    main()
