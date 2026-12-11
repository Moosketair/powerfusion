"""Real-Core acceptance for the ZLinky-only integration and durable ledger."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import socket
import sys
import tempfile
import time
import uuid
from unittest.mock import patch
from unittest.mock import AsyncMock
from types import SimpleNamespace

import yaml

from check import ENTRY, SOURCES, Lab, is_value, mark, until


class Lab02(Lab):
    def configuration(self, **kw):
        super().configuration(**kw)
        path = self.path / "configuration.yaml"
        data = yaml.safe_load(path.read_text())
        for item in data["mqtt"]["sensor"]:
            group, kind = item["state_topic"].split("/")[1:]
            channel = "EAST" if kind == "east" else "SINSTS"
            item["unique_id"] += f"_{channel}_zigbee2mqtt"
            item["default_entity_id"] = "sensor." + item["name"]
            item["device"] = {"identifiers": [f"lab_meter_{group}"], "name": f"Meter {group}",
                              "manufacturer": "LiXee", "model": "ZLinky", "model_id": "ZLinky_TIC"}
        path.write_text(yaml.safe_dump(data))

    def seed_legacy(self, entry, *, incompatible=False):
        # Core is stopped. Reproduce v1 registry/config state in this private fixture.
        cfg = self.path / ".storage/core.config_entries"
        data = json.loads(cfg.read_text())
        item = next(e for e in data["data"]["entries"] if e["entry_id"] == entry)
        reg = self.path / ".storage/core.entity_registry"
        reg_data = json.loads(reg.read_text())
        rows = reg_data["data"]["entities"]
        retained = next(r for r in rows if r["unique_id"] == f"{entry}_fixed")
        if incompatible:
            wrong_id = "00000000000000000000000003"
            item = dict(item, entry_id=wrong_id, title="Expected incompatible v1 fixture",
                        unique_id="fixture-v1-incompatible",
                        data={"energy": SOURCES["a"][0], "apparent": SOURCES["b"][1], "quantum_wh": 1})
            data["data"]["entries"].append(item)
            entry = wrong_id
            retained = dict(retained, config_entry_id=entry, unique_id=f"{entry}_fixed", id=uuid.uuid4().hex,
                            entity_id="sensor.invalid_legacy_fixed")
            rows.append(retained)
        else:
            item["data"].pop("meter_id")
            rows[:] = [r for r in rows if r["config_entry_id"] != entry or r["unique_id"].endswith("_fixed")]
        item["version"] = 1
        cfg.write_text(json.dumps(data))
        for key in ("regime", "mean", "factor", "span", "quality"):
            rows.append(dict(retained, unique_id=f"{entry}_{key}", id=uuid.uuid4().hex,
                             entity_id=f"sensor.{entry.lower()}_legacy_{key}"))
        reg.write_text(json.dumps(reg_data))
        return entry, retained["entity_id"]

    def value(self, entity):
        state = self.state(entity)
        if state and state["state"] not in ("unavailable", "unknown"):
            return float(state["state"])
        return None

    def wait_sources(self):
        for group in SOURCES:
            def observed():
                if all(is_value(self.state(e), v) for e, v in zip(SOURCES[group], (49701000, 4500))):
                    return True
                self.publish(group, status="online", east=49701000, va=4500)
                return False
            until(observed, f"source {group}")


def scenario(lab):
    from custom_components.powerfusion.energy_store import read_ledger

    lab.boot()
    lab.onboard()
    assert lab.request("GET", "/api/config")["version"] == "2026.12.1"
    r = lab.request("POST", lab.flow("mqtt"), {
        "broker": "127.0.0.1", "other_settings": {"set_client_cert": False, "set_ca_cert": "off"}})
    assert r["type"] == "create_entry", r
    lab.wait_sources()
    invalid = lab.request("POST", lab.flow("powerfusion"), {
        "energy": SOURCES["a"][0], "apparent": SOURCES["b"][1], "quantum_wh": 1})
    assert invalid["errors"] == {"base": "unsupported_source"}, invalid
    a, b = lab.add("a"), lab.add("b")
    duplicate = lab.request("POST", lab.flow("powerfusion"), {
        "energy": SOURCES["a"][0], "apparent": SOURCES["a"][1], "quantum_wh": 1})
    assert duplicate["reason"] == "already_configured", duplicate
    ai, bi = lab.entities(a), lab.entities(b)
    assert ai.keys() == bi.keys() == {"fixed", "energy", "deviation", "error"}, (ai, bi)
    lab.registrations(2)
    lab.stop()
    _, old_id = lab.seed_legacy(b)
    bad_id, _ = lab.seed_legacy(b, incompatible=True)
    lab.boot()
    until(lambda: {r["entry_id"]: r["state"] for r in lab.entries()} ==
          {a: "loaded", b: "loaded", bad_id: "migration_error"}, "loaded v2 and non-destructive migration refusal")
    lab.registrations(2)
    assert lab.entities(a) == ai and lab.entities(b)["fixed"] == old_id
    assert lab.entities(b).keys() == ai.keys()
    assert lab.entities(bad_id).keys() == {"fixed", "regime", "mean", "factor", "span", "quality"}
    lab.request("DELETE", f"{ENTRY}/{bad_id}")
    assert lab.value(ai["fixed"]) is None and lab.value(ai["energy"]) == 0.
    mark("Core 2026.12.1, v1 migration preserves power ID, incompatible v1 retains old registry")
    lab.wait_sources()
    lab.request("POST", "/api/services/pf_qualification/shorten_control?return_response", {"entry_id": a})
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()-60))
    for i in range(13):
        lab.publish("a", va=4500+i, east=49701100+2*i)
        if i < 12:
            time.sleep(2.15)
    power = until(lambda: lab.value(ai["fixed"]), "bounded estimate")
    assert 0 < power <= 4512
    until(lambda: (x := lab.value(ai["error"])) is not None, "control window")
    assert lab.value(bi["fixed"]) is None
    for k, unit, cls, state_class in (("fixed", "W", "power", "measurement"),
                                      ("energy", "kWh", "energy", "total_increasing"),
                                      ("deviation", "kWh", "energy", None),
                                      ("error", "%", None, None)):
        attrs = lab.state(ai[k])["attributes"]
        assert attrs["unit_of_measurement"] == unit
        assert attrs.get("device_class") == cls and attrs.get("state_class") == state_class, attrs
    assert lab.state(ai["error"])["attributes"]["coverage_pct"] == 100
    until(lambda: lab.value(ai["energy"]), "energy checkpoint", 20)
    diag = lab.diag(a)
    assert diag["format"] == "powerfusion-summary-v4"
    assert "49701100" not in json.dumps(diag) and "sensor." not in json.dumps(diag)
    assert diag["control"]["coverage_pct"] == 100
    mark("four UI states, signed control and coverage, durable energy and minimized diagnostics")
    lab.request("POST", "/api/services/pf_qualification/compile_stats?return_response", {})
    ids = {x["statistic_id"]: x for x in lab.ws(type="recorder/list_statistic_ids")}
    assert ids[ai["fixed"]]["statistics_unit_of_measurement"] == "W"
    assert ids[ai["energy"]]["statistics_unit_of_measurement"] == "kWh" and ids[ai["energy"]]["has_sum"]
    assert ai["deviation"] not in ids and ai["error"] not in ids
    assert any(series for series in lab.request("GET", f"/api/history/period/{start}?filter_entity_id={ai['energy']}"))
    stats_start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()-600))
    data = lab.ws(type="recorder/statistics_during_period", start_time=stats_start, period="5minute",
                  statistic_ids=[ai["fixed"], ai["energy"]], types=["mean", "sum"])
    assert any(row["mean"] is not None for row in data[ai["fixed"]]), data
    assert any(row["sum"] is not None for row in data[ai["energy"]]), data
    mark("Recorder history, power mean and kWh sum; signed diagnostics are not energy counters")

    file = lab.path / ".storage" / f"powerfusion.energy.{a}"
    def durable_block():
        _, control = read_ledger(file)
        return control and control[3]
    until(durable_block, "durable control before simulated checkpoint crash", 18)
    valid_until = lab.state(ai["fixed"])["attributes"]["valid_until"]
    lab.publish("a", va=4512, east=49701124)
    until(lambda: lab.diag(a)["reports"].get("apparent_equal", 0) > 0, "observed identical write")
    assert lab.state(ai["fixed"])["attributes"]["valid_until"] == valid_until
    lab.request("POST", "/api/services/pf_qualification/block_checkpoint?return_response", {"entry_id": a})
    until(lambda: lab.request("POST", "/api/services/pf_qualification/checkpoint_started?return_response",
                              {"entry_id": a})["service_response"]["started"], "checkpoint in executor")
    lab.rewrite_state(SOURCES["a"][1])
    until(lambda: lab.value(ai["fixed"]) is None, "staleness despite repeated cache", 33)
    assert time.time() >= datetime.fromisoformat(valid_until).timestamp()
    old_error = lab.value(ai["error"])
    assert old_error is not None and lab.state(ai["error"])["attributes"]["freshness"] == "historical"
    lab.publish("a", east=1)
    until(lambda: lab.diag(a)["reports"].get("resets", 0) == 1, "index reset")
    assert lab.value(ai["fixed"]) is None
    durable = lab.value(ai["energy"])
    assert durable > 0.
    lab.core.kill()
    assert lab.core.wait(timeout=20) < 0
    lab.boot()
    until(lambda: lab.value(ai["energy"]) == durable, "same committed energy after abrupt restart")
    assert lab.value(ai["fixed"]) is None
    assert lab.value(ai["error"]) is not None
    assert lab.state(ai["error"])["attributes"]["freshness"] == "historical"
    time.sleep(1.2)
    assert lab.value(ai["energy"]) == durable
    assert stat_private(file) and set(json.loads(file.read_text())) == {"version", "total_wh", "longitudinal"}
    lab.request("POST", f"{ENTRY}/{a}/reload", {})
    lab.registrations(2)
    assert lab.entities(a) == ai and lab.value(ai["fixed"]) is None and lab.value(ai["energy"]) == durable
    lab.wait_sources()
    lab.request("POST", "/api/services/pf_qualification/rebind_fixture_sources?return_response",
                {"entry_id": a, "target_entry_id": b})
    until(lambda: lab.diag(a)["status"] == "source_binding_changed", "original meter binding")
    lab.publish("a", va=9460, east=1)
    assert lab.value(ai["fixed"]) is None and lab.value(ai["energy"]) == durable
    lab.request("POST", "/api/services/pf_qualification/rebind_fixture_sources?return_response",
                {"entry_id": a, "target_entry_id": a})
    mark("deadline observable, repeats expire; genuine blocked checkpoint + SIGKILL, reload and meter swap refused")

    lab.ws(type="config_entries/disable", entry_id=b, disabled_by="user")
    assert lab.diag(b)["status"] == "not_loaded"
    lab.registrations(1)
    lab.ws(type="config_entries/disable", entry_id=b, disabled_by=None)
    lab.registrations(2)
    lab.request("DELETE", f"{ENTRY}/{a}")
    assert not file.exists() and not lab.entities(a)
    lab.request("DELETE", f"{ENTRY}/{b}")
    lab.registrations(0)
    lab.stop()
    shutil.rmtree(lab.path / "custom_components/powerfusion")
    lab.boot()
    assert not lab.entries()
    mark("disable/enable, removal deletes ledger and subscriptions, uninstall leaves sources intact")


def stat_private(path):
    return path.stat().st_mode & 0o777 == 0o600


async def check_ledger(directory):
    # Actual HA's atomic-write helper, with an isolated controllable executor
    # boundary. No Core configuration file is involved in this fault injection.
    sys.path.insert(0, "/workspace")
    from custom_components.powerfusion.acquisition import Acquisition
    from custom_components.powerfusion.availability import Availability
    from custom_components.powerfusion import async_unload_entry
    from custom_components.powerfusion.energy_store import read_total
    from custom_components.powerfusion.runtime import Runtime

    class FixtureHass:
        def __init__(self):
            self.data = {}
            self.started = asyncio.Event()
            self.release = asyncio.Event()
            self.writes = []
            self.fail = False

        def async_create_task(self, coro, name):
            return asyncio.create_task(coro, name=name)

        async def async_add_executor_job(self, func, path, total):
            self.started.set()
            await self.release.wait()
            if self.fail:
                raise OSError("fixture disk unavailable")
            await asyncio.to_thread(func, path, total)
            self.writes.append(total)

    h = FixtureHass()
    path = directory / "fault-injection-ledger"
    engine = Acquisition(0)
    runtime = Runtime(h, path, engine)
    engine.total_wh = 5.
    runtime.checkpoint_if_due(15.)
    await h.started.wait()
    assert runtime.committed_wh == 0.
    engine.total_wh = 6.
    runtime.freeze(16.)
    callers = [asyncio.create_task(runtime.flush()) for _ in range(2)]
    await asyncio.sleep(0)
    callers[0].cancel()
    h.release.set()
    await asyncio.gather(*callers, return_exceptions=True)
    assert h.writes == [5., 6.] and read_total(path) == runtime.committed_wh == 6.

    faulty = FixtureHass()
    faulty.fail = True
    doomed = Runtime(faulty, path, Acquisition(0, total_wh=6.))
    doomed.engine.total_wh = 7.
    doomed.freeze(16.)
    with patch("custom_components.powerfusion.runtime._LOGGER") as log:
        primary = asyncio.create_task(doomed.flush())
        await faulty.started.wait()
        doomed.stopping = True
        stop = asyncio.create_task(doomed.flush())
        removal = asyncio.create_task(doomed.retire(17.))
        faulty.release.set()
        assert await asyncio.gather(primary, stop, removal) == [False, False, None]
        assert log.exception.call_count == 1
    assert read_total(path) == doomed.committed_wh == 6.
    copy = path.with_name("fault-unload-ledger")
    copy.write_bytes(path.read_bytes())
    path.unlink()
    faulty.fail = False
    assert not await doomed.flush() and not path.exists()

    h.config_entries = SimpleNamespace(async_unload_platforms=AsyncMock(return_value=True))
    h.fail = True
    retry = Runtime(h, copy, Availability(0, total_wh=6.))
    retry.engine.total_wh = 8.
    entry = SimpleNamespace(entry_id="fixture-retry", runtime_data=retry)
    with patch("custom_components.powerfusion.runtime._LOGGER") as log:
        assert not await async_unload_entry(h, entry)
        assert retry.active and retry.storage_error and log.exception.called
    h.config_entries.async_unload_platforms.assert_not_called()
    assert read_total(copy) == retry.committed_wh == 6.
    h.fail = False
    retry.checkpoint_if_due(time.monotonic())
    assert await retry.pending
    assert await async_unload_entry(h, entry)
    assert not retry.storage_error and read_total(copy) == 8.
    copy.write_text('{"version":1,"total_wh":-1}')
    try:
        read_total(copy)
    except ValueError:
        assert copy.read_text() == '{"version":1,"total_wh":-1}'
    else:
        raise AssertionError("corrupt ledger accepted")
    mark("atomic ledger: concurrent failure/stop/removal cannot resurrect ledger; failed unload and healthy retry")


def main():
    def broker():
        with socket.create_connection(("127.0.0.1", 1883), 1):
            return True
    until(broker, "private MQTT broker", 30)
    with tempfile.TemporaryDirectory(prefix="powerfusion-02-lab-") as name:
        lab = Lab02(Path(name))
        try:
            asyncio.run(check_ledger(Path(name)))
            lab.configuration()
            scenario(lab)
        finally:
            try:
                lab.stop(graceful=sys.exc_info()[0] is None)
            finally:
                lab.log.seek(0)
                log = lab.log.read()
                lab.log.close()
                plain = re.sub(r"\x1b\[[0-9;]*m", "", log)
                blocks = re.split(r"(?m)(?=^\d{4}-\d\d-\d\d \d\d:)", plain)
                expected = [block for block in blocks if block.splitlines() and
                            "[homeassistant.config_entries] Error migrating entry Expected incompatible v1 fixture "
                            "for powerfusion: Failed to migrate the config entry" in block.splitlines()[0]
                            and block.rstrip().endswith("ConfigEntryError: Failed to migrate the config entry")]
                errors = [block for block in blocks if (" ERROR " in block or "Traceback" in block)
                          and block not in expected]
                if sys.exc_info()[0] is not None or errors:
                    print(log, flush=True)
                if sys.exc_info()[0] is None:
                    assert len(expected) == 1 and not errors, (expected, errors)


if __name__ == "__main__":
    main()
