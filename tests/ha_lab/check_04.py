"""Verify the shipped ZIP with the real Marketplace archive reader and Core."""
import json
import math
from pathlib import Path
import re
import shutil
import socket
import sys
import tempfile
import time

from awesomeversion import AwesomeVersion
from homeassistant.components.marketplace.repositories.base import RepositoryArchive
from homeassistant.components.marketplace.utils.validate import REPOSITORY_MANIFEST_VALUES, valid_ref

from check import ENTRY, SOURCES, mark, until
from check_03 import SharedPayloadLab, east_only, scenario

DOMAIN = "powerfusion"
REMOTE = f"custom_components/{DOMAIN}"
VERSION = "0.1.0-alpha.2"


class PackageLab(SharedPayloadLab):
    def configuration(self, **kw):
        super().configuration(install=False)
        archive = RepositoryArchive(Path("/pf-package.zip").read_bytes())
        hacs = json.loads(archive.read("hacs.json"))
        for key, value in hacs.items():
            REPOSITORY_MANIFEST_VALUES[key](value)
        assert AwesomeVersion("2026.12.1") >= AwesomeVersion(hacs["homeassistant"])
        manifest = json.loads(archive.read(f"{REMOTE}/manifest.json"))
        assert manifest["domain"] == DOMAIN and valid_ref(manifest["version"]) == VERSION
        assert any(row.path == REMOTE and row.type == "tree" for row in archive.tree)
        dest = self.path / REMOTE
        archive.extract_directory(REMOTE, str(dest))
        assert json.loads((dest / "manifest.json").read_text()) == manifest
        assert (dest / "brand/icon.png").is_file()
        mark("real Marketplace repository ZIP metadata, tree and extraction")

    def omit_on_attach(self, entry, entity):
        self.ws(type="config_entries/disable", entry_id=entry, disabled_by="user")
        attrs = {**self.state(entity)["attributes"], "restored": False}
        self.request("DELETE", "/api/states/" + entity)
        assert self.state(entity) is None
        self.ws(type="config_entries/disable", entry_id=entry, disabled_by=None)
        return attrs

    def first_number(self, source, entity, value, attrs, entry):
        self.request("POST", "/api/states/" + entity, {"state": str(value), "attributes": attrs}, status=201)
        until(lambda: self.diag(entry)["reports"].get(f"{source}_ha_recovery_without_change") == 1,
              "first appearance not evidence")

    def method(self, ids):
        return self.state(ids["fixed"])["attributes"].get("method")

    def wait_total(self, ids, expected, description):
        def matches():
            return (value := self.value(ids["energy"])) is not None and math.isclose(
                value, expected, rel_tol=0, abs_tol=1e-12)
        try:
            until(matches, description, 25)
        except AssertionError as err:
            raise AssertionError((expected, self.state(ids["energy"]), self.entries())) from err


def startup(lab, a, b):
    ai, bi = lab.entities(a), lab.entities(b)
    sea, sva = SOURCES["a"]
    seb, svb = SOURCES["b"]
    # Clear the earlier explicit interruptions before exercising an absence
    # that happened without a registered listener (not a remembered loss).
    lab.set_state(sva, 1090)
    lab.set_state(seb, 49701015)
    until(lambda: all(not lab.probe("source_latches", e)["blocked"] for e in (a, b)),
          "genuine changes clear latches before the ordinary absence case")
    attrs_va = lab.omit_on_attach(a, sva)
    attrs_e = lab.omit_on_attach(b, seb)
    until(lambda: lab.diag(a)["reports"].get("apparent_ha_missing_at_attach") == 1
          and lab.diag(b)["reports"].get("energy_ha_missing_at_attach") == 1,
          "cold attachment in both orders")
    assert all(lab.probe("source_latches", e)["blocked"] == [] for e in (a, b))
    a_before, b_before = (lab.value(ids["energy"]) for ids in (ai, bi))
    start = time.monotonic()
    lab.set_state(sea, 49701015)
    lab.set_state(svb, 1300)
    until(lambda: lab.diag(a)["reports"].get("energy_observed_change") == 1
          and lab.diag(b)["apparent_supported"], "EAST before SINSTS and SINSTS before EAST")
    assert all(lab.value(ids["fixed"]) is None for ids in (ai, bi))
    lab.first_number("energy", seb, 49701015, attrs_e, b)
    lab.rewrite_state(seb)
    lab.set_state(seb, 49701016)
    time.sleep(10.2)
    lab.set_state(sea, 49701017)
    lab.set_state(seb, 49701017)
    until(lambda: lab.method(ai) == "east_mean"
          and lab.diag(b)["reports"].get("energy_observed_change", 0) >= 2, "cold EAST-only estimate")
    cold_s = time.monotonic() - start
    assert 10. <= cold_s < 20.
    assert lab.value(bi["fixed"]) is None and lab.value(bi["energy"]) == b_before
    assert lab.value(ai["energy"]) == a_before and not lab.diag(a)["apparent_supported"]
    until_utc = lab.state(ai["fixed"])["attributes"]["valid_until"]
    watts = lab.value(ai["fixed"])
    lab.first_number("apparent", sva, 0, attrs_va, a)
    lab.rewrite_state(sva)
    until(lambda: lab.diag(a)["reports"].get("apparent_unproven_equal") == 1, "cold equal SINSTS zero")
    assert not lab.diag(a)["apparent_supported"]
    assert lab.value(ai["fixed"]) == watts and lab.state(ai["fixed"])["attributes"]["valid_until"] == until_utc
    lab.set_state(seb, 49701018)
    until(lambda: lab.method(bi) == "adaptive_ratio", "later EAST increment makes two quanta")
    mark(f"missing SINSTS: EAST-only starts in {cold_s:.2f} s; first/zero/equal do not renew; reversed order qualified")


