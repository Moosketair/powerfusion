"""Real Core: merged MQTT, equal writes, clock projection and the ledger boundary."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from paho.mqtt import publish
import yaml

from check import ENTRY, SOURCES, mark, until
from check_02 import Lab02


class SharedPayloadLab(Lab02):
    def configuration(self, **kw):
        super().configuration(**kw)
        path = self.path / "configuration.yaml"
        data = yaml.safe_load(path.read_text())
        for item in data["mqtt"]["sensor"]:
            group, kind = item["state_topic"].split("/")[1:]
            item["state_topic"] = f"pf/{group}/merged"
            item["value_template"] = "{{ value_json." + kind + " }}"
        path.write_text(yaml.safe_dump(data))

    def publish(self, group, **values):
        if (status := values.pop("status", None)) is not None:
            publish.single(f"pf/{group}/status", status, qos=1, hostname="127.0.0.1")
        if values:
            publish.single(f"pf/{group}/merged", json.dumps(values), qos=1, hostname="127.0.0.1")

    def set_state(self, entity, value, **attributes):
        attrs = {**self.state(entity)["attributes"], **attributes}
        self.request("POST", "/api/states/" + entity, {"state": str(value), "attributes": attrs})

    def probe(self, service, entry, **data):
        return self.request("POST", f"/api/services/pf_qualification/{service}?return_response",
                            {"entry_id": entry, **data})["service_response"]


def east_only(lab, group, first):
    source = SOURCES[group][0]
    lab.set_state(source, first)
    until(lambda: lab.value(source) == first, "first EAST write")
    time.sleep(10.2)
    lab.set_state(source, first + 2)


def scenario(lab, *, historic_missing=True):
    lab.boot()
    lab.onboard()
    assert lab.request("GET", "/api/config")["version"] == "2026.12.1"
    r = lab.request("POST", lab.flow("mqtt"), {
        "broker": "127.0.0.1", "other_settings": {"set_client_cert": False, "set_ca_cert": "off"}})
    assert r["type"] == "create_entry", r
    lab.wait_sources()
    a, b = lab.add("a"), lab.add("b")
    ai, bi = lab.entities(a), lab.entities(b)
    assert ai.keys() == bi.keys() == {"fixed", "energy", "deviation", "error"}
    for group in ("a", "b"):
        entity = SOURCES[group][1]
        lab.rewrite_state(entity)
        lab.set_state(entity, "4500.0", fixture_attribute=True)
    until(lambda: all(lab.diag(e)["reports"].get("apparent_unproven_equal", 0) >= 2 for e in (a, b)),
          "first equal report and attribute-only change")
    assert not any(lab.diag(e)["apparent_supported"] for e in (a, b))
    east_only(lab, "a", 49701001)
    until(lambda: lab.state(ai["fixed"])["attributes"].get("method") == "east_mean", "EAST without fake SINSTS")
    assert not lab.state(ai["fixed"])["attributes"]["sinsts_supported"]
    # Reset the anchors to separately qualify the shared-JSON ratio phase.
    for entry in (a, b):
        lab.request("POST", f"{ENTRY}/{entry}/reload", {})
    until(lambda: all(lab.probe("source_latches", e)["blocked"] == [] for e in (a, b)), "available snapshots")
    assert all(lab.value(ids["fixed"]) is None for ids in (ai, bi))
    for group in ("a", "b"):
        lab.publish(group, east=49701004, va=1080)
    until(lambda: all(lab.diag(e)["reports"].get("energy_observed_change") for e in (a, b)), "first EAST")
    until(lambda: all(lab.diag(e)["apparent_supported"] for e in (a, b)), "first SINSTS")
    for group in ("a", "b"):
        lab.publish(group, east=49701005, va=1080)
    until(lambda: all(lab.diag(e)["reports"].get("energy_observed_change", 0) >= 2 for e in (a, b)),
          "EAST anchor after SINSTS")
    time.sleep(10.2)
    for group in ("a", "b"):
        lab.publish(group, east=49701007, va=1080)
    until(lambda: all(lab.value(i["fixed"]) for i in (ai, bi)), "first ratio")
    for ids in (ai, bi):
        assert lab.state(ids["fixed"])["attributes"]["method"] == "adaptive_ratio", lab.state(ids["fixed"])
    assert lab.diag(a)["reports"]["apparent_unproven_equal"] >= 1
    assert lab.diag(b)["reports"].get("apparent_equal", 0) == 0
    old = lab.state(ai["fixed"])["attributes"]["valid_until"]

    def projected(offset):
        lab.request("POST", "/api/services/pf_qualification/shift_projection?return_response", {"seconds": offset})
        def verify():
            value = lab.state(ai["fixed"])["attributes"]["valid_until"]
            return abs((datetime.fromisoformat(value) - datetime.fromisoformat(old)).total_seconds() - offset) < .1
        until(verify, f"UTC projection {offset}")

    projected(120)
    projected(-120)
    projected(0)
    mark("UTC forward/backward correction on the same monotonic deadline")

    time.sleep(max(0., datetime.fromisoformat(old).timestamp() - time.time() + .2))
    for group in ("a", "b"):
        lab.publish(group, east=49701009, va=1080)
    until(lambda: all(lab.state(ids["fixed"])["attributes"].get("method") == "east_mean"
                      for ids in (ai, bi)), "bounded EAST re-estimates despite identical SINSTS")
    assert not any(lab.state(ids["fixed"])["attributes"]["sinsts_supported"] for ids in (ai, bi))
    assert not lab.diag(a)["apparent_supported"] and not lab.diag(b)["apparent_supported"]
    until(lambda: lab.value(ai["energy"]), "committed energy")
    lab.publish("a", status="offline")
    until(lambda: lab.value(ai["fixed"]) is None, "explicit cut")
    lab.publish("a", status="online", east=49701011, va=1080)
    until(lambda: lab.value(SOURCES["a"][1]) == 1080., "availability restored with same VA")
    assert lab.value(ai["fixed"]) is None
    # Inject a restored HA state with a different value: it must not clear the latch.
    entity = SOURCES["a"][1]
    lab.set_state(entity, 1081, restored=True)
    until(lambda: lab.diag(a)["status"] == "invalid_source", "restored not trusted")
    assert lab.value(ai["fixed"]) is None
    assert not lab.diag(a)["storage_error"]
    mark("merged payload: force_update and default suppression, bounded EAST, explicit loss and restored state")

    lab.request("POST", f"{ENTRY}/{a}/reload", {})
    until(lambda: "apparent" in lab.probe("source_latches", a)["blocked"], "restored snapshot latches SINSTS")
    lab.set_state(entity, 1082, restored=False)
    until(lambda: lab.diag(a)["reports"].get("apparent_ha_recovery_without_change") == 1,
          "first numeric state after restored is not acquisition")
    durable_a = lab.value(ai["energy"])
    east_only(lab, "a", 49701012)
    until(lambda: lab.diag(a)["reports"].get("energy_observed_change", 0) >= 2, "EAST after reload")
    assert lab.value(ai["fixed"]) is None and lab.value(ai["error"]) is None
    assert lab.value(ai["energy"]) == durable_a and not lab.diag(a)["has_uncommitted_energy"]
    mark("first HA equality cannot seed VA; restored snapshot blocks EAST after reload")

    assert lab.probe("begin_failed_unload", b)["started"]
    source_va = SOURCES["b"][1]
    lab.set_state(source_va, "unavailable")
    until(lambda: lab.probe("source_latches", b)["blocked"] == ["apparent"], "loss during a frozen unload")
    lab.set_state(source_va, 1080)
    until(lambda: lab.value(source_va) == 1080., "numeric state returns while still frozen")
    assert lab.probe("finish_failed_unload", b)["unloaded"] is False
    until(lambda: not lab.diag(b)["storage_error"] and not lab.diag(b)["has_uncommitted_energy"], "durable retry")
    durable_b = lab.value(bi["energy"])
    before = lab.diag(b)["reports"].get("energy_observed_change", 0)
    east_only(lab, "b", 49701012)
    until(lambda: lab.diag(b)["reports"].get("energy_observed_change", 0) >= before + 2, "EAST after failed unload")
    assert lab.probe("source_latches", b)["blocked"] == ["apparent"]
    assert lab.value(bi["fixed"]) is None and lab.value(bi["energy"]) == durable_b
    assert not lab.diag(b)["has_uncommitted_energy"]

    lab.probe("bounce_binding", b, target_entry_id=a)
    until(lambda: lab.probe("source_latches", b)["blocked"] == ["apparent", "energy"],
          "a registry bounce between timer ticks invalidates both fields")
    lab.set_state(source_va, 1082)
    until(lambda: lab.probe("source_latches", b)["blocked"] == ["energy"], "only apparent recovered")
    assert lab.value(bi["fixed"]) is None and lab.value(bi["energy"]) == durable_b
    mark("failed final checkpoint retains interruptions; short binding loss latches both fields")

    if not historic_missing:
        return a, b

    # Distinguish a missing state on cold attachment from the earlier explicit
    # interruption scenario. The registry binding remains intact throughout.
    lab.ws(type="config_entries/disable", entry_id=a, disabled_by="user")
    attrs = {**lab.state(entity)["attributes"], "restored": False}
    lab.request("DELETE", "/api/states/" + entity)
    assert lab.state(entity) is None
    lab.ws(type="config_entries/disable", entry_id=a, disabled_by=None)
    until(lambda: lab.probe("source_latches", a)["blocked"] == ["apparent"], "cold start without a SINSTS state")
    lab.request("POST", "/api/states/" + entity, {"state": "1082", "attributes": attrs}, status=201)
    until(lambda: lab.diag(a)["reports"].get("apparent_ha_recovery_without_change") == 1, "first cold-start number")
    lab.rewrite_state(entity)
    east_only(lab, "a", 49701015)
    until(lambda: lab.diag(a)["reports"].get("energy_observed_change", 0) >= 2, "cold-start EAST progression")
    assert lab.probe("source_latches", a)["blocked"] == ["apparent"]
    assert lab.value(ai["fixed"]) is None and lab.value(ai["energy"]) == durable_a
    lab.set_state(entity, 1083)
    until(lambda: lab.probe("source_latches", a)["blocked"] == [], "first numeric SINSTS change lifts the latch")
    mark("cold start with no SINSTS state abstains through first number and equal writes")


def crash_at_rename(path, after):
    code = """
