"""Migrate a real alpha.2 installation to the exact alpha.3 package."""
import asyncio
from contextlib import closing
from datetime import datetime
import json
import math
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import check_04
from check import ENTRY, SOURCES, mark, until

check_04.VERSION = "0.1.0-alpha.3"
PackageLab = check_04.PackageLab


def version(path):
    return json.loads((path / "manifest.json").read_text())["version"]


def replace(target, source):
    shutil.rmtree(target)
    shutil.copytree(source, target)


def write_atomic(phase, path):
    code = """
import atomicwrites, os, signal, sys
from pathlib import Path
from custom_components.powerfusion.energy_store import write_total
from custom_components.powerfusion.longitudinal import Aggregate, Horizons
def crash(*a, **k):
    os.kill(os.getpid(), signal.SIGKILL)
if sys.argv[1] == "before":
    atomicwrites.replace_atomic = crash
else:
    atomicwrites._sync_directory = crash
h = Horizons(1000.)
h.add(Aggregate.interval(1000., 1060., 60., 2., 4., 60.))
write_total(Path(sys.argv[2]), 9., h.snapshot())
"""
    proc = subprocess.run([sys.executable, "-c", code, phase, str(path)], cwd="/workspace", timeout=15)
    assert proc.returncode == -9


async def atomic(directory):
    sys.path.insert(0, "/workspace")
    from custom_components.powerfusion.energy_store import read_ledger, write_total
    from custom_components.powerfusion.observation import ObservedAvailability
    from custom_components.powerfusion.runtime import Runtime

    path = directory / "check-atomic"
    for phase in ("before", "after"):
        write_total(path, 7.)
        write_atomic(phase, path)
        total, restored = read_ledger(path)
        assert path.stat().st_mode & 0o777 == 0o600
        if phase == "before":
            assert (total, restored) == (7., None)
        else:
            assert total == 9. and restored[4][3:5] == [2., "4.0"]
    valid = path.read_bytes()
    path.write_text('{"version":1,"total_wh":9,"longitudinal":"broken"}')
    try:
        read_ledger(path)
    except ValueError:
        pass
    else:
        raise AssertionError("corrupt aggregate accepted")
    path.write_bytes(valid)
    total, restored = read_ledger(path)

    class Fixture:
        async_add_executor_job = staticmethod(asyncio.to_thread)

    simulated = [1070.]
    engine = ObservedAvailability(0., 1., total, restored, clock=lambda: simulated[0])
    runtime = Runtime(Fixture(), path, engine)
    assert not runtime._dirty()
    for t, val in ((1., 1000), (12., 1003), (24., 1005)):
        simulated[0] = 1070. + t
        engine.report(t, "energy", val, "Wh")
    with (patch("atomicwrites._sync_directory", side_effect=OSError("test fsync after rename")),
          patch("custom_components.powerfusion.runtime._LOGGER"),
          patch("homeassistant.util.file._LOGGER")):
        assert not await runtime._save() and runtime.committed_wh == 9.
    written = path.read_bytes()
    assert await runtime._save() and path.read_bytes() == written and not runtime._dirty()
    data = read_ledger(path)
    assert data[0] == engine.total_wh and data[1][4][4] == "9.0"
    assert engine.observation.telemetry.storage_errors == 1
    mark("atomic extended ledger: SIGKILL before/after rename; idempotent retry after failed directory sync")


def measure_abstention(lab, ledger, source, ids, durable):
    """Count observed atomic replacements while only the follow-up evolves."""
    def checked():
        with ledger.open("rb") as file:
            stat = os.fstat(file.fileno())
            contents = json.load(file)
        assert contents["total_wh"] / 1000. == durable
        return (stat.st_ino, stat.st_mtime_ns), stat.st_size

    signature, _ = checked()
    since = time.monotonic()
    checkpoints = bytes_written = 0
    increment = 0
    while time.monotonic() - since < 47:
        increment += 1
        lab.set_state(source, 49701074 + increment, unit_of_measurement="Wh")
        time.sleep(1.)
        assert lab.value(ids["fixed"]) is None
        current, size = checked()
        if current != signature:
            signature = current
            checkpoints += 1
            bytes_written += size
    elapsed = time.monotonic() - since
    assert 2 <= checkpoints <= 4 and bytes_written > 0
    mark(f"ledger during abstention: {checkpoints} replacements, {bytes_written} serialized bytes "
         f"in {elapsed:.1f} s, unchanged energy")