def loss_across_reload(lab, entry):
    source = SOURCES["a"][1]
    ids = lab.entities(entry)
    attrs = {**lab.state(source)["attributes"], "restored": False}
    lab.request("DELETE", "/api/states/" + source)
    until(lambda: lab.probe("source_latches", entry)["blocked"] == ["apparent"], "SINSTS removed while loaded")
    assert lab.state(source) is None and lab.value(ids["fixed"]) is None
    lab.request("POST", f"{ENTRY}/{entry}/reload", {})
    until(lambda: lab.diag(entry)["reports"].get("apparent_ha_missing_at_attach") == 1,
          "reload with state still absent")
    before = lab.value(ids["energy"])
    east_only(lab, "a", 49701018)
    until(lambda: lab.diag(entry)["reports"].get("energy_observed_change", 0) >= 2, "EAST after loss and reload")
    assert lab.probe("source_latches", entry)["blocked"] == ["apparent"]
    assert lab.value(ids["fixed"]) is None and lab.value(ids["error"]) is None
    assert lab.value(ids["energy"]) == before and not lab.diag(entry)["has_uncommitted_energy"]
    lab.first_number("apparent", source, 1080, attrs, entry)
    assert lab.probe("source_latches", entry)["blocked"] == ["apparent"]
    mark("observed deletion survives an ordinary reload without power, control or extra energy")


def disabled_source_at_attach(lab, entry):
    sva = SOURCES["b"][1]
    ledger = lab.path / ".storage" / f"powerfusion.energy.{entry}"
    lab.ws(type="config_entries/disable", entry_id=entry, disabled_by="user")
    saved = ledger.read_bytes()
    lab.ws(type="config/entity_registry/update", entity_id=sva, disabled_by="user")
    until(lambda: lab.state(sva) is None, "disabled SINSTS absent from the HA state machine")
    lab.ws(type="config_entries/disable", entry_id=entry, disabled_by=None)
    until(lambda: any(r["entry_id"] == entry and r["state"] == "setup_error" for r in lab.entries()),
          "already disabled SINSTS must refuse attachment")
    east_only(lab, "b", 49701020)
    assert ledger.read_bytes() == saved and lab.diag(entry)["status"] == "not_loaded"
    lab.ws(type="config/entity_registry/update", entity_id=sva, disabled_by=None)
    lab.request("POST", f"{ENTRY}/{entry}/reload", {})
    until(lambda: any(r["entry_id"] == entry and r["state"] == "loaded" for r in lab.entries()),
          "re-enable the source before the reboot scenario")
    mark("disabled SINSTS and enabled-but-no-state SINSTS are distinct at attachment")