import atomicwrites, os, signal, sys
from pathlib import Path
from custom_components.powerfusion.energy_store import write_total
path, phase = sys.argv[1:]
def crash(*args, **kwargs):
    os.kill(os.getpid(), signal.SIGKILL)
if phase == "before":
    atomicwrites.replace_atomic = crash
else:
    atomicwrites._sync_directory = crash
write_total(Path(path), 8.)
"""
    result = subprocess.run([sys.executable, "-c", code, str(path), "after" if after else "before"],
                            cwd="/workspace", timeout=10)
    assert result.returncode == -9


async def check_crash(directory):
    sys.path.insert(0, "/workspace")
    import atomicwrites
    from custom_components.powerfusion.availability import Availability
    from custom_components.powerfusion.energy_store import read_total, write_total
    from custom_components.powerfusion.runtime import Runtime

    class Fixture:
        async_add_executor_job = staticmethod(asyncio.to_thread)

    path = directory / "atomic-rename"
    for after in (False, True):
        write_total(path, 6.)
        crash_at_rename(path, after)
        restored = read_total(path)
        assert restored == (8. if after else 6.)
        a = Availability(0, total_wh=restored)
        a.advance(300)
        assert a.total_wh == restored and a.watts is None
        assert set(json.loads(path.read_text())) == {"version", "total_wh"}

    write_total(path, 6.)
    a = Availability(0, total_wh=6.)
    runtime = Runtime(Fixture(), path, a)
    a.total_wh = 8.
    with (patch.object(atomicwrites, "_sync_directory", side_effect=OSError("test fsync after rename")),
          patch("custom_components.powerfusion.runtime._LOGGER"),
          patch("homeassistant.util.file._LOGGER")):
        assert not await runtime._save()
        assert runtime.storage_error and runtime.committed_wh == 6. and read_total(path) == 8.
    assert await runtime._save()
    assert not runtime.storage_error and read_total(path) == runtime.committed_wh == a.total_wh == 8.
    mark("SIGKILL before and after rename; failed directory sync followed by idempotent retry")


def main():
    def broker():
        with socket.create_connection(("127.0.0.1", 1883), 1):
            return True
    until(broker, "private MQTT broker", 30)
    with tempfile.TemporaryDirectory(prefix="powerfusion-03-lab-") as name:
        root = Path(name)
        asyncio.run(check_crash(root))
        lab = SharedPayloadLab(root)
        try:
            lab.configuration()
            scenario(lab)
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
