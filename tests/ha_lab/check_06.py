"""Migrate alpha.3 -> alpha.4 -> alpha.3 and exercise the real HA adapter."""
import asyncio
import json
import math
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import time

import check_04
from check import ENTRY, SOURCES, mark, until
from check_05 import atomic, replace, version

check_04.VERSION = "0.1.0-alpha.4"


def scenario(lab, previous="0.1.0-alpha.3", target="0.1.0-alpha.4"):
    dest = lab.path / check_04.REMOTE
    before = Path("/pf-previous")
    candidate = lab.path / "candidate"
    assert version(before) == previous and version(dest) == target
    shutil.copytree(dest, candidate)
    replace(dest, before)
    lab.boot()
    lab.onboard()
    core = lab.request("GET", "/api/config")["version"]
    assert core in {"2026.12.1", "2026.12.2"}
    result = lab.request("POST", lab.flow("mqtt"), {
        "broker": "127.0.0.1", "other_settings": {"set_client_cert": False, "set_ca_cert": "off"}})
    assert result["type"] == "create_entry"
    lab.wait_sources()
    entry = lab.add("a")
    ids = lab.entities(entry)
    assert set(ids) == {"fixed", "energy", "deviation", "error"}
    ledger = lab.path / ".storage" / f"powerfusion.energy.{entry}"
    east, sinsts = SOURCES["a"]

    def attrs(key="deviation"):
        return (lab.state(ids[key]) or {}).get("attributes", {})

    def same_total(total):
        v = lab.value(ids["energy"])
        return v is not None and math.isclose(v, total / 1000., abs_tol=1e-12, rel_tol=0.)

    lab.probe("shorten_control", entry)
    for i in range(34):
        lab.set_state(sinsts, 9000 + i % 2)
        lab.set_state(east, 49701001 + i * 2)
        time.sleep(1.05)
    old = until(lambda: attrs() if attrs().get("freshness") == "fresh" else None, "previous valid control")
    begin = old["longitudinal_started_at"]
    block = old["last_valid_at"]
    old_error = lab.value(ids["error"])
    assert old_error is not None and old["horizons"]["since_start"]["coherence"] is not None
    lab.stop()
    raw = ledger.read_bytes()
    saved = json.loads(raw)
    assert saved["total_wh"] > 0 and saved["longitudinal"]

    replace(dest, candidate)
    lab.boot()
    until(lambda: same_total(saved["total_wh"]) and attrs().get("last_valid_at") == block, "candidate restores ledger")
    assert lab.entities(entry) == ids and attrs()["longitudinal_started_at"] == begin
    assert attrs()["freshness"] == "historical" and lab.value(ids["error"]) == old_error
    assert lab.value(ids["fixed"]) is None and ledger.read_bytes() == raw
    assert attrs()["horizons"]["since_start"]["coherence"] is not None
    mark(f"Core {core}: {previous} -> {target}: exact ledger, session history, block and four IDs preserved")

    lab.wait_sources()
    lab.set_state(sinsts, 10000)
    until(lambda: lab.diag(entry)["apparent_supported"], "new observed SINSTS")
    time.sleep(2.)
    lab.set_state(east, 49701002)
    time.sleep(4.)
    lab.set_state(east, 49701019)
    time.sleep(12.)
    lab.set_state(east, 49701051)
    try:
        until(lambda: lab.diag(entry)["reports"].get("ratio_alternate_accepted", 0) > 0,
              "alternate anchor through actual adapter")
    except AssertionError as error:
        raise AssertionError(lab.diag(entry)) from error
    assert 7000 < lab.value(ids["fixed"]) <= 10000 and attrs("fixed")["method"] == "adaptive_ratio"
    timing = lab.diag(entry)["timing"]
    assert timing["window_context"]["active_apparent_mismatch"]["apparent_va"] == {"le_10000": 1}

    # Repeat the shifted-anchor pattern, but insert explicit invalid EAST
    # which the receipt gate marks late. It must not be a positive anchor.
    lab.request("POST", f"{ENTRY}/{entry}/reload", {})
    frozen_total = lab.value(ids["energy"])
    lab.set_state(sinsts, 10001)
    until(lambda: lab.diag(entry)["apparent_supported"], "new SINSTS before late EAST")
    time.sleep(2.)
    lab.set_state(east, 49701052)
    time.sleep(4.)
    lab.set_state(east, 49701069)
    lab.probe("shift_receipt_gate", entry, seconds=5)
    lab.set_state(east, "abc")
    until(lambda: lab.diag(entry)["reports"].get("energy_late_ha_event", 0) > 0, "late invalid EAST")
    lab.probe("shift_receipt_gate", entry, seconds=0)
    assert "energy" in lab.probe("source_latches", entry)["blocked"]
    time.sleep(12.)
    lab.set_state(east, 49701101)
    until(lambda: lab.diag(entry)["reports"].get("energy_ha_recovery_without_change", 0) > 0, "first EAST return")
    assert lab.value(ids["fixed"]) is None and lab.value(ids["energy"]) == frozen_total
    assert not lab.diag(entry)["has_uncommitted_energy"]
    assert not lab.diag(entry)["reports"].get("ratio_alternate_accepted")
    lab.set_state(sinsts, 10200)
    lab.set_state(east, 49701102)
    time.sleep(10.3)
    lab.set_state(east, 49701126)
    until(lambda: attrs("fixed").get("method") == "adaptive_ratio", "compatible ratio strictly after invalid EAST")
    mark("late invalid EAST cuts estimation and reference; no integration until fresh compatible ratio")

    lab.set_state(sinsts, "unavailable")
    until(lambda: lab.value(ids["fixed"]) is None, "explicit loss stops estimate")
    assert attrs()["last_valid_at"] == block and attrs()["freshness"] == "historical"
    mark("high-power alternative anchor, measured context and immediate abstention on explicit loss")

    for i in range(7):
        lab.set_state(sinsts, 1000 + i % 2)
        lab.set_state(east, 49701127 + 8 * i)
        time.sleep(3.)
    until(lambda: lab.diag(entry)["timing"]["inconsistencies"].get("active_apparent_mismatch", 0) > 0,
          "unresolved contradiction with fresh SINSTS")
    assert lab.value(ids["fixed"]) is None
    lab.request("POST", f"{ENTRY}/{entry}/reload", {})
    assert lab.diag(entry)["status"] == "inconsistent_window"
    lab.set_state(east, 49701176)
    time.sleep(10.2)
    lab.set_state(east, 49701185)
    until(lambda: lab.diag(entry)["reports"].get("east_fallback_refused", 0) > 0,
          "no fallback merely because reload dropped the integral")
    assert lab.value(ids["fixed"]) is None
    mark("unresolved contradiction cannot be bypassed by reloading the same Core")

    lab.stop()
    updated = ledger.read_bytes()
    amount = json.loads(updated)["total_wh"]
    assert amount >= saved["total_wh"]
    replace(dest, before)
    lab.boot()
    until(lambda: same_total(amount) and attrs().get("last_valid_at") == block, "previous version restores ledger")
    assert lab.entities(entry) == ids and attrs()["longitudinal_started_at"] == begin
    assert lab.value(ids["error"]) == old_error and ledger.read_bytes() == updated
    lab.request("DELETE", f"{ENTRY}/{entry}")
    assert not ledger.exists() and not lab.entities(entry)
    lab.stop()
    shutil.rmtree(dest)
    lab.boot()
    lab.wait_sources()
    assert not lab.entries()
    mark(f"{target} -> {previous} preserves cumulative energy and tracking; removal leaves sources")


def main(run=scenario):
    def broker():
        with socket.create_connection(("127.0.0.1", 1883), 1):
            return True
    until(broker, "private MQTT broker", 30)
    with tempfile.TemporaryDirectory(prefix="powerfusion-06-lab-") as directory:
        root = Path(directory)
        asyncio.run(atomic(root))
        lab = check_04.PackageLab(root)
        try:
            lab.configuration()
            run(lab)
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