def reboot_then_remove(lab, a, b):
    ai, bi = lab.entities(a), lab.entities(b)
    ledger = lab.path / ".storage" / f"powerfusion.energy.{a}"
    ledger_b = lab.path / ".storage" / f"powerfusion.energy.{b}"
    lab.stop()
    total = json.loads(ledger.read_text())["total_wh"] / 1000.
    total_b = json.loads(ledger_b.read_text())["total_wh"] / 1000.
    assert total > 0.
    lab.boot()
    lab.wait_total(ai, total, "durable total after clean Core restart")
    assert lab.entities(a) == ai and lab.entities(b) == bi and lab.value(ai["fixed"]) is None
    until(lambda: any(r["state"] == "loaded" for r in lab.request("GET", f"{ENTRY}?domain=mqtt")),
          "MQTT subscription setup after Core restart")
    until(lambda: "apparent" in lab.probe("source_latches", a)["blocked"],
          "native startup SINSTS must be negative before the test return")
    # Contrast the ordinary boot return on a with an explicit deletion
    # during the initial negative state on b, without any registry change.
    seb, svb = SOURCES["b"]
    attrs = {"state_class": "measurement", "unit_of_measurement": "VA", "device_class": "apparent_power"}
    if lab.state(svb) is None:
        lab.request("POST", "/api/states/" + svb, {"state": "unavailable", "attributes": attrs}, status=201)
    else:
        lab.set_state(svb, "unavailable")
    until(lambda: "apparent" in lab.probe("source_latches", b)["blocked"], "negative SINSTS before deletion")
    before_invalid = lab.diag(b)["reports"].get("invalid", 0)
    lab.request("DELETE", "/api/states/" + svb)
    until(lambda: lab.diag(b)["reports"].get("invalid", 0) > before_invalid, "explicit deletion delivered")
    lab.first_number("apparent", svb, 1080, attrs, b)

    # Native Core startup returning to a numeric HA state opens only an
    # EAST-only path. It cannot provide numeric SINSTS evidence.
    sea, sva = SOURCES["a"]
    def sources_online():
        if all(lab.value(e) == v for e, v in ((sea, 49701100), (sva, 1080.), (seb, 49701100), (svb, 1080.))):
            return True
        lab.publish("a", status="online", east=49701100, va=1080)
        lab.publish("b", status="online", east=49701100, va=1080)
        return False
    until(sources_online, "MQTT sources after reboot")
    until(lambda: lab.diag(a)["reports"].get("apparent_ha_boot_return_without_proof") == 1,
          "native Core boot return is distinguished from a later interruption")
    assert not lab.diag(a)["apparent_supported"] and lab.value(ai["fixed"]) is None
    lab.wait_total(ai, total, "durable total before new EAST support")
    for entity in (sea, seb):
        lab.set_state(entity, 49701101)
    time.sleep(10.2)
    for entity in (sea, seb):
        lab.set_state(entity, 49701103)
    until(lambda: all(lab.diag(e)["reports"].get("energy_observed_change", 0) >= 2 for e in (a, b)),
          "fresh EAST changes after reboot")
    until(lambda: lab.method(ai) == "east_mean", "bounded reboot fallback without positive SINSTS")
    assert not lab.diag(a)["apparent_supported"]
    assert lab.probe("source_latches", b)["blocked"] == ["apparent"]
    assert not lab.diag(b)["reports"].get("apparent_ha_boot_return_without_proof")
    assert lab.value(bi["fixed"]) is None and lab.value(bi["error"]) is None
    lab.wait_total(bi, total_b, "ledger does not move after explicit boot deletion")
    assert not lab.diag(b)["has_uncommitted_energy"]
    mark("an explicit SINSTS deletion before startup recovery keeps power, control and energy stopped")
    before = lab.diag(a)["reports"].get("apparent_ha_recovery_without_change", 0)
    lab.set_state(sva, "unavailable")
    until(lambda: lab.value(ai["fixed"]) is None, "explicit loss after Core boot recovery")
    lab.set_state(sva, 1080)
    until(lambda: lab.diag(a)["reports"].get("apparent_ha_recovery_without_change") == before + 1,
          "normal explicit loss still requires an observed SINSTS change")
    assert lab.probe("source_latches", a)["blocked"] == ["apparent"]
    mark("Core restart with constant SINSTS: EAST-only after new progression; later loss still latches")
    lab.stop()
    last_total = json.loads(ledger.read_text())["total_wh"] / 1000.

    previous = Path("/pf-previous")
    assert json.loads((previous / "manifest.json").read_text())["version"] == "0.1.0-alpha.1"
    dest = lab.path / REMOTE
    shutil.rmtree(dest)
    shutil.copytree(previous, dest)
    lab.boot()
    lab.wait_total(ai, last_total, "rollback preserves the same absolute ledger")
    assert lab.entities(a) == ai and lab.entities(b) == bi and lab.value(ai["fixed"]) is None
    for entry in (a, b):
        lab.request("DELETE", f"{ENTRY}/{entry}")
    assert not ledger.exists() and not lab.entries()
    lab.stop()
    shutil.rmtree(dest)
    lab.boot()
    lab.wait_sources()
    assert not lab.entries()
    mark("rollback to aaf3604 with unchanged IDs/cumul, remove both entries and code, ZLinky sources intact")


def main():
    def broker():
        with socket.create_connection(("127.0.0.1", 1883), 1):
            return True
    until(broker, "private MQTT broker", 30)
    with tempfile.TemporaryDirectory(prefix="powerfusion-04-lab-") as name:
        lab = PackageLab(Path(name))
        try:
            lab.configuration()
            a, b = scenario(lab, historic_missing=False)
            startup(lab, a, b)
            loss_across_reload(lab, a)
            disabled_source_at_attach(lab, b)
            reboot_then_remove(lab, a, b)
        finally:
            try:
                lab.stop(graceful=sys.exc_info()[0] is None)
            finally:
                lab.log.seek(0)
                log = lab.log.read()
                lab.log.close()
                plain = re.sub(r"\x1b\[[0-9;]*m", "", log)
                entries = re.split(r"(?m)(?=^\d{4}-\d\d-\d\d \d\d:)", plain)
                expected = [line for line in entries if line.splitlines()
                            and "[custom_components.powerfusion] Error setting up entry PowerFusion for powerfusion:"
                            in line.splitlines()[0]
                            and line.rstrip().endswith("ConfigEntryError: PowerFusion requires EAST and SINSTS "
                                                       "from the originally configured ZLinky")]
                errors = [line for line in entries if (" ERROR " in line or "Traceback" in line)
                          and line not in expected]
                if sys.exc_info()[0] is not None or errors or len(expected) != 1:
                    print(log, flush=True)
                if sys.exc_info()[0] is None:
                    assert not errors and len(expected) == 1, (expected, errors)


if __name__ == "__main__":
    main()