def exercise(lab):
    dest = lab.path / check_04.REMOTE
    previous = Path("/pf-previous")
    candidate = lab.path / "candidate"
    assert version(previous) == "0.1.0-alpha.2" and version(dest) == "0.1.0-alpha.3"
    shutil.copytree(dest, candidate)
    replace(dest, previous)
    lab.boot()
    lab.onboard()
    assert lab.request("GET", "/api/config")["version"] == "2026.12.1"
    result = lab.request("POST", lab.flow("mqtt"), {
        "broker": "127.0.0.1", "other_settings": {"set_client_cert": False, "set_ca_cert": "off"}})
    assert result["type"] == "create_entry"
    lab.wait_sources()
    a = lab.add("a")
    ids = lab.entities(a)
    assert set(ids) == {"fixed", "energy", "deviation", "error"}
    ea, va = SOURCES["a"]

    def wait_total(expected, description):
        try:
            until(lambda: (v := lab.value(ids["energy"])) is not None
                  and math.isclose(v, expected, abs_tol=1e-12, rel_tol=0), description)
        except AssertionError as err:
            raise AssertionError((expected, lab.state(ids["energy"]), lab.entries())) from err

    def samples(origin, count, step=1):
        for i in range(count):
            lab.set_state(va, 10000 + i % 2)
            lab.set_state(ea, origin + step * i)
            time.sleep(1.1)

    samples(49701100, 13)
    until(lambda: lab.value(ids["energy"]), "alpha.2 committed energy", 20)
    lab.stop()
    ledger = lab.path / ".storage" / f"powerfusion.energy.{a}"
    old = json.loads(ledger.read_text())
    assert old["total_wh"] > 0 and set(old) == {"version", "total_wh"}
    replace(dest, candidate)
    migration_at = time.time()
    lab.boot()
    wait_total(old["total_wh"] / 1000., "unchanged alpha.2 energy")
    assert lab.entities(a) == ids and lab.value(ids["error"]) is None
    def attrs():
        return (lab.state(ids["deviation"]) or {}).get("attributes", {})
    started = datetime.fromisoformat(attrs()["longitudinal_started_at"]).timestamp()
    assert migration_at - .001 <= started <= time.time()
    assert attrs()["freshness"] == "no_result"
    assert attrs()["horizons"]["since_start"]["global"] is None
    mark("migration from actual alpha.2: four IDs, nonzero total, actual new date, no fabricated block")
    lab.wait_sources()
    lab.probe("shorten_control", a)
    samples(49701002, 34, step=2)
    try:
        block = until(lambda: attrs() if attrs().get("freshness") == "fresh" else None, "fresh retained block")
    except AssertionError as err:
        raise AssertionError((lab.diag(a), lab.state(ids["fixed"]), attrs())) from err
    control_value = lab.value(ids["deviation"]), lab.value(ids["error"])
    assert all(value is not None for value in control_value)
    assert block["age_s"] < 15 and block["coverage_pct"] == 100
    for view in block["horizons"].values():
        assert view["comparison_start"] < view["comparison_end"]
        assert view["global"] is not None and view["coherence"] is not None
    report = lab.diag(a)
    assert report["format"] == "powerfusion-summary-v4" and report["timing"]["ha_power_numeric_updates"]
    assert "sensor." not in json.dumps(report) and "497010" not in json.dumps(report)
    assert "horizons" not in report and block["block_end"] not in json.dumps(report)

    lab.set_state(va, "unavailable")
    until(lambda: attrs()["freshness"] == "historical", "historical immediately after observed interruption")
    assert lab.value(ids["fixed"]) is None
    assert control_value == (lab.value(ids["deviation"]), lab.value(ids["error"]))
    assert attrs()["last_valid_at"] == block["last_valid_at"]
    before = lab.probe("reference_probe", a)
    assert before["anchored"]
    rejected = lab.diag(a)["reports"].get("energy_late_ha_event", 0)
    lab.probe("shift_receipt_gate", a, seconds=5)
    lab.set_state(ea, 49701070, unit_of_measurement="invalid-unit")
    until(lambda: lab.diag(a)["reports"].get("energy_late_ha_event", 0) > rejected, "late invalid EAST observed")
    assert lab.probe("reference_probe", a) == {**before, "anchored": False}
    lab.probe("shift_receipt_gate", a, seconds=0)
    lab.set_state(ea, 49701072, unit_of_measurement="Wh")
    until(lambda: lab.probe("reference_probe", a)["anchored"], "new EAST anchor after rejected state")
    assert lab.probe("reference_probe", a)["reference_s"] == before["reference_s"]
    lab.set_state(ea, 49701074, unit_of_measurement="Wh")
    until(lambda: not lab.probe("reference_probe", a)["continuous"], "reference does not bridge the invalid state")
    mark("late invalid EAST cuts independent reference without feeding the power engine")
    lab.probe("shift_control_clock", a, seconds=-3600)
    until(lambda: attrs().get("control_state") == "suspended" and attrs().get("horizons") is None,
          "clock overlap suspends comparisons")
    assert attrs()["age_s"] is None and attrs()["last_valid_at"] == block["last_valid_at"]
    lab.probe("shift_control_clock", a, seconds=0)
    until(lambda: attrs().get("horizons") is not None, "clock recovery restores prior views")
    until(lambda: "longitudinal" in json.loads(ledger.read_text()), "extended ledger persisted")
    lab.request("POST", f"{ENTRY}/{a}/reload", {})
    until(lambda: attrs().get("last_valid_at") == block["last_valid_at"], "same block after reload")
    assert attrs()["freshness"] == "historical"
    assert control_value == (lab.value(ids["deviation"]), lab.value(ids["error"]))
    extended = json.loads(ledger.read_text())
    durable = extended["total_wh"] / 1000.
    assert ledger.stat().st_mode & 0o777 == 0o600 and extended["version"] == 1
    db = lab.path / "home-assistant_v2.db"
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
        counts = {entity: (rows, max_chars) for entity, rows, max_chars in conn.execute(
            "SELECT m.entity_id, count(*), max(length(a.shared_attrs)) "
            "FROM states s JOIN states_meta m USING(metadata_id) "
            "LEFT JOIN state_attributes a USING(attributes_id) "
            "WHERE s.last_updated_ts >= ? AND m.entity_id IN (?, ?, ?) GROUP BY m.entity_id",
            (migration_at, ids["fixed"], ids["deviation"], ids["error"])
        )}
    assert counts[ids["fixed"]][0] > counts[ids["deviation"]][0] > 0
    assert counts[ids["fixed"]][0] > counts[ids["error"]][0] > 0
    mark("fresh → historical, UTC rollback/restore, reload and Recorder (rows, max chars): " +
         repr([counts[ids[key]] for key in ("fixed", "deviation", "error")]))
    measure_abstention(lab, ledger, ea, ids, durable)
    lab.core.kill()
    assert lab.core.wait(timeout=20) < 0
    lab.boot()
    until(lambda: attrs().get("last_valid_at") == block["last_valid_at"], "same block after SIGKILL")
    wait_total(durable, "unchanged total after SIGKILL")
    assert attrs()["freshness"] == "historical"
    assert control_value == (lab.value(ids["deviation"]), lab.value(ids["error"]))
    lab.stop()
    replace(dest, previous)
    lab.boot()
    wait_total(durable, "alpha.2 reads extended ledger")
    assert lab.entities(a) == ids and lab.value(ids["error"]) is None
    lab.wait_sources()
    samples(49701300, 13)
    until(lambda: lab.value(ids["energy"]) > durable, "alpha.2 writes its original format", 20)
    lab.stop()
    rollback = json.loads(ledger.read_text())
    assert set(rollback) == {"version", "total_wh"} and rollback["total_wh"] > extended["total_wh"]
    replace(dest, candidate)
    lab.boot()
    wait_total(rollback["total_wh"] / 1000., "second migration")
    assert datetime.fromisoformat(attrs()["longitudinal_started_at"]).timestamp() > started
    assert lab.entities(a) == ids and lab.value(ids["error"]) is None
    mark("SIGKILL and rollback to alpha.2 preserve total/IDs; remigration starts new control only")
    lab.request("DELETE", f"{ENTRY}/{a}")
    assert not ledger.exists() and not lab.entities(a)
    lab.stop()
    shutil.rmtree(dest)
    lab.boot()
    lab.wait_sources()
    assert not lab.entries()
    mark("entry and integration removed; both synthetic sources preserved")


def main():
    def broker():
        with socket.create_connection(("127.0.0.1", 1883), 1):
            return True
    until(broker, "private MQTT broker", 30)
    with tempfile.TemporaryDirectory(prefix="powerfusion-05-lab-") as directory:
        root = Path(directory)
        asyncio.run(atomic(root))
        lab = PackageLab(root)
        try:
            lab.configuration()
            exercise(lab)
        finally:
            try:
                lab.stop(graceful=sys.exc_info()[0] is None)
            finally:
                lab.log.seek(0)
                log = lab.log.read()
                lab.log.close()
                if sys.exc_info()[0] is not None or " ERROR " in log or "Traceback" in log:
                    print(log, flush=True)
                    if sys.exc_info()[0] is None:
                        raise AssertionError("unexpected Core error")


if __name__ == "__main__":
    main()
